from concurrent.futures import ThreadPoolExecutor
import time

import requests


REQUIRED_STATE_FIELDS = {
    "apiVersion",
    "bootId",
    "runId",
    "runStatus",
    "phase",
    "readyForUpload",
}


def _probe_plotter_url(base_url, timeout):
    try:
        response = requests.get(
            f"{base_url.rstrip('/')}/getState",
            timeout=timeout,
        )
        response.raise_for_status()
        state = response.json()
    except (requests.RequestException, ValueError):
        return False
    return (
        isinstance(state, dict)
        and state.get("apiVersion") == MuralClient.API_VERSION
        and REQUIRED_STATE_FIELDS.issubset(state)
    )


def discover_plotter_url(explicit_url=None, scan_hosts=None):
    """Resolve one verified Mural API endpoint without trusting stale mDNS."""
    if explicit_url and explicit_url != "auto":
        normalized = explicit_url.strip().rstrip("/")
        if "://" not in normalized:
            normalized = f"http://{normalized}"
        return normalized

    mdns_url = "http://mural.local"
    print("Discovering plotter (checking mural.local)...")
    if _probe_plotter_url(mdns_url, timeout=5):
        print(f"Discovered plotter at {mdns_url}.")
        return mdns_url

    hosts = list(scan_hosts) if scan_hosts is not None else [
        f"http://192.168.137.{last_octet}"
        for last_octet in range(2, 255)
    ]
    print("mural.local did not return the Mural API; scanning the hotspot...")
    with ThreadPoolExecutor(max_workers=min(64, max(1, len(hosts)))) as executor:
        matches = [
            host.rstrip("/")
            for host, matched in zip(
                hosts,
                executor.map(
                    lambda host: _probe_plotter_url(host, timeout=3),
                    hosts,
                ),
            )
            if matched
        ]

    if len(matches) == 1:
        print(f"Discovered plotter at {matches[0]}.")
        return matches[0]
    if not matches:
        print("No Mural plotter API was found on the hotspot.")
    else:
        print(f"Multiple Mural plotters were found: {', '.join(matches)}")
    return None


class MuralClient:
    API_VERSION = 1
    TERMINAL_FAILURE_STATES = {"aborted", "error"}

    def __init__(
        self,
        base_url="http://mural.local",
        request_timeout=10,
        ready_timeout=120,
        done_timeout=600,
        park_position=None,
    ):
        self.base_url = base_url.rstrip("/")
        self.request_timeout = request_timeout
        self.ready_timeout = ready_timeout
        self.done_timeout = done_timeout
        self.park_position = tuple(park_position) if park_position is not None else None
        self._last_uploaded_text = ""
        self._last_boot_id = None
        self._active_boot_id = None
        self._active_run_id = None
        self._known_parked = False
        self._known_position = None
        self._recovery_distance = None
        self._recovery_pen_angle = None

    def _validate_state(self, state):
        if not isinstance(state, dict):
            print("Plotter returned an invalid state payload.")
            return False

        missing = sorted(REQUIRED_STATE_FIELDS.difference(state))
        if missing:
            print(f"Plotter state is missing required fields: {', '.join(missing)}")
            return False
        if state.get("apiVersion") != self.API_VERSION:
            print(
                f"Unsupported plotter API version {state.get('apiVersion')}; "
                f"expected {self.API_VERSION}."
            )
            return False
        return True

    def get_state(self):
        try:
            response = requests.get(f"{self.base_url}/getState", timeout=self.request_timeout)
            response.raise_for_status()
            state = response.json()
        except (requests.RequestException, ValueError) as error:
            print(f"Error fetching state: {error}")
            return None

        return state if self._validate_state(state) else None

    def _post_resume(self, distance, pen_angle, current_position=None):
        try:
            url = f"{self.base_url}/resume"
            data = {"distance": distance, "angle": pen_angle}
            if current_position is not None:
                data.update({"x": current_position[0], "y": current_position[1]})
            print(f"Sending resume calibration to {url} with data {data}...")
            response = requests.post(url, data=data, timeout=self.request_timeout)
            response.raise_for_status()
            return True
        except requests.RequestException as error:
            print(f"Resume calibration failed: {error}")
            return False

    def resume_calibration(self, distance, pen_angle, current_position=None):
        """
        Restore the ESP's volatile coordinate calibration. When
        current_position is supplied, the caller explicitly asserts the
        gondola's known physical coordinate (normally the configured park).
        """
        self._recovery_distance = distance
        self._recovery_pen_angle = pen_angle

        state = self.get_state()
        if state is None:
            return False
        if state.get("phase") == "BeginDrawing" and state.get("readyForUpload"):
            print(
                "Plotter is already calibrated and ready; /resume was not sent, "
                f"so the existing firmware pen angle remains active (requested: {pen_angle})."
            )
        elif state.get("phase") == "SetTopDistance":
            if not self._post_resume(
                distance, pen_angle, current_position=current_position
            ):
                return False
            state = self.get_state()
            if state is None or not state.get("readyForUpload"):
                print("Plotter did not become ready after resume.")
                return False
        else:
            print(f"Cannot resume safely from plotter phase {state.get('phase')!r}.")
            return False

        if self.park_position is not None and "parkX" in state and "parkY" in state:
            firmware_park = (float(state["parkX"]), float(state["parkY"]))
            expected_park = (float(self.park_position[0]), float(self.park_position[1]))
            if firmware_park != expected_park:
                print(
                    f"Configured park {expected_park} does not match firmware park {firmware_park}."
                )
                return False

        if current_position is not None:
            self._known_position = (
                float(current_position[0]), float(current_position[1])
            )
        elif "homeX" in state and "homeY" in state:
            self._known_position = (float(state["homeX"]), float(state["homeY"]))
        else:
            self._known_position = None
        # With legacy firmware home and park were the same. With an explicit
        # park, initial /resume establishes calibration home, not park.
        self._known_parked = (
            self.park_position is None or
            (
                current_position is not None and
                tuple(map(float, current_position)) == tuple(map(float, self.park_position))
            )
        )
        self._last_boot_id = state["bootId"]
        return True

    def _recover_between_batches(self, state):
        if not self._known_parked:
            print("Plotter rebooted or lost calibration while its physical position was uncertain.")
            return None
        if self._recovery_distance is None or self._recovery_pen_angle is None:
            print("Plotter needs recovery, but no explicit resume calibration was configured.")
            return None
        if state.get("phase") != "SetTopDistance":
            print(f"Refusing recovery from unexpected phase {state.get('phase')!r}.")
            return None

        print(
            f"Plotter reboot detected between completed batches "
            f"(reset reason: {state.get('resetReason', 'unknown')}). Recovering parked state..."
        )
        if self.park_position is None:
            print("Plotter park coordinate is not configured; refusing coordinate recovery.")
            return None
        expected_park = (float(self.park_position[0]), float(self.park_position[1]))
        if self._known_position != expected_park:
            print("Plotter was not confirmed at the configured park; refusing coordinate recovery.")
            return None
        if not self._post_resume(
            self._recovery_distance,
            self._recovery_pen_angle,
            current_position=self.park_position,
        ):
            return None
        recovered = self.get_state()
        if recovered is None or not recovered.get("readyForUpload"):
            print("Plotter recovery did not reach a ready state.")
            return None
        self._last_boot_id = recovered["bootId"]
        return recovered

    def _prepare_once(self):
        state = self.get_state()
        if state is None:
            return None

        if self._last_boot_id is None:
            self._last_boot_id = state["bootId"]
        elif state["bootId"] != self._last_boot_id:
            state = self._recover_between_batches(state)
            if state is None:
                return None

        status = state.get("runStatus")
        if status in self.TERMINAL_FAILURE_STATES or status == "stopping":
            print(f"Plotter is fail-closed in run state {status!r}; refusing another batch.")
            return None
        if state.get("phase") == "SetTopDistance":
            state = self._recover_between_batches(state)
            if state is None:
                return None
        return state if state.get("readyForUpload") else None

    def wait_for_ready(self, poll_interval=2.0, timeout=None):
        print("Waiting for plotter to be ready for upload...")
        deadline = time.monotonic() + (timeout if timeout is not None else self.ready_timeout)
        while True:
            state = self._prepare_once()
            if state is not None:
                return state
            if time.monotonic() >= deadline:
                print("Timed out waiting for plotter readiness.")
                return None
            time.sleep(poll_interval)

    def command_text(self, commands):
        return "\n".join(commands).rstrip() + "\n"

    def normalize_command_text(self, text):
        return "\n".join(line.rstrip() for line in text.strip().splitlines())

    def upload_commands(self, commands):
        command_text = self.command_text(commands)
        print(f"Uploading {len(commands)} commands...")
        try:
            files = {"commands": ("commands.txt", command_text.encode("utf-8"), "text/plain")}
            response = requests.post(
                f"{self.base_url}/uploadCommands",
                files=files,
                timeout=self.request_timeout,
            )
            response.raise_for_status()
            self._last_uploaded_text = command_text
            return True
        except requests.RequestException as error:
            print(f"Upload failed: {error}")
            if getattr(error, "response", None) is not None:
                print(f"Response: {error.response.text}")
            return False

    def verify_upload(self, commands):
        expected = self.normalize_command_text(self.command_text(commands))
        try:
            response = requests.get(f"{self.base_url}/downloadCommands", timeout=self.request_timeout)
            response.raise_for_status()
            downloaded = self.normalize_command_text(response.text)
            if downloaded != expected:
                print("Upload verification failed: downloaded commands do not match uploaded batch.")
                return False
            print("Upload verification OK.")
            return True
        except requests.RequestException as error:
            print(f"Download commands failed: {error}")
            return False

    def run_batch(self, expected_boot_id, previous_run_id):
        expected_run_id = previous_run_id + 1
        request_succeeded = False
        self._active_boot_id = expected_boot_id
        self._active_run_id = expected_run_id
        self._known_parked = False
        self._known_position = None

        try:
            response = requests.post(f"{self.base_url}/run", timeout=self.request_timeout)
            response.raise_for_status()
            request_succeeded = True
        except requests.RequestException as error:
            print(f"Run request did not return successfully: {error}. Reconciling state...")

        state = self.get_state()
        if state is None:
            print("Could not reconcile whether the drawing started; requesting soft-stop.")
            self.stop_batch()
            return False
        if state["bootId"] != expected_boot_id:
            print("Plotter rebooted while starting the drawing; physical position is uncertain.")
            self._known_parked = False
            return False
        if state["runId"] != expected_run_id:
            if request_succeeded:
                print(
                    f"Plotter acknowledged /run but runId is {state['runId']}; "
                    f"expected {expected_run_id}."
                )
            else:
                print("The uncertain /run request did not start a new execution.")
            if state.get("runStatus") in {"running", "stopping"}:
                print("An unexpected execution is active; requesting soft-stop.")
                self.stop_batch()
            return False
        if state.get("runStatus") not in {"running", "completed"}:
            print(f"New run entered unexpected state {state.get('runStatus')!r}.")
            return False

        return True

    def stop_batch(self, poll_interval=0.1, timeout=5.0):
        try:
            response = requests.post(f"{self.base_url}/stop", timeout=self.request_timeout)
            response.raise_for_status()
        except requests.RequestException as error:
            print(f"Soft-stop request failed: {error}")
            return False

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = self.get_state()
            if state is None:
                time.sleep(poll_interval)
                continue
            if self._active_boot_id is not None and state["bootId"] != self._active_boot_id:
                print("Plotter rebooted while stopping.")
                return False
            if state.get("runStatus") == "aborted":
                return True
            if state.get("runStatus") == "completed":
                return True
            time.sleep(poll_interval)
        print("Plotter did not confirm soft-stop.")
        return False

    def wait_until_done(self, poll_interval=2.0, timeout=None):
        print("Waiting for plotter to finish drawing...")
        deadline = time.monotonic() + (timeout if timeout is not None else self.done_timeout)
        while True:
            state = self.get_state()
            if state:
                if state["bootId"] != self._active_boot_id:
                    print("\nPlotter rebooted during drawing; refusing automatic recovery.")
                    self._known_parked = False
                    return False
                if state["runId"] != self._active_run_id:
                    print("\nPlotter run identity changed unexpectedly.")
                    self._known_parked = False
                    return False

                progress = state.get("progress", 0)
                status = state.get("runStatus")
                print(f"Progress: {progress}% ({status})", end="\r")
                if status == "completed" and progress == 100 and state.get("readyForUpload"):
                    print("\nDrawing completed!")
                    self._known_parked = True
                    if self.park_position is not None:
                        self._known_position = (
                            float(self.park_position[0]),
                            float(self.park_position[1]),
                        )
                    self._last_boot_id = state["bootId"]
                    return True
                if status in self.TERMINAL_FAILURE_STATES:
                    print(f"\nDrawing terminated with state {status!r}.")
                    self._known_parked = False
                    return False
                if status not in {"running", "completed", "stopping"}:
                    print(f"\nDrawing entered unexpected state {status!r}; requesting soft-stop.")
                    self.stop_batch()
                    self._known_parked = False
                    return False

            if time.monotonic() >= deadline:
                print("\nTimed out waiting for the plotter; requesting torque-preserving soft-stop.")
                self.stop_batch()
                self._known_parked = False
                return False
            time.sleep(poll_interval)

    def draw_batch(self, commands):
        if not commands:
            print("No commands to draw.")
            return True

        ready_state = self.wait_for_ready()
        if ready_state is None:
            return False
        if not self.upload_commands(commands):
            return False
        if not self.verify_upload(commands):
            return False

        pre_run_state = self.get_state()
        if pre_run_state is None:
            return False
        if pre_run_state["bootId"] != ready_state["bootId"]:
            print("Plotter rebooted during upload verification; refusing to run the batch.")
            self._known_parked = False
            return False
        if not pre_run_state.get("readyForUpload"):
            print("Plotter became unavailable before /run.")
            return False

        if not self.run_batch(pre_run_state["bootId"], pre_run_state["runId"]):
            return False
        return self.wait_until_done()

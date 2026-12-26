import cv2


# Permanent exhibition camera: rotate first, then keep only the padded region
# in which the fixed whiteboard can appear. Fractions make this resolution-independent.
BOARD_SEARCH_REGION = (0.28, 0.07, 0.70, 0.53)  # left, top, right, bottom


def prepare_camera_frame(frame):
    rotated = cv2.rotate(frame, cv2.ROTATE_180)
    height, width = rotated.shape[:2]
    left, top, right, bottom = BOARD_SEARCH_REGION
    return rotated[
        round(height * top):round(height * bottom),
        round(width * left):round(width * right),
    ]


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_get_camera_prop(cap, prop_id):
    try:
        return _to_float(cap.get(prop_id))
    except Exception:
        return None


def _safe_set_camera_prop(cap, prop_id, value):
    try:
        return bool(cap.set(prop_id, value))
    except Exception:
        return False


def lock_camera_controls(cap):
    """
    Freezes auto-exposure/white-balance/autofocus at their post-warm-up
    settled values, verifying each lock via property readback.

    Never raises: unsupported or opaque backend properties are reported as
    unverified rather than assumed locked, since a false "locked" claim is
    worse than an honest "unsupported" one for a detector that trusts a
    stable reference frame.
    """
    settled = {
        "exposure": _safe_get_camera_prop(cap, cv2.CAP_PROP_EXPOSURE),
        "wb_temperature": _safe_get_camera_prop(cap, cv2.CAP_PROP_WB_TEMPERATURE),
        "focus": _safe_get_camera_prop(cap, cv2.CAP_PROP_FOCUS),
    }

    set_result = {}
    readback = {}
    verified = {}

    # White balance: disable auto-WB, restore the settled color temperature.
    set_result["auto_wb_off"] = _safe_set_camera_prop(cap, cv2.CAP_PROP_AUTO_WB, 0)
    if settled["wb_temperature"] is not None:
        set_result["wb_restore"] = _safe_set_camera_prop(
            cap, cv2.CAP_PROP_WB_TEMPERATURE, settled["wb_temperature"]
        )
    readback["auto_wb"] = _safe_get_camera_prop(cap, cv2.CAP_PROP_AUTO_WB)
    readback["wb_temperature"] = _safe_get_camera_prop(cap, cv2.CAP_PROP_WB_TEMPERATURE)
    verified["white_balance"] = readback["auto_wb"] == 0.0

    # Exposure: attempt manual mode, restore the settled exposure value.
    set_result["auto_exposure_manual"] = _safe_set_camera_prop(cap, cv2.CAP_PROP_AUTO_EXPOSURE, 1)
    if settled["exposure"] is not None:
        set_result["exposure_restore"] = _safe_set_camera_prop(
            cap, cv2.CAP_PROP_EXPOSURE, settled["exposure"]
        )
    readback["auto_exposure"] = _safe_get_camera_prop(cap, cv2.CAP_PROP_AUTO_EXPOSURE)
    readback["exposure"] = _safe_get_camera_prop(cap, cv2.CAP_PROP_EXPOSURE)
    # Many DirectShow backends echo back -1 (opaque) no matter what is
    # requested; only trust the lock when the backend reports a non-opaque
    # manual state AND the settled exposure value actually round-trips.
    verified["exposure"] = (
        readback["auto_exposure"] is not None and
        readback["auto_exposure"] != -1.0 and
        settled["exposure"] is not None and
        readback["exposure"] == settled["exposure"]
    )

    # Autofocus: attempt to disable, but only claim success if it sticks.
    set_result["autofocus_off"] = _safe_set_camera_prop(cap, cv2.CAP_PROP_AUTOFOCUS, 0)
    if settled["focus"] is not None:
        set_result["focus_restore"] = _safe_set_camera_prop(cap, cv2.CAP_PROP_FOCUS, settled["focus"])
    readback["autofocus"] = _safe_get_camera_prop(cap, cv2.CAP_PROP_AUTOFOCUS)
    readback["focus"] = _safe_get_camera_prop(cap, cv2.CAP_PROP_FOCUS)
    verified["autofocus"] = readback["autofocus"] == 0.0

    return {
        "settled": settled,
        "set_result": set_result,
        "readback": readback,
        "verified": verified,
    }


class CameraSession:
    def __init__(self, camera_index):
        self.camera_index = camera_index
        self.cap = None
        self.camera_settings = {}
        self.open()

    def open(self):
        import time
        backends = [
            ("DirectShow", cv2.CAP_DSHOW),
            ("MediaFoundation", cv2.CAP_MSMF),
            ("Any", cv2.CAP_ANY)
        ]
        last_errors = []

        for name, backend in backends:
            cap = None
            try:
                cap = cv2.VideoCapture(self.camera_index, backend)
                if not cap or not cap.isOpened():
                    last_errors.append(f"{name}: Failed to open device")
                    if cap is not None:
                        cap.release()
                    continue

                # Set a modest resolution to improve reliability and speed up capture/warmup
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

                # Warm up camera briefly, discarding initial frames to let auto-exposure/focus stabilize
                for _ in range(10):
                    cap.read()
                    time.sleep(0.05)

                self.cap = cap
                self.camera_settings = lock_camera_controls(cap)
                return
            except Exception as exc:
                last_errors.append(f"{name} exception: {exc}")
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass

        raise RuntimeError("; ".join(last_errors))

    def read(self, retries=5):
        if self.cap is None or not self.cap.isOpened():
            raise RuntimeError("CameraSession is not open or already closed.")
        for _ in range(retries):
            ret, frame = self.cap.read()
            if ret and frame is not None:
                return prepare_camera_frame(frame)
        raise RuntimeError("Failed to read a valid frame after retries.")

    def close(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

def capture_camera_frame(camera_index):
    with CameraSession(camera_index) as session:
        return session.read()


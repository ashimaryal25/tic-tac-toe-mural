"""Camera-session orchestration around the pure CV functions in vision.py."""

import time

import vision


# Spacing prevents exposure/white-balance drift from being baked into a burst.
REFERENCE_FRAME_SPACING_SECONDS = 0.3
MOVE_FRAME_SPACING_SECONDS = 0.12
FRAMES_PER_SCAN = 5


def _read_frame(camera_session):
    if hasattr(camera_session, "read"):
        return camera_session.read()
    if callable(camera_session):
        return camera_session()
    return vision.capture_camera_frame(camera_session)


def _capture_frames(camera_session, spacing):
    frames = []
    for _ in range(FRAMES_PER_SCAN):
        frames.append(_read_frame(camera_session))
        time.sleep(spacing)
    return frames


def establish_reference(
    detector,
    camera_index,
    auto_capture,
    retry_limit=30,
    retry_interval=0.2,
    cached_corners=None,
):
    """Capture a stable board reference, retrying transient failures."""
    attempts = 0
    active_corners = cached_corners

    while True:
        if not auto_capture:
            try:
                command = input(
                    "Ensure camera sees the board, then press Enter to set reference "
                    "(or type 'q' to quit): "
                ).strip().lower()
            except EOFError:
                return False, None
            if command in ("q", "quit"):
                return False, None

        try:
            frames = _capture_frames(camera_index, REFERENCE_FRAME_SPACING_SECONDS)
            success, status = detector.set_reference(frames, corners=active_corners)
            if success:
                source = "saved grid geometry" if active_corners is not None else "fresh grid localization"
                print(f"Reference established successfully using {source}.")
                return True, frames[-1]

            print(f"Failed to set reference: {status}.")
            if active_corners is not None:
                print("Saved grid geometry no longer matches the camera; locating the grid again.")
                active_corners = None
        except Exception as error:
            print(f"Error capturing camera frame: {error}")

        if not auto_capture:
            continue
        attempts += 1
        if attempts >= retry_limit:
            print(f"Reached capture retry limit of {retry_limit}. Exiting reference establishment.")
            return False, None
        time.sleep(retry_interval)


def read_stable_bootstrap_board(
    detector,
    camera_session,
    retry_limit=30,
    retry_interval=0.2,
):
    """Retry transient full-board reads after geometry is established."""
    frames = list(detector.last_reference_frames)
    transient_statuses = {"board_ambiguous", "localization_failed", "localization_unstable"}
    attempts = 0
    last_status = "invalid_input"
    last_debug = {}

    while attempts < retry_limit:
        board, status, debug = vision.read_board_state(
            frames,
            corners=detector.ref_corners,
            localization_tolerance=detector.localization_tolerance,
        )
        if status == "success":
            if attempts:
                print(f"Stable startup board acquired after {attempts + 1} scans.")
            return board, status, debug

        last_status, last_debug = status, debug
        if status not in transient_statuses:
            return None, status, debug

        attempts += 1
        if attempts >= retry_limit:
            break
        print(f"Startup board is not stable yet ({status}); capturing again...")
        time.sleep(retry_interval)
        try:
            frames = _capture_frames(camera_session, REFERENCE_FRAME_SPACING_SECONDS)
        except Exception as error:
            last_status = "localization_failed"
            last_debug = {"capture_error": str(error)}
            frames = []

    return None, last_status, last_debug


def wait_for_human_move_camera(
    detector,
    camera_index,
    board,
    auto_capture,
    retry_limit=30,
    retry_interval=0.2,
):
    """Return the one new human X from settled absolute-board scans."""
    last_status = None
    consecutive_failures = 0

    while True:
        if not auto_capture:
            try:
                command = input(
                    "Draw one X, move your hand away, then press Enter "
                    "(or type 'q' to quit): "
                ).strip().lower()
            except EOFError:
                return None
            if command in ("q", "quit"):
                return None

        try:
            frames = _capture_frames(camera_index, MOVE_FRAME_SPACING_SECONDS)
            consecutive_failures = 0
        except Exception as error:
            consecutive_failures += 1
            print(f"Error capturing camera frame: {error}")
            if consecutive_failures >= retry_limit:
                print(
                    "Consecutive camera capture failures reached limit "
                    f"({retry_limit}). Exiting move detection."
                )
                return None
            time.sleep(retry_interval)
            continue

        move, status, debug = vision.read_new_human_move(frames, detector.ref_corners, board)
        if status != last_status:
            print(
                f"ABSOLUTE MOVE SCAN: {status} | "
                f"Candidate: {debug.get('candidate') if debug else None}"
            )
            if status in {
                "accepted",
                "board_ambiguous",
                "ambiguous_multiple",
                "unexpected_o",
                "localization_unstable",
            }:
                path = vision.save_move_diagnostic(frames, detector.ref_corners, status, debug)
                if path:
                    print(f"CV diagnostic saved: {path}")
            last_status = status

        if status == "accepted":
            return move

        if status in {"localization_failed", "localization_unstable", "invalid_geometry"}:
            consecutive_failures += 1
            if consecutive_failures >= retry_limit:
                print(
                    "Consecutive localization failures reached limit "
                    f"({retry_limit}). Exiting move detection."
                )
                return None
        else:
            consecutive_failures = 0
        time.sleep(retry_interval)


def verify_robot_move_camera(
    detector,
    camera_session,
    board_before_robot,
    expected_move,
    retry_limit=30,
    retry_interval=0.2,
):
    """Confirm the robot O in its commanded cell using settled board frames."""
    # Kept for API clarity: verification intentionally ignores other cells,
    # so an early human mark cannot steal the robot acknowledgment.
    del board_before_robot
    last_status = None
    last_debug = None

    for _ in range(retry_limit):
        try:
            frames = _capture_frames(camera_session, MOVE_FRAME_SPACING_SECONDS)
        except Exception as error:
            print(f"Error capturing robot verification frame: {error}")
            time.sleep(retry_interval)
            continue

        verified, status, debug = vision.verify_robot_cell(
            frames,
            detector.ref_corners,
            expected_move,
        )
        if status != last_status or debug != last_debug:
            print(f"ROBOT ABSOLUTE VERIFY: {status} | Expected: {expected_move}")
            last_status = status
            last_debug = debug

        if verified:
            path = vision.save_move_diagnostic(
                frames,
                detector.ref_corners,
                "robot_verified",
                debug,
            )
            print(f"Robot O visually verified at row {expected_move[0]}, col {expected_move[1]}.")
            if path:
                print(f"CV diagnostic saved: {path}")
            return True, frames[-1]

        if status in {"wrong_mark", "localization_unstable"}:
            path = vision.save_move_diagnostic(
                frames,
                detector.ref_corners,
                f"robot_{status}",
                debug,
            )
            if path:
                print(f"CV diagnostic saved: {path}")
        time.sleep(retry_interval)

    print(f"Could not visually verify the robot move at {expected_move}.")
    return False, None

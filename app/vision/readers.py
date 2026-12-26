import numpy as np
import cv2

from .warp import _warp_board_from_inner_corners
from .localization import _locate_board_geometry
from .classify import classify_normalized_board, validate_normalized_grid


def read_board_state(frames, corners=None, localization_tolerance=15.0):
    """Locate once (or reuse saved corners) and read a stable complete board."""
    if isinstance(frames, np.ndarray):
        frames = [frames]
    if not isinstance(frames, (list, tuple)) or not frames or any(
        frame is None for frame in frames
    ):
        return None, "invalid_input", {}

    geometry_was_supplied = corners is not None
    if corners is None:
        localized = []
        for frame in frames:
            _, info = _locate_board_geometry(frame)
            if info.get("mode") == "located":
                localized.append(info["inner_corners"])
        if not localized:
            return None, "localization_failed", {}
        resolved_corners = np.median(
            np.asarray(localized, dtype=np.float32), axis=0
        )
        for candidate in localized:
            jumps = np.linalg.norm(
                np.asarray(candidate, dtype=np.float32) - resolved_corners, axis=1
            )
            if float(np.max(jumps)) > localization_tolerance:
                return None, "localization_unstable", {}
    else:
        resolved_corners = np.asarray(corners, dtype=np.float32)
        if resolved_corners.shape != (4, 2):
            return None, "invalid_geometry", {}

    warped_frames = [
        _warp_board_from_inner_corners(frame, resolved_corners)
        for frame in frames
    ]
    median_warped = np.median(warped_frames, axis=0).astype(np.uint8)
    geometry_debug = {"mode": "trusted_reference"}

    if not geometry_was_supplied:
        valid, geometry_debug = validate_normalized_grid(median_warped)
        if not valid:
            return None, "localization_unstable", geometry_debug

    frame_rows = [classify_normalized_board(warped)[0] for warped in warped_frames]
    required = max(1, int(np.ceil(len(frame_rows) * 0.6)))
    board = [["" for _ in range(3)] for _ in range(3)]
    consensus = {}
    for r in range(3):
        for c in range(3):
            counts = {}
            for rows in frame_rows:
                value = rows[r][c]
                counts[value] = counts.get(value, 0) + 1
            label, count = max(counts.items(), key=lambda item: item[1])
            consensus[f"{r},{c}"] = counts
            if label == "?" or count < required:
                return None, "board_ambiguous", {
                    "cell": [r, c], "consensus": consensus,
                    "corners": resolved_corners.tolist(),
                }
            board[r][c] = "" if label == "." else label

    x_count = sum(cell == "X" for row in board for cell in row)
    o_count = sum(cell == "O" for row in board for cell in row)
    if x_count not in (o_count, o_count + 1):
        return None, "illegal_board_state", {
            "x_count": x_count,
            "o_count": o_count,
            "consensus": consensus,
            "corners": resolved_corners.tolist(),
        }

    return board, "success", {
        "corners": resolved_corners.tolist(),
        "consensus": consensus,
        "geometry": geometry_debug,
    }


def _canonical_motion_ratio(warped_frames, pixel_threshold=20):
    """Return the largest changed-pixel ratio between adjacent board frames."""
    if len(warped_frames) < 2:
        return 0.0
    grays = [
        cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        for frame in warped_frames
    ]
    ratios = []
    for previous, current in zip(grays, grays[1:]):
        difference = cv2.absdiff(previous, current)
        ratios.append(float(np.mean(difference > pixel_threshold)))
    return max(ratios, default=0.0)


def read_new_human_move(
    frames,
    corners,
    engine_board,
    consensus_ratio=0.8,
    motion_ratio_limit=0.03,
):
    """
    Locate once (or reuse saved corners) and read a stable complete board.
    """
    if isinstance(frames, np.ndarray):
        frames = [frames]
    if not isinstance(frames, (list, tuple)) or not frames or any(
        frame is None for frame in frames
    ):
        return None, "invalid_input", {}
    if (
        not isinstance(engine_board, (list, tuple)) or len(engine_board) != 3 or
        any(not isinstance(row, (list, tuple)) or len(row) != 3 for row in engine_board)
    ):
        return None, "invalid_engine_board", {}

    resolved_corners = np.asarray(corners, dtype=np.float32)
    if resolved_corners.shape != (4, 2):
        return None, "invalid_geometry", {}

    warped_frames = [
        _warp_board_from_inner_corners(frame, resolved_corners)
        for frame in frames
    ]
    # `corners` are the detector's already-established fixed-camera geometry.
    # Re-running a grid-line search here makes faint physical grid strokes a
    # false prerequisite for every move even though camera displacement is
    # checked independently and only engine-empty cells can create a move.
    geometry_debug = {"mode": "trusted_reference"}

    motion_ratio = _canonical_motion_ratio(warped_frames)
    if motion_ratio > motion_ratio_limit:
        return None, "scene_moving", {
            "motion_ratio": motion_ratio,
            "geometry": geometry_debug,
        }

    classified_frames = []
    detail_frames = []
    for warped in warped_frames:
        rows, details = classify_normalized_board(warped)
        classified_frames.append(rows)
        detail_frames.append(details)

    required = max(1, int(np.ceil(len(classified_frames) * consensus_ratio)))
    consensus = {}
    new_x_moves = []
    unstable_empty_cells = []
    unexpected_o_cells = []
    for row in range(3):
        for col in range(3):
            if engine_board[row][col]:
                continue
            counts = {"X": 0, "O": 0, ".": 0, "?": 0}
            for classified in classified_frames:
                label = classified[row][col]
                counts[label] = counts.get(label, 0) + 1
            consensus[f"{row},{col}"] = counts

            if counts["X"] >= required:
                new_x_moves.append((row, col))
            elif counts["O"] >= required:
                unexpected_o_cells.append((row, col))
            elif counts["X"] > 0 or counts["O"] > 0 or counts["?"] > 0:
                unstable_empty_cells.append((row, col))

    debug = {
        "consensus": consensus,
        "required_frames": required,
        "motion_ratio": motion_ratio,
        "geometry": geometry_debug,
        "unstable_empty_cells": unstable_empty_cells,
        "unexpected_o_cells": unexpected_o_cells,
    }
    if unexpected_o_cells:
        return None, "unexpected_o", debug
    if len(new_x_moves) > 1:
        debug["moves"] = new_x_moves
        return None, "ambiguous_multiple", debug
    if len(new_x_moves) == 1:
        debug["candidate"] = new_x_moves[0]
        return new_x_moves[0], "accepted", debug
    if unstable_empty_cells:
        return None, "board_ambiguous", debug
    return None, "no_change", debug


def verify_robot_cell(
    frames,
    corners,
    expected_move,
    consensus_ratio=0.8,
    motion_ratio_limit=0.03,
):
    """Verify an O in the one cell the engine commanded, ignoring all others."""
    if isinstance(frames, np.ndarray):
        frames = [frames]
    if not isinstance(frames, (list, tuple)) or not frames or any(
        frame is None for frame in frames
    ):
        return False, "invalid_input", {}
    resolved_corners = np.asarray(corners, dtype=np.float32)
    if resolved_corners.shape != (4, 2):
        return False, "invalid_geometry", {}
    row, col = expected_move
    if not (0 <= row < 3 and 0 <= col < 3):
        return False, "invalid_expected_move", {}

    warped_frames = [
        _warp_board_from_inner_corners(frame, resolved_corners)
        for frame in frames
    ]
    # Geometry was established before gameplay and the fixed-camera safety
    # gate remains active.  A second grid-line search here can reject a clearly
    # visible O solely because one faint board line disappears in the median.
    geometry_debug = {"mode": "trusted_reference"}
    motion_ratio = _canonical_motion_ratio(warped_frames)
    if motion_ratio > motion_ratio_limit:
        return False, "scene_moving", {
            "motion_ratio": motion_ratio,
            "geometry": geometry_debug,
        }

    labels = []
    for warped in warped_frames:
        # Plotted O strokes can be much fainter than hand-drawn X strokes.
        # Verification already knows the only cell allowed to contain new ink,
        # so use a gentler contrast cutoff here without weakening move reading.
        rows, _ = classify_normalized_board(warped, dark_delta=8.0)
        labels.append(rows[row][col])
    counts = {"X": 0, "O": 0, ".": 0, "?": 0}
    for label in labels:
        counts[label] = counts.get(label, 0) + 1
    required = max(1, int(np.ceil(len(labels) * consensus_ratio)))
    debug = {
        "expected_move": expected_move,
        "counts": counts,
        "required_frames": required,
        "motion_ratio": motion_ratio,
        "geometry": geometry_debug,
    }
    if counts["O"] >= required:
        return True, "verified", debug
    if counts["X"] >= required:
        return False, "wrong_mark", debug
    if counts["."] >= required:
        return False, "no_mark", debug
    return False, "board_ambiguous", debug


def save_move_diagnostic(frames, corners, status, debug, output_dir="cv_diagnostics"):
    """Persist evidence for an accepted or rejected absolute move scan."""
    import json
    import os
    from datetime import datetime

    if not frames:
        return None
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_status = "".join(ch if ch.isalnum() else "_" for ch in status)
    base = f"{timestamp}_{safe_status}"
    os.makedirs(output_dir, exist_ok=True)

    last_path = os.path.join(output_dir, f"{base}_full.png")
    warp_path = os.path.join(output_dir, f"{base}_warped.png")
    json_path = os.path.join(output_dir, f"{base}.json")
    cv2.imwrite(last_path, frames[-1])
    if corners is not None:
        warped = _warp_board_from_inner_corners(frames[-1], corners)
        cv2.imwrite(warp_path, warped)
    with open(json_path, "w", encoding="utf-8") as diagnostic_file:
        json.dump({"status": status, "debug": debug}, diagnostic_file, indent=2)
    return json_path

class BoardReference:
    def __init__(self, localization_tolerance=15.0):
        self.localization_tolerance = localization_tolerance
        self.ref_corners = None
        self.last_reference_frames = []
        self.frame_size = None

    def set_reference(self, frames, corners=None):
        """
        Sets the reference from a sequence of frames (e.g., 5 frames).
        Supports a single frame by duplicating it.
        """
        if isinstance(frames, np.ndarray):
            frames = [frames] * 5
        elif not isinstance(frames, (list, tuple)):
            return False, "invalid_input"

        if not frames:
            return False, "localization_failed"

        if any(frame is None for frame in frames):
            return False, "localization_failed"

        first_shape = frames[0].shape
        if any(frame.shape != first_shape for frame in frames):
            return False, "localization_unstable"

        localized_corners = []
        if corners is None:
            for frame in frames:
                located, info = _locate_board_geometry(frame)
                if located is not None:
                    localized_corners.append(info["inner_corners"])
        else:
            cached = np.asarray(corners, dtype=np.float32)
            if cached.shape != (4, 2):
                return False, "invalid_geometry"
            localized_corners.append(cached)

        if not localized_corners:
            return False, "localization_failed"

        median_corners = np.median(
            np.asarray(localized_corners, dtype=np.float32), axis=0
        )
        for curr_corners in localized_corners:
            for p1, p2 in zip(median_corners, curr_corners):
                dist = np.hypot(float(p1[0]) - p2[0], float(p1[1]) - p2[1])
                if dist > self.localization_tolerance:
                    return False, "localization_unstable"

        if corners is not None:
            warped_colors = []
            for frame in frames:
                warped = _warp_board_from_inner_corners(frame, median_corners)
                warped_colors.append(warped)
            median_warped = np.median(warped_colors, axis=0).astype(np.uint8)
            valid, _ = validate_normalized_grid(median_warped)
            if not valid:
                return False, "localization_unstable"

        self.ref_corners = median_corners.tolist()
        self.last_reference_frames = list(frames)
        self.frame_size = [int(first_shape[1]), int(first_shape[0])]

        return True, "success"

    def export_geometry(self):
        if self.ref_corners is None:
            return None
        return {
            "version": 1,
            "inner_corners": [
                [float(point[0]), float(point[1])]
                for point in self.ref_corners
            ],
            "frame_size": self.frame_size,
        }

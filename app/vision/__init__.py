"""Computer vision for the wall-plotter Tic-Tac-Toe game.

Reads the physical board from a webcam. The pipeline:

  1. Locate the drawn grid anywhere in the camera frame (the four inner
     intersections of the '#').
  2. Warp that region to a top-down 600x600 square so each cell sits at a
     fixed pixel box.
  3. Classify every cell as empty, X (human, hand-drawn) or O (plotter-drawn),
     using a multi-frame vote for stability.

It also owns the camera session and the motion checks that stop a frame
captured mid-movement from being misread. Thresholds and status strings are
tuned against the real camera and wall board.

This package is split by stage; the names below are the public surface and are
re-exported here so callers use `vision.<name>` regardless of which module a
function lives in.
"""

from .warp import _warp_board_from_inner_corners
from .localization import (
    locate_board,
    detect_grid_boundaries,
    preprocess_gray,
    merge_segments,
)
from .camera import (
    CameraSession,
    capture_camera_frame,
    lock_camera_controls,
    prepare_camera_frame,
)
from .classify import (
    classify_normalized_board,
    validate_normalized_grid,
)
from .readers import (
    read_board_state,
    read_new_human_move,
    verify_robot_cell,
    save_move_diagnostic,
    BoardReference,
)

__all__ = [
    "locate_board",
    "detect_grid_boundaries",
    "preprocess_gray",
    "merge_segments",
    "classify_normalized_board",
    "validate_normalized_grid",
    "CameraSession",
    "capture_camera_frame",
    "lock_camera_controls",
    "prepare_camera_frame",
    "read_board_state",
    "read_new_human_move",
    "verify_robot_cell",
    "save_move_diagnostic",
    "BoardReference",
    "_warp_board_from_inner_corners",
]

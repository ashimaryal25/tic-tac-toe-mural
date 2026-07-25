"""Persistence helpers for physical-game crash recovery."""

import json


TRACKER_STATE_PATH = "tracker_state.json"


def write_tracker_state(payload, state_file=TRACKER_STATE_PATH):
    with open(state_file, "w", encoding="utf-8") as state_handle:
        json.dump(payload, state_handle, indent=2)
    print(f"GAME STATE: updated {state_file} ({payload['label']})")


def load_tracker_state(state_file):
    with open(state_file, "r", encoding="utf-8") as state_handle:
        return json.load(state_handle)


def load_saved_cv_corners(state_data):
    geometry = state_data.get("cv_geometry") if isinstance(state_data, dict) else None
    corners = geometry.get("inner_corners") if isinstance(geometry, dict) else None
    if corners is None:
        return None
    if (
        not isinstance(corners, list)
        or len(corners) != 4
        or any(not isinstance(point, list) or len(point) != 2 for point in corners)
    ):
        raise ValueError("Saved cv_geometry.inner_corners must contain four [x, y] points")
    return [[float(point[0]), float(point[1])] for point in corners]


def attach_cv_geometry(payload, detector):
    if detector is not None:
        geometry = detector.export_geometry()
        if geometry is not None:
            payload["cv_geometry"] = geometry
    return payload


def load_resumed_board(state_file):
    data = load_tracker_state(state_file)
    if "board" not in data:
        raise ValueError("State file does not contain a 'board' key")

    loaded_board = data["board"]
    if not isinstance(loaded_board, list) or len(loaded_board) != 3:
        raise ValueError("Board must be a list of 3 elements")

    parsed_board = []
    for row_index, row in enumerate(loaded_board):
        if not isinstance(row, str):
            raise ValueError(f"Row {row_index} must be a string")
        if len(row) != 3:
            raise ValueError(f"Row {row_index} must have exactly length 3")

        parsed_row = []
        for cell in row:
            if cell in ("X", "O"):
                parsed_row.append(cell)
            elif cell in (".", " ", ""):
                parsed_row.append("")
            else:
                raise ValueError(f"Invalid character '{cell}' at row {row_index}")
        parsed_board.append(parsed_row)
    return parsed_board

import numpy as np
import cv2

from .localization import detect_grid_boundaries


def validate_normalized_grid(warped, tolerance=30.0):
    """Confirm that cached geometry still puts grid lines at exact thirds."""
    if warped is None or warped.size == 0:
        return False, {"reason": "empty_warp"}

    h, w = warped.shape[:2]
    x_bounds, y_bounds, grid_info = detect_grid_boundaries(warped)
    if grid_info.get("mode") != "detected-grid":
        return False, {"reason": "grid_lines_not_found", "grid": grid_info}

    expected_x = (w / 3.0, 2.0 * w / 3.0)
    expected_y = (h / 3.0, 2.0 * h / 3.0)
    errors = [
        abs(float(x_bounds[1]) - expected_x[0]),
        abs(float(x_bounds[2]) - expected_x[1]),
        abs(float(y_bounds[1]) - expected_y[0]),
        abs(float(y_bounds[2]) - expected_y[1]),
    ]
    max_error = max(errors)
    return max_error <= tolerance, {
        "max_grid_error": max_error,
        "x_lines": [int(x_bounds[1]), int(x_bounds[2])],
        "y_lines": [int(y_bounds[1]), int(y_bounds[2])],
    }


def _cell_line_support(mask):
    """Measure the two diagonal stroke families required for an X."""
    positive = 0.0
    negative = 0.0
    min_dim = min(mask.shape[:2])
    lines = cv2.HoughLinesP(
        mask,
        1,
        np.pi / 180.0,
        threshold=max(10, min_dim // 10),
        minLineLength=max(10, min_dim // 6),
        maxLineGap=max(5, min_dim // 18),
    )
    if lines is None:
        return positive, negative

    for line in lines.reshape(-1, 4):
        x1, y1, x2, y2 = map(int, line)
        dx = x2 - x1
        dy = y2 - y1
        length = float(np.hypot(dx, dy))
        angle = float(np.degrees(np.arctan2(dy, dx)) % 180.0)
        if 20.0 <= angle <= 80.0:
            positive = max(positive, length)
        elif 100.0 <= angle <= 160.0:
            negative = max(negative, length)
    return positive, negative


def classify_normalized_board(warped, dark_delta=15.0):
    """
    Read X/O/empty from a canonical board whose grid lines are at thirds.

    This is an absolute state reader, not frame differencing.  Every cell uses
    its own median brightness as the background, then classifies the largest
    coherent dark mark by topology: an X has two diagonal stroke families and
    ink through its center; an O surrounds a clear center.
    """
    if warped is None or warped.size == 0:
        raise ValueError("Normalized board image cannot be empty")

    h, w = warped.shape[:2]
    rows = []
    details = []
    for r in range(3):
        row = []
        y1 = int(round(r * h / 3.0))
        y2 = int(round((r + 1) * h / 3.0))
        for c in range(3):
            x1 = int(round(c * w / 3.0))
            x2 = int(round((c + 1) * w / 3.0))
            cell = warped[y1:y2, x1:x2]
            ch, cw = cell.shape[:2]
            margin_y = max(2, int(ch * 0.15))
            margin_x = max(2, int(cw * 0.15))
            crop = cell[margin_y:ch - margin_y, margin_x:cw - margin_x]

            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            background = float(np.median(gray))
            cutoff = max(0.0, background - float(dark_delta))
            mask = (gray < cutoff).astype(np.uint8) * 255
            mask = cv2.morphologyEx(
                mask, cv2.MORPH_CLOSE, np.ones((3, 3), dtype=np.uint8)
            )

            num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
                mask, connectivity=8
            )
            min_component_area = max(12, int(crop.size / 3 * 0.0008))
            components = [
                idx for idx in range(1, num_labels)
                if int(stats[idx, cv2.CC_STAT_AREA]) >= min_component_area
            ]

            label = "."
            status = "empty"
            confidence = 1.0
            debug = {
                "background": background,
                "ink_area": 0,
                "bbox": [0, 0, 0, 0],
                "center_occupancy": 0.0,
                "positive_diagonal": 0.0,
                "negative_diagonal": 0.0,
            }

            if components:
                largest = max(
                    components, key=lambda idx: int(stats[idx, cv2.CC_STAT_AREA])
                )
                area = int(stats[largest, cv2.CC_STAT_AREA])
                bx = int(stats[largest, cv2.CC_STAT_LEFT])
                by = int(stats[largest, cv2.CC_STAT_TOP])
                bw = int(stats[largest, cv2.CC_STAT_WIDTH])
                bh = int(stats[largest, cv2.CC_STAT_HEIGHT])
                component = (labels == largest).astype(np.uint8) * 255
                area_floor = max(80, int(crop.shape[0] * crop.shape[1] * 0.010))
                large_enough = (
                    area >= area_floor and
                    bw >= crop.shape[1] * 0.18 and
                    bh >= crop.shape[0] * 0.18
                )

                if large_enough:
                    center_x = bx + bw // 2
                    center_y = by + bh // 2
                    radius = max(3, int(min(bw, bh) * 0.12))
                    center_patch = component[
                        max(0, center_y - radius):min(component.shape[0], center_y + radius + 1),
                        max(0, center_x - radius):min(component.shape[1], center_x + radius + 1),
                    ]
                    center_occupancy = float(np.mean(center_patch > 0))
                    density = float(area / max(1, bw * bh))
                    positive, negative = _cell_line_support(component)
                    diagonal_floor = min(bw, bh) * 0.28
                    strong_diagonal_floor = min(crop.shape[:2]) * 0.55

                    if (
                        (
                            center_occupancy >= 0.16 and
                            positive >= diagonal_floor and
                            negative >= diagonal_floor
                        ) or (
                            positive >= strong_diagonal_floor and
                            negative >= strong_diagonal_floor
                        )
                    ):
                        label = "X"
                        status = "x_cross"
                        confidence = min(
                            1.0,
                            0.45 + center_occupancy +
                            min(positive, negative) / max(1.0, 4.0 * diagonal_floor),
                        )
                    elif (
                        (positive >= diagonal_floor) !=
                        (negative >= diagonal_floor)
                    ):
                        # Belts/shadows can cross one cell diagonally. One
                        # stroke is not an X; wait for the opposing stroke.
                        label = "."
                        status = "single_diagonal"
                        confidence = 1.0
                    elif (
                        center_occupancy <= 0.12 and
                        0.02 <= density <= 0.42 and
                        0.45 <= (bw / max(1.0, float(bh))) <= 2.2
                    ):
                        label = "O"
                        status = "o_hollow_center"
                        confidence = min(1.0, 0.65 + (0.12 - center_occupancy))
                    else:
                        label = "?"
                        status = "ambiguous_mark"
                        confidence = 0.0

                    debug.update({
                        "ink_area": area,
                        "bbox": [bx, by, bw, bh],
                        "center_occupancy": center_occupancy,
                        "density": density,
                        "positive_diagonal": positive,
                        "negative_diagonal": negative,
                    })

            row.append(label)
            details.append({
                "row": r,
                "col": c,
                "label": label,
                "status": status,
                "confidence": confidence,
                **debug,
            })
        rows.append("".join(row))
    return rows, details

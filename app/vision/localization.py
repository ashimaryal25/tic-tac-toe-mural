import numpy as np
import cv2

from .warp import _warp_board_from_inner_corners


def _peak_centers(scores, count=2, min_separation=50, min_score=0):
    peaks = []
    work = scores.astype(np.float32).copy()

    for _ in range(count):
        index = int(np.argmax(work))
        score = float(work[index])
        if score <= min_score:
            break

        left = index
        while left > 0 and work[left - 1] >= score * 0.45:
            left -= 1

        right = index
        while right < len(work) - 1 and work[right + 1] >= score * 0.45:
            right += 1

        center = int(round((left + right) / 2))
        if all(abs(center - existing) >= min_separation for existing in peaks):
            peaks.append(center)

        zero_left = max(0, center - min_separation)
        zero_right = min(len(work), center + min_separation + 1)
        work[zero_left:zero_right] = 0

    return sorted(peaks)


def _cluster_weighted_positions(candidates, min_separation):
    clusters = []
    for position, weight in sorted(candidates, key=lambda item: item[0]):
        matched = False
        for cluster in clusters:
            center = cluster["weight_sum_pos"] / cluster["weight_sum"]
            if abs(position - center) <= min_separation:
                cluster["positions"].append(position)
                cluster["weight_sum_pos"] += position * weight
                cluster["weight_sum"] += weight
                matched = True
                break
        if not matched:
            clusters.append({
                "positions": [position],
                "weight_sum_pos": position * weight,
                "weight_sum": weight,
            })

    ranked = []
    for cluster in clusters:
        center = cluster["weight_sum_pos"] / cluster["weight_sum"]
        ranked.append((cluster["weight_sum"], int(round(center))))

    return [center for _, center in sorted(ranked, reverse=True)]


def _hough_grid_lines(gray):
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    h, w = gray.shape
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 180,
        threshold=80,
        minLineLength=max(120, min(w, h) // 5),
        maxLineGap=45,
    )

    vertical_candidates = []
    horizontal_candidates = []
    if lines is None:
        return [], []

    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dx = float(x2 - x1)
        dy = float(y2 - y1)
        length = float(np.hypot(dx, dy))
        if length < max(120, min(w, h) * 0.18):
            continue

        angle = abs(float(np.degrees(np.arctan2(dy, dx))))
        if angle > 90:
            angle = 180 - angle

        if angle >= 75:
            vertical_candidates.append(((float(x1) + float(x2)) / 2.0, length))
        elif angle <= 15:
            horizontal_candidates.append(((float(y1) + float(y2)) / 2.0, length))

    x_lines = _cluster_weighted_positions(vertical_candidates, max(35, w // 18))[:2]
    y_lines = _cluster_weighted_positions(horizontal_candidates, max(30, h // 18))[:2]
    return sorted(x_lines), sorted(y_lines)


def _extract_line_segments(mask):
    """
    Finds connected components in a directional (vertical or horizontal)
    morphology mask and returns them as candidate line segments.
    """
    num, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    segments = []
    for i in range(1, num):
        x, y, w, h, area = stats[i]
        segments.append({
            "label": i,
            "x0": int(x), "y0": int(y),
            "x1": int(x + w), "y1": int(y + h),
            "w": int(w), "h": int(h),
            "area": int(area),
            "cx": float(centroids[i][0]),
            "cy": float(centroids[i][1]),
        })
    return segments, labels


def _fit_line_to_component(labels, label_ids):
    if isinstance(label_ids, (int, np.integer)):
        mask = (labels == label_ids)
    else:
        mask = np.isin(labels, label_ids)
    ys, xs = np.where(mask)
    pts = np.column_stack([xs, ys]).astype(np.float32)
    vx, vy, x0, y0 = cv2.fitLine(pts, cv2.DIST_L2, 0, 0.01, 0.01).flatten()
    return (float(x0), float(y0), float(vx), float(vy))


def _intersect_lines(l1, l2):
    x1, y1, vx1, vy1 = l1
    x2, y2, vx2, vy2 = l2
    denom = vx1 * vy2 - vy1 * vx2
    if abs(denom) < 1e-9:
        return None
    t = ((x2 - x1) * vy2 - (y2 - y1) * vx2) / denom
    return (x1 + t * vx1, y1 + t * vy1)


def preprocess_gray(img):
    # Board ink may be black, green, blue, or another dark colour.  Earlier
    # code whitened saturated pixels as presumed distractors, which could
    # erase the actual grid when camera white balance improved.  Geometry is
    # responsible for rejecting rails/belts; localization must retain ink of
    # every colour.
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    channels = img.astype(np.int16)
    channel_max = np.max(channels, axis=2)
    channel_min = np.min(channels, axis=2)
    # Ignore only bright, highly saturated screen/annotation overlays. Dark
    # coloured marker ink (the real green grid and blue X) is retained.
    bright_overlay = (channel_max >= 220) & ((channel_max - channel_min) >= 100)
    gray[bright_overlay] = 255
    return gray


def merge_segments(segments, is_vertical, img_w, img_h):
    """
    Assembles fragmented grid-line pieces into whole lines.

    A real internal grid line is often broken into several collinear
    fragments (a mark crosses it, ink is faint, morphology splits it). These
    must be reunited so the line's true full-board extent is measurable.

    Two failure modes are avoided intrinsically, without any coordinate or
    size target:
      - Cross-axis contamination: a mark stroke sitting a few pixels to the
        side of a grid line must not be absorbed into it. Guarded by a tight
        cross-axis tolerance around each group's ink-weighted centre.
      - Bridging to off-board structure (e.g. the gondola legs/belts that sit
        directly below the board at the same x): guarded by a modest along-axis
        gap limit. Genuine grid-line breaks are small (a mark's width); the
        gap down to the gondola is far larger, so a modest limit separates them
        while still reuniting true fragments.
    """
    if not segments:
        return []

    if is_vertical:
        pos = lambda s: s["cx"]
        lo = lambda s: s["y0"]
        hi = lambda s: s["y1"]
        tol = max(6, img_w * 0.012)
    else:
        pos = lambda s: s["cy"]
        lo = lambda s: s["x0"]
        hi = lambda s: s["x1"]
        # Horizontal plotter strokes bow slightly under belt geometry. Allow
        # adjacent fragments a modest vertical offset so one physical stroke
        # is not split at the curve, while the along-axis gap rules below
        # still prevent unrelated scene structure from being joined.
        tol = max(8, img_h * 0.022)

    extent = lambda s: hi(s) - lo(s)
    # Small gaps (a mark crossing a line) reunite fragments of any size. Larger
    # gaps are only bridged between two substantial, comparably-long fragments
    # -- this reunites a line broken into long pieces while refusing to reach
    # across empty space to short off-board stubs (gondola legs sit at the same
    # x directly below the board). "Comparable supported extents" is the
    # intrinsic property the grid lines have and stray structure does not.
    max_gap_small = max(30, min(img_w, img_h) * 0.07)
    max_gap_large = max(80, min(img_w, img_h) * 0.2)
    long_extent = max(80, min(img_w, img_h) * 0.18)

    # Sweep in cross-axis position order, growing collinear groups. A fragment
    # joins a group only if it is within `tol` of the group's ink-weighted
    # centre AND stacks with some member under the tiered gap rule.
    groups = []
    for s in sorted(segments, key=pos):
        placed = False
        for g in groups:
            weight = sum(m["area"] for m in g)
            centre = sum(pos(m) * m["area"] for m in g) / weight if weight > 0 else pos(g[0])
            if abs(pos(s) - centre) > tol:
                continue
            for member in g:
                gap = max(lo(s), lo(member)) - min(hi(s), hi(member))
                if gap <= max_gap_small:
                    placed = True
                elif (gap <= max_gap_large and
                          extent(s) >= long_extent and extent(member) >= long_extent):
                    placed = True
                if placed:
                    g.append(s)
                    break
            if placed:
                break
        if not placed:
            groups.append([s])

    merged_segments = []
    for g in groups:
        labels = []
        for s in g:
            if isinstance(s["label"], list):
                labels.extend(s["label"])
            else:
                labels.append(s["label"])

        x0 = min(s["x0"] for s in g)
        y0 = min(s["y0"] for s in g)
        x1 = max(s["x1"] for s in g)
        y1 = max(s["y1"] for s in g)
        total_area = sum(s["area"] for s in g)

        sum_cx = sum(s["cx"] * s["area"] for s in g)
        sum_cy = sum(s["cy"] * s["area"] for s in g)
        cx = sum_cx / total_area if total_area > 0 else sum(s["cx"] for s in g) / len(g)
        cy = sum_cy / total_area if total_area > 0 else sum(s["cy"] for s in g) / len(g)

        merged_segments.append({
            "label": labels,
            "x0": x0, "y0": y0,
            "x1": x1, "y1": y1,
            "w": x1 - x0,
            "h": y1 - y0,
            "area": total_area,
            "cx": cx,
            "cy": cy
        })

    return merged_segments


def _locate_board_geometry(img):
    """
    Locates the tic-tac-toe grid anywhere in a full camera frame and returns its
    four inner corners, or (None, info) on failure.

    Strategy: the drawn grid is the only structure in the scene made of two
    near-vertical and two near-horizontal strokes that mutually cross with
    roughly square spacing (a '#'). Belts/cables are diagonal, the top rail and
    ceiling edge are near-full-frame-width, glare blobs are not thin lines.

    This is the whole search. `locate_board` wraps it to also produce the
    canonical warp; callers that only need the geometry use this directly so a
    600x600 perspective warp is not built and thrown away on every frame.
    """
    gray = preprocess_gray(img)
    h, w = gray.shape
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    thresh = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 5,
    )

    min_len = max(20, min(w, h) // 14)
    vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 13))
    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (13, 1))
    vertical = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, vertical_kernel)
    horizontal = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, horizontal_kernel)

    v_segments, v_labels = _extract_line_segments(vertical)
    h_segments, h_labels = _extract_line_segments(horizontal)

    v_merged = merge_segments(v_segments, True, w, h)
    h_merged = merge_segments(h_segments, False, w, h)

    def keep_vertical(s):
        return (
            s["h"] >= min_len and
            s["h"] <= h * 0.9 and
            s["w"] <= max(12, s["h"] * 0.45)
        )

    def keep_horizontal(s):
        return (
            s["w"] >= min_len and
            s["w"] <= w * 0.9 and
            s["h"] <= max(12, s["w"] * 0.45)
        )

    v_candidates = [s for s in v_merged if keep_vertical(s)]
    h_candidates = [s for s in h_merged if keep_horizontal(s)]

    # Keep the strongest candidates to bound the pair search.
    v_candidates = sorted(v_candidates, key=lambda s: -s["area"])[:24]
    h_candidates = sorted(h_candidates, key=lambda s: -s["area"])[:24]

    info = {
        "mode": "not-found",
        "v_candidates": len(v_candidates),
        "h_candidates": len(h_candidates),
    }

    best_overall = None

    for i in range(len(v_candidates)):
        for j in range(i + 1, len(v_candidates)):
            v_pair = sorted([v_candidates[i], v_candidates[j]], key=lambda s: s["cx"])
            dx = v_pair[1]["cx"] - v_pair[0]["cx"]
            if not (min(w, h) * 0.05 <= dx <= w * 0.45):
                continue
            for k in range(len(h_candidates)):
                for m in range(k + 1, len(h_candidates)):
                    h_pair = sorted([h_candidates[k], h_candidates[m]], key=lambda s: s["cy"])
                    dy = h_pair[1]["cy"] - h_pair[0]["cy"]
                    if not (min(w, h) * 0.05 <= dy <= h * 0.45):
                        continue
                    # Cells must be roughly square (allow perspective skew).
                    ratio = dx / dy
                    if not (0.5 <= ratio <= 2.0):
                        continue
                    # '#' topology: every horizontal must span across both
                    # verticals, every vertical across both horizontals.
                    slack_x = dx * 0.45
                    slack_y = dy * 0.45
                    crossing = all(
                        hs["x0"] - slack_x <= vs["cx"] <= hs["x1"] + slack_x
                        for hs in h_pair for vs in v_pair
                    ) and all(
                        vs["y0"] - slack_y <= hs["cy"] <= vs["y1"] + slack_y
                        for vs in v_pair for hs in h_pair
                    )
                    if not crossing:
                        continue

                    # Calculate candidate intersections
                    v_lines_cand = [_fit_line_to_component(v_labels, s["label"]) for s in v_pair]
                    h_lines_cand = [_fit_line_to_component(h_labels, s["label"]) for s in h_pair]
                    p_tl_c = _intersect_lines(h_lines_cand[0], v_lines_cand[0])
                    p_tr_c = _intersect_lines(h_lines_cand[0], v_lines_cand[1])
                    p_br_c = _intersect_lines(h_lines_cand[1], v_lines_cand[1])
                    p_bl_c = _intersect_lines(h_lines_cand[1], v_lines_cand[0])

                    if any(p is None for p in (p_tl_c, p_tr_c, p_br_c, p_bl_c)):
                        continue

                    # Validate coordinate ordering to represent a plausible convex two-by-two grid
                    if not (p_tr_c[0] > p_tl_c[0] and p_br_c[0] > p_bl_c[0] and p_bl_c[1] > p_tl_c[1] and p_br_c[1] > p_tr_c[1]):
                        continue

                    # Validate scale/size of the grid
                    grid_w = min(p_tr_c[0] - p_tl_c[0], p_br_c[0] - p_bl_c[0])
                    grid_h = min(p_bl_c[1] - p_tl_c[1], p_br_c[1] - p_tr_c[1])
                    if grid_w < min(w, h) * 0.05 or grid_h < min(w, h) * 0.05:
                        continue

                    # Validate that intersections do not hug image borders
                    border_margin_x = max(10, w * 0.02)
                    border_margin_y = max(10, h * 0.02)
                    if any(px <= border_margin_x or px >= w - border_margin_x or py <= border_margin_y or py >= h - border_margin_y for px, py in (p_tl_c, p_tr_c, p_br_c, p_bl_c)):
                        continue

                    # Centering score (weak resolution-normalized tiebreaker)
                    gc_x = (p_tl_c[0] + p_tr_c[0] + p_br_c[0] + p_bl_c[0]) / 4.0
                    gc_y = (p_tl_c[1] + p_tr_c[1] + p_br_c[1] + p_bl_c[1]) / 4.0
                    dist_from_ctr = np.hypot(gc_x - w/2.0, gc_y - h/2.0)
                    centering_score = 1.0 - 0.05 * (dist_from_ctr / (min(w, h) + 1e-9))

                    # Intrinsic # geometry scoring
                    # 1. Parallelism (dot product of fit line unit vectors)
                    parallelism_v = abs(v_lines_cand[0][2]*v_lines_cand[1][2] + v_lines_cand[0][3]*v_lines_cand[1][3])
                    parallelism_h = abs(h_lines_cand[0][2]*h_lines_cand[1][2] + h_lines_cand[0][3]*h_lines_cand[1][3])

                    # 2. Similar pair lengths
                    len_v0 = v_pair[0]["h"]
                    len_v1 = v_pair[1]["h"]
                    len_h0 = h_pair[0]["w"]
                    len_h1 = h_pair[1]["w"]
                    pair_length_score_v = min(len_v0, len_v1) / max(len_v0, len_v1)
                    pair_length_score_h = min(len_h0, len_h1) / max(len_h0, len_h1)

                    # 3. Mutual crossing/overlap & grid continuity
                    y_top = (p_tl_c[1] + p_tr_c[1]) / 2.0
                    y_bot = (p_bl_c[1] + p_br_c[1]) / 2.0
                    dy_cell = max(1e-9, y_bot - y_top)

                    x_left = (p_tl_c[0] + p_bl_c[0]) / 2.0
                    x_right = (p_tr_c[0] + p_br_c[0]) / 2.0
                    dx_cell = max(1e-9, x_right - x_left)

                    ext_v0_top = (y_top - v_pair[0]["y0"]) / dy_cell
                    ext_v0_bot = (v_pair[0]["y1"] - y_bot) / dy_cell
                    ext_v1_top = (y_top - v_pair[1]["y0"]) / dy_cell
                    ext_v1_bot = (v_pair[1]["y1"] - y_bot) / dy_cell

                    ext_h0_left = (x_left - h_pair[0]["x0"]) / dx_cell
                    ext_h0_right = (h_pair[0]["x1"] - x_right) / dx_cell
                    ext_h1_left = (x_left - h_pair[1]["x0"]) / dx_cell
                    ext_h1_right = (h_pair[1]["x1"] - x_right) / dx_cell

                    # Hard extensions check: must extend substantially beyond both crossings (at least 0.35 cell spacing)
                    ext_ratios = [
                        ext_v0_top, ext_v0_bot,
                        ext_v1_top, ext_v1_bot,
                        ext_h0_left, ext_h0_right,
                        ext_h1_left, ext_h1_right
                    ]
                    if min(ext_ratios) < 0.35:
                        continue

                    # Paired lengths similarity checking
                    ratio_v = min(len_v0, len_v1) / max(len_v0, len_v1)
                    ratio_h = min(len_h0, len_h1) / max(len_h0, len_h1)
                    avg_v = (len_v0 + len_v1) / 2.0
                    avg_h = (len_h0 + len_h1) / 2.0
                    ratio_vh = min(avg_v, avg_h) / max(avg_v, avg_h)

                    # Soft/hard thresholds for similarity
                    if ratio_v < 0.40 or ratio_h < 0.40 or ratio_vh < 0.40:
                        continue

                    # Supported span consistent with 3x3 grid (ratio of line length to spacing >= 1.6)
                    span_v0 = len_v0 / dy_cell
                    span_v1 = len_v1 / dy_cell
                    span_h0 = len_h0 / dx_cell
                    span_h1 = len_h1 / dx_cell

                    if min(span_v0, span_v1, span_h0, span_h1) < 1.6:
                        continue

                    # Calculate continuity score (penalizes shorter extensions, rewards close to 1.0 or more)
                    continuity_score = np.prod([min(1.0, max(0.0, r / 0.8)) for r in ext_ratios])

                    # 4. Mismatched/chimera line extent penalties
                    diff_v_top = abs(ext_v0_top - ext_v1_top)
                    diff_v_bot = abs(ext_v0_bot - ext_v1_bot)
                    diff_h_left = abs(ext_h0_left - ext_h1_left)
                    diff_h_right = abs(ext_h0_right - ext_h1_right)

                    mismatch_v_top = diff_v_top / max(0.1, ext_v0_top, ext_v1_top)
                    mismatch_v_bot = diff_v_bot / max(0.1, ext_v0_bot, ext_v1_bot)
                    mismatch_h_left = diff_h_left / max(0.1, ext_h0_left, ext_h1_left)
                    mismatch_h_right = diff_h_right / max(0.1, ext_h0_right, ext_h1_right)

                    mismatch_penalty = np.exp(-0.25 * (mismatch_v_top + mismatch_v_bot + mismatch_h_left + mismatch_h_right))

                    # 5. Size suitability (resolution-normalized area ratio)
                    grid_area = dx_cell * dy_cell
                    img_area = w * h
                    size_ratio = grid_area / img_area
                    if 0.005 <= size_ratio <= 0.6:
                        size_score = 1.0
                    else:
                        size_score = np.exp(-((size_ratio - 0.1) ** 2) / 0.02)

                    squareness = min(ratio, 1.0 / ratio)

                    # Topology-based score
                    score = (
                        squareness *
                        parallelism_v *
                        parallelism_h *
                        pair_length_score_v *
                        pair_length_score_h *
                        continuity_score *
                        mismatch_penalty *
                        size_score *
                        centering_score *
                        ratio_v *
                        ratio_h *
                        ratio_vh
                    )

                    cand_corners = [[round(float(px), 1), round(float(py), 1)] for px, py in (p_tl_c, p_tr_c, p_br_c, p_bl_c)]

                    candidate_entry = {
                        "score": score,
                        "corners": cand_corners
                    }

                    if best_overall is None or score > best_overall["score"]:
                        best_overall = candidate_entry

    best = best_overall

    if best is None:
        return None, info

    p_tl, p_tr, p_br, p_bl = best["corners"]

    info.update({
        "mode": "located",
        "inner_corners": [[round(float(px), 1), round(float(py), 1)] for px, py in (p_tl, p_tr, p_br, p_bl)],
        "score": round(float(best["score"]), 3),
    })
    return [p_tl, p_tr, p_br, p_bl], info


def locate_board(img, canonical_size=600, pad=0):
    """
    Locates the grid and returns a canonical top-down warp of the board region,
    or (None, info) on failure.
    """
    corners, info = _locate_board_geometry(img)
    if corners is None:
        return None, info

    # The four intersections are the inner grid corners, i.e. the points at
    # (1/3,1/3)..(2/3,2/3) of the board. Map them so the full board (plus a
    # small pad so edge strokes are not clipped) fills the canonical image.
    warped = _warp_board_from_inner_corners(
        img, corners, canonical_size=canonical_size, pad=pad,
    )
    return warped, info


def detect_grid_boundaries(img):
    """
    Finds the two strongest internal vertical and horizontal grid lines.
    If successful, returns cell boundaries using image edges plus those lines.
    Falls back to equal thirds when the board lines are not confidently visible.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    thresh = cv2.adaptiveThreshold(
        blurred,
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        31,
        9,
    )

    h, w = thresh.shape
    vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, max(25, h // 5)))
    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(25, w // 5), 3))
    vertical = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, vertical_kernel)
    horizontal = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, horizontal_kernel)

    x_scores = np.sum(vertical > 0, axis=0)
    y_scores = np.sum(horizontal > 0, axis=1)
    x_lines = _peak_centers(x_scores, min_separation=max(40, w // 8), min_score=max(20, h * 0.12))
    y_lines = _peak_centers(y_scores, min_separation=max(40, h // 8), min_score=max(20, w * 0.12))

    hough_x_lines, hough_y_lines = _hough_grid_lines(gray)
    if len(x_lines) < 2 and len(hough_x_lines) == 2:
        x_lines = hough_x_lines
    if len(y_lines) < 2 and len(hough_y_lines) == 2:
        y_lines = hough_y_lines

    if len(x_lines) == 2 and len(y_lines) == 2:
        return [0, x_lines[0], x_lines[1], w], [0, y_lines[0], y_lines[1], h], {
            "mode": "detected-grid",
            "x_lines": x_lines,
            "y_lines": y_lines,
            "hough_x_lines": hough_x_lines,
            "hough_y_lines": hough_y_lines,
        }

    return [0, w // 3, (2 * w) // 3, w], [0, h // 3, (2 * h) // 3, h], {
        "mode": "equal-thirds",
        "x_lines": x_lines,
        "y_lines": y_lines,
        "hough_x_lines": hough_x_lines,
        "hough_y_lines": hough_y_lines,
    }



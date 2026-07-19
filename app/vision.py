"""Production computer-vision slice for the wall-plotter Tic-Tac-Toe game.

Transported verbatim from the physical `cv-camera` implementation that was
developed and debugged against the real camera and wall board. Algorithms,
thresholds, status strings and return shapes are unchanged; only code that is
unreachable from the live camera game path has been removed.
"""

import numpy as np
import cv2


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


def _warp_board_from_inner_corners(img, corners, canonical_size=600, pad=0):
    """Warp a board using its four already-localized inner intersections."""
    span = canonical_size - 2 * pad
    a = pad + span / 3.0
    b = pad + 2.0 * span / 3.0
    src = np.float32(corners)
    dst = np.float32([[a, a], [b, a], [b, b], [a, b]])
    H = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(
        img, H, (canonical_size, canonical_size),
        flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE,
    )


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


def parse_roi(roi_str):
    """
    Parses a comma-separated ROI string (x,y,w,h) into a tuple of 4 integers.
    Raises ValueError on invalid format or non-integer values.
    """
    if not roi_str:
        return None
    parts = [p.strip() for p in roi_str.split(",")]
    if len(parts) != 4:
        raise ValueError(f"ROI must be format x,y,w,h (got: {roi_str})")
    try:
        x, y, w, h = map(int, parts)
    except ValueError as e:
        raise ValueError(f"ROI values must be integers (got: {roi_str})") from e
    return (x, y, w, h)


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
                return frame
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
                        center_occupancy <= 0.12 and
                        0.05 <= density <= 0.42 and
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
        rows, _ = classify_normalized_board(warped)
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

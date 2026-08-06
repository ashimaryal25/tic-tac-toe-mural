import numpy as np
import cv2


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



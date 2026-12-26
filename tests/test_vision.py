"""Deterministic CV tests transported from the source project's test_game_loop.py.

Every assertion here encodes the behaviour of the production `cv-camera`
implementation. Tests that exercised the retired `analyze_board` /
`analyze_board_ex` classifier, the `cv-image` still path, or the game-loop
orchestration in `cv_runtime` are intentionally absent: that code is not part
of this stage.
"""

import contextlib
import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from app import vision


def generate_localizable_board(board_state=None):
    size = 600
    img = np.ones((size, size, 3), dtype=np.uint8) * 255
    # Draw 2 vertical grid lines (y in 50..550, length 500)
    cv2.line(img, (200, 50), (200, 550), (0, 0, 0), 4)
    cv2.line(img, (400, 50), (400, 550), (0, 0, 0), 4)
    # Draw 2 horizontal grid lines (x in 50..550, length 500)
    cv2.line(img, (50, 200), (550, 200), (0, 0, 0), 4)
    cv2.line(img, (50, 400), (550, 400), (0, 0, 0), 4)

    if board_state:
        for r in range(3):
            for c in range(3):
                val = board_state[r][c]
                x1 = c * 200
                y1 = r * 200
                if val == "X":
                    cv2.line(img, (x1 + 40, y1 + 40), (x1 + 160, y1 + 160), (0, 0, 0), 8)
                    cv2.line(img, (x1 + 160, y1 + 40), (x1 + 40, y1 + 160), (0, 0, 0), 8)
                elif val == "O":
                    cv2.circle(img, (x1 + 100, y1 + 100), 60, (0, 0, 0), 8)
    return img


class TestGridLocalization(unittest.TestCase):
    def test_synthetic_grid_localization_success(self):
        # Create a white background 600x600 image
        img = np.ones((600, 600, 3), dtype=np.uint8) * 255
        # Draw 2 vertical grid lines (e.g., at x=220, x=380, y=120..470, length 350)
        cv2.line(img, (220, 120), (220, 470), (0, 0, 0), 6)
        cv2.line(img, (380, 120), (380, 470), (0, 0, 0), 6)
        # Draw 2 horizontal grid lines (e.g., at y=220, y=380, x=120..470, length 350)
        cv2.line(img, (120, 220), (470, 220), (0, 0, 0), 6)
        cv2.line(img, (120, 380), (470, 380), (0, 0, 0), 6)

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")
        self.assertTrue("inner_corners" in info)

    def test_perspective_fullframe_synthetic_grid(self):
        # Generate a synthetic 600x600 image with a clear 2x2 grid in the center
        img = np.ones((600, 600, 3), dtype=np.uint8) * 255
        # Vertical lines (x=200, x=400)
        cv2.line(img, (200, 50), (200, 550), (0, 0, 0), 4)
        cv2.line(img, (400, 50), (400, 550), (0, 0, 0), 4)
        # Horizontal lines (y=200, y=400)
        cv2.line(img, (50, 200), (550, 200), (0, 0, 0), 4)
        cv2.line(img, (50, 400), (550, 400), (0, 0, 0), 4)

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")
        # Check corners are close to intersections: (200, 200), (400, 200), (400, 400), (200, 400)
        corners = info["inner_corners"]
        self.assertAlmostEqual(corners[0][0], 200, delta=10)
        self.assertAlmostEqual(corners[0][1], 200, delta=10)
        self.assertAlmostEqual(corners[2][0], 400, delta=10)
        self.assertAlmostEqual(corners[2][1], 400, delta=10)

    def test_localization_failure_fails_closed(self):
        # Image with random/no lines (should fail localization)
        img = np.ones((600, 600, 3), dtype=np.uint8) * 255
        warped, info = vision.locate_board(img)
        self.assertIsNone(warped)
        self.assertEqual(info["mode"], "not-found")

    def test_small_cluttered_grid_localization(self):
        # Create a white background 640x480 image
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255

        # 1. Add distractors (clutter)
        # Long rail: near-full-width horizontal line (thickness 12)
        cv2.line(img, (10, 95), (630, 95), (0, 0, 0), 12)
        # Diagonal belts
        cv2.line(img, (10, 20), (300, 180), (0, 0, 0), 6)

        # 2. Add the small, faint, fragmented physical grid
        # Inner intersections should be at: x=374, x=420 and y=270, y=314
        # Vertical 1 (x=374): split into top and bottom segments
        cv2.line(img, (374, 226), (374, 270), (0, 0, 0), 3)
        cv2.line(img, (374, 276), (374, 340), (0, 0, 0), 3)
        # Vertical 2 (x=420): split into top and bottom segments
        cv2.line(img, (420, 225), (420, 278), (0, 0, 0), 3)
        cv2.line(img, (420, 284), (420, 340), (0, 0, 0), 3)
        # Horizontal 1 (y=270): split into left and right segments
        cv2.line(img, (326, 270), (398, 270), (0, 0, 0), 3)
        cv2.line(img, (404, 270), (468, 270), (0, 0, 0), 3)
        # Horizontal 2 (y=314): solid line
        cv2.line(img, (327, 314), (469, 314), (0, 0, 0), 3)

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")
        corners = info["inner_corners"]
        # Top-left intersection
        self.assertAlmostEqual(corners[0][0], 374, delta=5)
        self.assertAlmostEqual(corners[0][1], 270, delta=5)
        # Bottom-right intersection
        self.assertAlmostEqual(corners[2][0], 420, delta=5)
        self.assertAlmostEqual(corners[2][1], 314, delta=5)

    def test_rejected_geometry_fragmentation_regression(self):
        # Image representing the exact fragmented physical geometry from webcam index 1
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255

        # Drawing left vertical line: clean, but starts at y=2, ends at y=363 (fragmented/short)
        cv2.line(img, (385, 2), (385, 363), (0, 0, 0), 3)

        # Drawing right vertical line: split with a large gap and misaligned noise fragment
        cv2.line(img, (435, 2), (435, 209), (0, 0, 0), 3)
        # Misaligned noise fragment in the gap: x=421, y=224..269
        cv2.line(img, (421, 224), (421, 269), (0, 0, 0), 3)
        # Bottom part of right vertical line: x=435, y=271..423
        cv2.line(img, (435, 271), (435, 423), (0, 0, 0), 3)

        # Drawing top horizontal line: x=362 to x=633, y=263
        cv2.line(img, (362, 263), (633, 263), (0, 0, 0), 3)

        # Drawing bottom horizontal line: x=330 to x=472, y=309
        cv2.line(img, (330, 309), (472, 309), (0, 0, 0), 3)

        # Draw blue/green overlay lines (distractors) to check that they are successfully filtered out
        # Blue line near y=270, green line near x=400
        cv2.line(img, (10, 270), (600, 270), (255, 0, 0), 4)  # blue
        cv2.line(img, (400, 10), (400, 470), (0, 255, 0), 4)  # green

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")

        # Verify it located the correct physical grid, not the overlays or other structures
        corners = info["inner_corners"]
        self.assertAlmostEqual(corners[0][0], 385, delta=6)
        self.assertAlmostEqual(corners[0][1], 263, delta=6)
        self.assertAlmostEqual(corners[2][0], 435, delta=6)
        self.assertAlmostEqual(corners[2][1], 309, delta=6)

    def test_translated_scaled_cluttered_grid_localization(self):
        # Create a white background 640x480 image
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255

        # 1. Distractors / Clutter
        # Long rail near the bottom
        cv2.line(img, (20, 420), (620, 420), (0, 0, 0), 10)
        # Diagonal distractor line
        cv2.line(img, (400, 50), (600, 350), (0, 0, 0), 5)

        # 2. Translated and scaled grid
        # Center is at (220, 200), cell size dx_cell = 70, dy_cell = 70
        # Verticals at x = 185 and x = 255, spanning y in [100, 300]
        cv2.line(img, (185, 100), (185, 300), (0, 0, 0), 4)
        cv2.line(img, (255, 100), (255, 300), (0, 0, 0), 4)
        # Horizontals at y = 165 and y = 235, spanning x in [120, 320]
        cv2.line(img, (120, 165), (320, 165), (0, 0, 0), 4)
        cv2.line(img, (120, 235), (320, 235), (0, 0, 0), 4)

        # Blue/green overlay lines (distractors)
        cv2.line(img, (10, 80), (600, 80), (255, 0, 0), 4)  # blue
        cv2.line(img, (350, 10), (350, 470), (0, 255, 0), 4)  # green

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")

        corners = info["inner_corners"]
        # Expected intersections: (185, 165), (255, 165), (255, 235), (185, 235)
        self.assertAlmostEqual(corners[0][0], 185, delta=6)
        self.assertAlmostEqual(corners[0][1], 165, delta=6)
        self.assertAlmostEqual(corners[2][0], 255, delta=6)
        self.assertAlmostEqual(corners[2][1], 235, delta=6)


class TestDenseBoardLocalization(unittest.TestCase):
    """
    Single-frame localization on a fully-played board, where dense X/O ink can
    fabricate small '#'-like crossings. Marks are drawn in black -- the worst
    case, since preprocess_gray whitens saturated colour ink but not black, so
    black marks are the segments most able to masquerade as grid lines.
    """

    @staticmethod
    def _draw_real_grid(img, vx, hy):
        # Two internal verticals at vx=(x0,x1), two horizontals at hy=(y0,y1),
        # each spanning the full 3-cell board (~1 cell beyond each crossing).
        dx = vx[1] - vx[0]
        dy = hy[1] - hy[0]
        top = hy[0] - dy
        bot = hy[1] + dy
        left = vx[0] - dx
        right = vx[1] + dx
        for x in vx:
            cv2.line(img, (x, top), (x, bot), (0, 0, 0), 2)
        for y in hy:
            cv2.line(img, (left, y), (right, y), (0, 0, 0), 2)

    @staticmethod
    def _draw_marks(img):
        # X and O strokes scattered through the cells (black, unsaturated).
        cv2.line(img, (250, 175), (285, 210), (0, 0, 0), 3)
        cv2.line(img, (285, 175), (250, 210), (0, 0, 0), 3)
        cv2.circle(img, (330, 195), 16, (0, 0, 0), 3)
        cv2.line(img, (300, 255), (335, 290), (0, 0, 0), 3)
        cv2.line(img, (335, 255), (300, 290), (0, 0, 0), 3)
        cv2.circle(img, (270, 270), 15, (0, 0, 0), 3)
        cv2.line(img, (255, 300), (290, 335), (0, 0, 0), 3)

    def test_dense_legal_state_selects_real_grid_over_mark_hash(self):
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255
        # Real grid: internal crossings at (280,200),(360,200),(360,280),(280,280).
        self._draw_real_grid(img, vx=(280, 360), hy=(200, 280))
        self._draw_marks(img)

        # A small tight fake '#' fabricated from short mark strokes elsewhere
        # (inner spacing ~22 px, far smaller than the real ~80 px board).
        cv2.line(img, (120, 95), (120, 150), (0, 0, 0), 3)
        cv2.line(img, (142, 95), (142, 150), (0, 0, 0), 3)
        cv2.line(img, (100, 112), (162, 112), (0, 0, 0), 3)
        cv2.line(img, (100, 134), (162, 134), (0, 0, 0), 3)

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")
        corners = info["inner_corners"]
        # Must lock onto the real grid, not the fake mark-hash.
        self.assertAlmostEqual(corners[0][0], 280, delta=12)
        self.assertAlmostEqual(corners[0][1], 200, delta=12)
        self.assertAlmostEqual(corners[2][0], 360, delta=12)
        self.assertAlmostEqual(corners[2][1], 280, delta=12)

    def test_fragmented_faint_real_grid_localizes(self):
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255
        # Real internal crossings at (280,200),(360,200),(360,280),(280,280),
        # but every line is broken into small-gap fragments (a mark crossed it)
        # and drawn thin/faint (grey) to model worn marker ink.
        faint = (150, 150, 150)
        # Left vertical x=280, board span y=120..360 with two small gaps.
        cv2.line(img, (280, 120), (280, 196), faint, 2)
        cv2.line(img, (280, 204), (280, 276), faint, 2)
        cv2.line(img, (280, 284), (280, 360), faint, 2)
        # Right vertical x=360.
        cv2.line(img, (360, 120), (360, 196), faint, 2)
        cv2.line(img, (360, 204), (360, 360), faint, 2)
        # Top horizontal y=200, board span x=200..440 with a gap.
        cv2.line(img, (200, 200), (356, 200), faint, 2)
        cv2.line(img, (364, 200), (440, 200), faint, 2)
        # Bottom horizontal y=280.
        cv2.line(img, (200, 280), (276, 280), faint, 2)
        cv2.line(img, (284, 280), (440, 280), faint, 2)

        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")
        corners = info["inner_corners"]
        self.assertAlmostEqual(corners[0][0], 280, delta=10)
        self.assertAlmostEqual(corners[0][1], 200, delta=10)
        self.assertAlmostEqual(corners[2][0], 360, delta=10)
        self.assertAlmostEqual(corners[2][1], 280, delta=10)

    def test_dense_marks_only_no_grid_fails_closed(self):
        img = np.ones((480, 640, 3), dtype=np.uint8) * 255
        # A dense field of X/O marks but NO grid lines at all: must not
        # hallucinate a board from mark crossings.
        self._draw_marks(img)
        cv2.line(img, (400, 175), (435, 210), (0, 0, 0), 3)
        cv2.line(img, (435, 175), (400, 210), (0, 0, 0), 3)
        cv2.circle(img, (420, 270), 16, (0, 0, 0), 3)
        cv2.line(img, (405, 300), (440, 335), (0, 0, 0), 3)
        cv2.line(img, (440, 300), (405, 335), (0, 0, 0), 3)

        warped, info = vision.locate_board(img)
        self.assertIsNone(warped)
        self.assertEqual(info["mode"], "not-found")


class TestFullBoardBootstrap(unittest.TestCase):
    def test_single_diagonal_obstruction_is_ignored(self):
        image = np.ones((600, 600, 3), dtype=np.uint8) * 255
        cv2.line(image, (30, 30), (170, 170), (0, 0, 0), 4)

        rows, details = vision.classify_normalized_board(image)
        cell = next(item for item in details if item["row"] == 0 and item["col"] == 0)

        self.assertEqual(rows[0][0], ".")
        self.assertEqual(cell["status"], "single_diagonal")

    def test_thin_hollow_circle_is_called_o(self):
        image = np.ones((600, 600, 3), dtype=np.uint8) * 255
        for start, end in (
            ((200, 0), (200, 600)),
            ((400, 0), (400, 600)),
            ((0, 200), (600, 200)),
            ((0, 400), (600, 400)),
        ):
            cv2.line(image, start, end, (0, 0, 0), 4)
        cv2.circle(image, (500, 100), 60, (0, 0, 0), 1)

        rows, _ = vision.classify_normalized_board(image)

        self.assertEqual(rows[0][2], "O")

    def test_off_center_x_with_two_long_diagonals_is_not_called_o(self):
        image = np.ones((600, 600, 3), dtype=np.uint8) * 255
        for start, end in (
            ((200, 0), (200, 600)),
            ((400, 0), (400, 600)),
            ((0, 200), (600, 200)),
            ((0, 400), (600, 400)),
        ):
            cv2.line(image, start, end, (0, 0, 0), 4)

        # Asymmetric X modeled after the physical bottom-right failure: its
        # crossing is left of the component bounding-box center, but both
        # opposing diagonal stroke families are long and unambiguous.
        cv2.line(image, (450, 430), (510, 540), (0, 0, 0), 2)
        cv2.line(image, (570, 430), (450, 530), (0, 0, 0), 2)

        rows, details = vision.classify_normalized_board(image)
        cell = next(item for item in details if item["row"] == 2 and item["col"] == 2)

        self.assertEqual(rows[2][2], "X")
        self.assertLess(cell["center_occupancy"], 0.16)
        self.assertGreater(cell["positive_diagonal"], 100.0)
        self.assertGreater(cell["negative_diagonal"], 100.0)

    def test_reads_complete_legal_state_from_cached_geometry(self):
        expected = [
            ["X", "X", "O"],
            ["", "O", ""],
            ["", "", ""],
        ]
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = generate_localizable_board(expected)

        board, status, debug = vision.read_board_state(
            [marked] * 5, corners=locate_info["inner_corners"]
        )

        self.assertEqual(status, "success")
        self.assertEqual(board, expected)
        self.assertIn("corners", debug)

    def test_cached_dense_reference_never_relocalizes(self):
        expected = [
            ["X", "X", "O"],
            ["", "O", ""],
            ["", "", ""],
        ]
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = generate_localizable_board(expected)
        detector = vision.BoardReference()

        # Block every entry point that can search for a grid, so this cannot go
        # vacuous if the internal call path is refactored again.
        searchers = [
            name for name in ("locate_board", "_locate_board_geometry")
            if hasattr(vision, name)
        ]
        self.assertIn("locate_board", searchers)

        with contextlib.ExitStack() as stack:
            mocks = [
                stack.enter_context(patch.object(
                    vision, name,
                    side_effect=AssertionError("cached startup must not search for the grid"),
                ))
                for name in searchers
            ]
            success, status = detector.set_reference(
                [marked] * 5, corners=locate_info["inner_corners"]
            )

        for name, mock in zip(searchers, mocks):
            self.assertEqual(mock.call_count, 0, f"{name} was called")
        self.assertTrue(success)
        self.assertEqual(status, "success")
        self.assertEqual(
            detector.export_geometry()["inner_corners"],
            [[float(v) for v in point] for point in locate_info["inner_corners"]],
        )

    def test_illegal_full_state_fails_closed(self):
        illegal = [
            ["O", "O", ""],
            ["", "", ""],
            ["", "", ""],
        ]
        image = generate_localizable_board(illegal)
        _, locate_info = vision.locate_board(generate_localizable_board())

        board, status, debug = vision.read_board_state(
            [image] * 5, corners=locate_info["inner_corners"]
        )

        self.assertIsNone(board)
        self.assertEqual(status, "illegal_board_state")

    def test_absolute_move_reader_accepts_one_x_in_empty_cell(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = generate_localizable_board([
            ["", "", ""],
            ["", "", ""],
            ["", "X", ""],
        ])

        move, status, debug = vision.read_new_human_move(
            [marked] * 5,
            locate_info["inner_corners"],
            [["", "", ""], ["", "", ""], ["", "", ""]],
        )

        self.assertEqual(status, "accepted")
        self.assertEqual(move, (2, 1))
        self.assertEqual(debug["candidate"], (2, 1))

    def test_absolute_move_reader_never_reclassifies_occupied_cells(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        camera_image = generate_localizable_board([
            ["X", "", ""],
            ["", "O", ""],
            ["", "X", ""],
        ])
        engine_board = [
            ["O", "", ""],
            ["", "X", ""],
            ["", "", ""],
        ]

        move, status, _ = vision.read_new_human_move(
            [camera_image] * 5,
            locate_info["inner_corners"],
            engine_board,
        )

        self.assertEqual(status, "accepted")
        self.assertEqual(move, (2, 1))

    def test_absolute_move_reader_rejects_multiple_new_xs(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = generate_localizable_board([
            ["X", "", ""],
            ["", "", ""],
            ["", "", "X"],
        ])

        move, status, debug = vision.read_new_human_move(
            [marked] * 5,
            locate_info["inner_corners"],
            [["", "", ""], ["", "", ""], ["", "", ""]],
        )

        self.assertIsNone(move)
        self.assertEqual(status, "ambiguous_multiple")
        self.assertEqual(set(debug["moves"]), {(0, 0), (2, 2)})

    def test_absolute_move_reader_reports_no_change_when_nothing_is_drawn(self):
        # Zero new marks must not advance the game: the reader reports
        # "no_change" and offers no candidate.
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)

        move, status, debug = vision.read_new_human_move(
            [empty] * 5,
            locate_info["inner_corners"],
            [["", "", ""], ["", "", ""], ["", "", ""]],
        )

        self.assertIsNone(move)
        self.assertEqual(status, "no_change")
        self.assertNotIn("candidate", debug)

    def test_absolute_move_reader_rejects_a_moving_scene(self):
        # A hand crossing the board between frames must be rejected outright,
        # before any cell is classified.
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        occluded = empty.copy()
        cv2.rectangle(occluded, (60, 60), (540, 540), (30, 30, 30), -1)

        move, status, debug = vision.read_new_human_move(
            [empty, occluded, empty, occluded, empty],
            locate_info["inner_corners"],
            [["", "", ""], ["", "", ""], ["", "", ""]],
        )

        self.assertIsNone(move)
        self.assertEqual(status, "scene_moving")
        self.assertGreater(debug["motion_ratio"], 0.03)

    def test_absolute_robot_verification_checks_commanded_o(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = generate_localizable_board([
            ["", "", "O"],
            ["", "X", ""],
            ["X", "", ""],
        ])

        verified, status, debug = vision.verify_robot_cell(
            [marked] * 5,
            locate_info["inner_corners"],
            expected_move=(0, 2),
        )

        self.assertTrue(verified)
        self.assertEqual(status, "verified")
        self.assertEqual(debug["counts"]["O"], 5)

    def test_absolute_robot_verification_sees_faint_commanded_o(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = empty.copy()
        cv2.circle(marked, (300, 300), 60, (245, 245, 245), 3)

        verified, status, _ = vision.verify_robot_cell(
            [marked] * 5,
            locate_info["inner_corners"],
            expected_move=(1, 1),
        )

        self.assertTrue(verified)
        self.assertEqual(status, "verified")

    def test_absolute_robot_verification_rejects_an_x_in_the_commanded_cell(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        marked = generate_localizable_board([
            ["", "", "X"],
            ["", "", ""],
            ["", "", ""],
        ])

        verified, status, debug = vision.verify_robot_cell(
            [marked] * 5,
            locate_info["inner_corners"],
            expected_move=(0, 2),
        )

        self.assertFalse(verified)
        self.assertEqual(status, "wrong_mark")
        self.assertEqual(debug["counts"]["X"], 5)


class TestBoardReference(unittest.TestCase):
    def setUp(self):
        self.detector = vision.BoardReference(
            localization_tolerance=15.0
        )

    def test_reject_fake_grids_from_marks(self):
        # Create a white background 600x600 image
        img = np.ones((600, 600, 3), dtype=np.uint8) * 255

        # 1. Draw genuine long 3x3 grid (verticals at x=200, x=400; horizontals at y=200, y=400)
        # Vertical lines (length 500)
        cv2.line(img, (200, 50), (200, 550), (0, 0, 0), 4)
        cv2.line(img, (400, 50), (400, 550), (0, 0, 0), 4)
        # Horizontal lines (length 500)
        cv2.line(img, (50, 200), (550, 200), (0, 0, 0), 4)
        cv2.line(img, (50, 400), (550, 400), (0, 0, 0), 4)

        # 2. Draw fake grid structures from short X/O marks
        # Fake grid A: two tiny crossing lines (length 30) forming a small "#" or "+" at (100, 100)
        cv2.line(img, (90, 100), (110, 100), (0, 0, 0), 3)
        cv2.line(img, (100, 90), (100, 110), (0, 0, 0), 3)
        # Fake grid B: an X mark at (500, 100)
        cv2.line(img, (485, 85), (515, 115), (0, 0, 0), 3)
        cv2.line(img, (515, 85), (485, 115), (0, 0, 0), 3)

        # Locate board
        warped, info = vision.locate_board(img)
        self.assertIsNotNone(warped)
        self.assertEqual(info["mode"], "located")
        corners = info["inner_corners"]
        # Inner corners should be (200, 200), (400, 200), (400, 400), (200, 400)
        self.assertAlmostEqual(corners[0][0], 200, delta=10)
        self.assertAlmostEqual(corners[0][1], 200, delta=10)
        self.assertAlmostEqual(corners[2][0], 400, delta=10)
        self.assertAlmostEqual(corners[2][1], 400, delta=10)

    def test_no_real_grid_fails_closed(self):
        # Create a white background 600x600 image
        img = np.ones((600, 600, 3), dtype=np.uint8) * 255

        # Draw only short mark-like segments (no genuine 3x3 grid)
        cv2.line(img, (90, 100), (110, 100), (0, 0, 0), 3)
        cv2.line(img, (100, 90), (100, 110), (0, 0, 0), 3)
        cv2.line(img, (485, 85), (515, 115), (0, 0, 0), 3)
        cv2.line(img, (515, 85), (485, 115), (0, 0, 0), 3)

        warped, info = vision.locate_board(img)
        self.assertIsNone(warped)
        self.assertEqual(info["mode"], "not-found")

    def test_multiframe_reference_localization_inconsistency_fails_closed(self):
        ref = generate_localizable_board()

        rows, cols = ref.shape[:2]
        M = np.float32([[1, 0, 40], [0, 1, 0]])
        shifted_ref = cv2.warpAffine(ref, M, (cols, rows), borderValue=(255, 255, 255))

        frames = [ref, ref, shifted_ref, ref, ref]
        success, status = self.detector.set_reference(frames)

        self.assertFalse(success)
        self.assertEqual(status, "localization_unstable")

    def test_validated_geometry_is_exported_for_reuse(self):
        # set_reference with cached corners revalidates the normalized grid
        # and only then publishes geometry for the next run.
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)

        self.assertIsNone(self.detector.export_geometry())

        success, status = self.detector.set_reference(
            [empty] * 5, corners=locate_info["inner_corners"]
        )
        self.assertTrue(success)
        self.assertEqual(status, "success")

        geometry = self.detector.export_geometry()
        self.assertEqual(geometry["version"], 1)
        self.assertEqual(geometry["frame_size"], [600, 600])
        self.assertEqual(len(geometry["inner_corners"]), 4)

        # Cached geometry that no longer matches the board is refused.
        rejected, reason = self.detector.set_reference(
            [empty] * 5, corners=[[0, 0], [10, 0], [10, 10], [0, 10]]
        )
        self.assertFalse(rejected)
        self.assertEqual(reason, "localization_unstable")

    def test_normalized_grid_validation_accepts_thirds_and_rejects_drift(self):
        empty = generate_localizable_board()
        _, locate_info = vision.locate_board(empty)
        warped = vision._warp_board_from_inner_corners(
            empty, np.asarray(locate_info["inner_corners"], dtype=np.float32)
        )

        valid, debug = vision.validate_normalized_grid(warped)
        self.assertTrue(valid)
        self.assertLessEqual(debug["max_grid_error"], 30.0)

        blank = np.ones((600, 600, 3), dtype=np.uint8) * 255
        invalid, reason = vision.validate_normalized_grid(blank)
        self.assertFalse(invalid)
        self.assertEqual(reason["reason"], "grid_lines_not_found")


class TestInvalidInputHandling(unittest.TestCase):
    def test_readers_reject_missing_frames_and_bad_geometry(self):
        corners = [[200.0, 200.0], [400.0, 200.0], [400.0, 400.0], [200.0, 400.0]]
        empty_engine = [["", "", ""], ["", "", ""], ["", "", ""]]
        frame = generate_localizable_board()

        self.assertEqual(vision.read_board_state([])[1], "invalid_input")
        self.assertEqual(vision.read_board_state([None])[1], "invalid_input")
        self.assertEqual(
            vision.read_board_state([frame], corners=[[0, 0], [1, 1]])[1],
            "invalid_geometry",
        )

        self.assertEqual(
            vision.read_new_human_move([], corners, empty_engine)[1], "invalid_input"
        )
        self.assertEqual(
            vision.read_new_human_move([frame], corners, [["", ""]])[1],
            "invalid_engine_board",
        )
        self.assertEqual(
            vision.read_new_human_move([frame], [[0, 0]], empty_engine)[1],
            "invalid_geometry",
        )

        self.assertEqual(vision.verify_robot_cell([], corners, (0, 0))[1], "invalid_input")
        self.assertEqual(
            vision.verify_robot_cell([frame], [[0, 0]], (0, 0))[1], "invalid_geometry"
        )
        self.assertEqual(
            vision.verify_robot_cell([frame], corners, (3, 0))[1],
            "invalid_expected_move",
        )

    def test_classify_normalized_board_rejects_empty_input(self):
        with self.assertRaises(ValueError):
            vision.classify_normalized_board(None)


class TestCameraSessionLifecycle(unittest.TestCase):
    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_camera_session_lifecycle_and_bounded_reads(self, mock_sleep, mock_video_capture):
        # 1. Setup mock VideoCapture
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_frame = np.ones((480, 640, 3), dtype=np.uint8) * 255
        mock_cap.read.return_value = (True, mock_frame)
        mock_video_capture.return_value = mock_cap

        # 2. Construct CameraSession once
        session = vision.CameraSession(camera_index=1)

        # Assert VideoCapture was constructed exactly once
        mock_video_capture.assert_called_once()
        # Check warmup called 10 times in construction (read() called 10 times)
        self.assertEqual(mock_cap.read.call_count, 10)
        mock_cap.read.reset_mock()

        # 3. Live frames are rotated before the exhibition search crop.
        prepared = session.read()
        rotated = cv2.rotate(mock_frame, cv2.ROTATE_180)
        expected = rotated[34:254, 179:448]
        np.testing.assert_array_equal(prepared, expected)
        self.assertEqual(prepared.shape, (220, 269, 3))
        self.assertEqual(mock_cap.read.call_count, 1)
        mock_cap.read.reset_mock()

        # 4. Close the session
        session.close()
        mock_cap.release.assert_called_once()

        # Also check bounded read failure
        mock_cap.read.return_value = (False, None)
        with self.assertRaises(RuntimeError):
            session.read(retries=3)

    @patch("cv2.VideoCapture")
    def test_camera_session_release_on_open_failure(self, mock_video_capture):
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = False
        mock_video_capture.return_value = mock_cap

        with self.assertRaises(RuntimeError):
            vision.CameraSession(camera_index=1)
        # Should have released
        mock_cap.release.assert_called()

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_camera_session_context_manager_release(self, mock_sleep, mock_video_capture):
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_cap.read.return_value = (True, "frame")
        mock_video_capture.return_value = mock_cap

        with self.assertRaises(ValueError):
            with vision.CameraSession(camera_index=1) as session:
                raise ValueError("some error")
        mock_cap.release.assert_called()

    @patch("cv2.VideoCapture")
    def test_camera_backend_fallback_order(self, mock_video_capture):
        # DirectShow is attempted first; when it cannot open the device the
        # session falls back to MediaFoundation and keeps that handle.
        failing = MagicMock()
        failing.isOpened.return_value = False
        working = MagicMock()
        working.isOpened.return_value = True
        working.read.return_value = (True, "frame")
        mock_video_capture.side_effect = [failing, working]

        with patch("time.sleep"):
            session = vision.CameraSession(camera_index=1)

        self.assertEqual(
            [call.args for call in mock_video_capture.call_args_list],
            [(1, cv2.CAP_DSHOW), (1, cv2.CAP_MSMF)],
        )
        failing.release.assert_called()
        self.assertIs(session.cap, working)

    @patch("cv2.VideoCapture")
    def test_all_backends_failing_reports_every_attempt(self, mock_video_capture):
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = False
        mock_video_capture.return_value = mock_cap

        with self.assertRaises(RuntimeError) as ctx:
            vision.CameraSession(camera_index=1)

        message = str(ctx.exception)
        self.assertIn("DirectShow", message)
        self.assertIn("MediaFoundation", message)
        self.assertIn("Any", message)
        self.assertEqual(mock_video_capture.call_count, 3)

    def test_capture_camera_frame_robustness(self):
        mock_cap = MagicMock()
        mock_cap.isOpened.return_value = True
        mock_frame = np.arange(480 * 640 * 3, dtype=np.uint8).reshape(480, 640, 3)
        mock_cap.read.return_value = (True, mock_frame)

        with patch("cv2.VideoCapture", return_value=mock_cap) as mock_video_capture:
            frame = vision.capture_camera_frame(1)
            np.testing.assert_array_equal(frame, vision.prepare_camera_frame(mock_frame))
            # Should have called VideoCapture with camera 1 and cv2.CAP_DSHOW first
            mock_video_capture.assert_any_call(1, cv2.CAP_DSHOW)
            mock_cap.release.assert_called()


def _probe_cap():
    """
    Builds a mock cv2.VideoCapture matching the real DirectShow probe used to
    validate camera control locking: auto-WB honors being turned off,
    auto-exposure stays opaque at -1 regardless of request, and autofocus
    readback drifts to 2 instead of the requested 0.
    """
    state = {
        cv2.CAP_PROP_AUTO_EXPOSURE: -1.0,
        cv2.CAP_PROP_EXPOSURE: -6.0,
        cv2.CAP_PROP_AUTO_WB: 1.0,
        cv2.CAP_PROP_WB_TEMPERATURE: 417.0,
        cv2.CAP_PROP_AUTOFOCUS: 1.0,
        cv2.CAP_PROP_FOCUS: 500.0,
    }

    def get(prop_id):
        return state.get(prop_id)

    def set_(prop_id, value):
        if prop_id == cv2.CAP_PROP_AUTO_WB:
            state[prop_id] = 0.0  # backend honors the request
        elif prop_id == cv2.CAP_PROP_AUTO_EXPOSURE:
            pass  # backend ignores the request; stays opaque at -1
        elif prop_id == cv2.CAP_PROP_AUTOFOCUS:
            state[prop_id] = 2.0  # backend drifts instead of honoring 0
        else:
            state[prop_id] = value
        return True

    cap = MagicMock()
    cap.isOpened.return_value = True
    cap.read.return_value = (True, "frame")
    cap.get.side_effect = get
    cap.set.side_effect = set_
    return cap, state


class TestCameraControlLocking(unittest.TestCase):
    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_supported_white_balance_locking_verified(self, mock_sleep, mock_video_capture):
        cap, _ = _probe_cap()
        mock_video_capture.return_value = cap

        session = vision.CameraSession(camera_index=1)

        self.assertTrue(session.camera_settings["verified"]["white_balance"])
        self.assertEqual(session.camera_settings["readback"]["auto_wb"], 0.0)
        self.assertEqual(session.camera_settings["settled"]["wb_temperature"], 417.0)
        self.assertEqual(session.camera_settings["readback"]["wb_temperature"], 417.0)

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_opaque_exposure_readback_unverified(self, mock_sleep, mock_video_capture):
        cap, _ = _probe_cap()
        mock_video_capture.return_value = cap

        session = vision.CameraSession(camera_index=1)

        # Exposure value itself round-trips, but auto_exposure stays -1
        # (opaque) so the lock must not be claimed as verified.
        self.assertEqual(session.camera_settings["settled"]["exposure"], -6.0)
        self.assertEqual(session.camera_settings["readback"]["exposure"], -6.0)
        self.assertEqual(session.camera_settings["readback"]["auto_exposure"], -1.0)
        self.assertFalse(session.camera_settings["verified"]["exposure"])

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_inconsistent_autofocus_readback_unverified(self, mock_sleep, mock_video_capture):
        cap, _ = _probe_cap()
        mock_video_capture.return_value = cap

        session = vision.CameraSession(camera_index=1)

        self.assertEqual(session.camera_settings["readback"]["autofocus"], 2.0)
        self.assertFalse(session.camera_settings["verified"]["autofocus"])

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_unsupported_property_locking_does_not_crash(self, mock_sleep, mock_video_capture):
        control_props = {
            cv2.CAP_PROP_AUTO_WB, cv2.CAP_PROP_WB_TEMPERATURE,
            cv2.CAP_PROP_AUTO_EXPOSURE, cv2.CAP_PROP_EXPOSURE,
            cv2.CAP_PROP_AUTOFOCUS, cv2.CAP_PROP_FOCUS,
        }

        def set_(prop_id, value):
            if prop_id in control_props:
                raise Exception("property not supported")
            return True  # e.g. FRAME_WIDTH/FRAME_HEIGHT, unrelated to locking

        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.read.return_value = (True, "frame")
        cap.get.side_effect = Exception("property not supported")
        cap.set.side_effect = set_
        mock_video_capture.return_value = cap

        session = vision.CameraSession(camera_index=1)  # must not raise

        settled = session.camera_settings["settled"]
        self.assertIsNone(settled["exposure"])
        self.assertIsNone(settled["wb_temperature"])
        self.assertIsNone(settled["focus"])
        for verified in session.camera_settings["verified"].values():
            self.assertFalse(verified)

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_settled_values_preserved_in_restore_calls(self, mock_sleep, mock_video_capture):
        cap, _ = _probe_cap()
        mock_video_capture.return_value = cap

        vision.CameraSession(camera_index=1)

        restore_calls = {call.args[0]: call.args[1] for call in cap.set.call_args_list}
        self.assertEqual(restore_calls[cv2.CAP_PROP_WB_TEMPERATURE], 417.0)
        self.assertEqual(restore_calls[cv2.CAP_PROP_EXPOSURE], -6.0)
        self.assertEqual(restore_calls[cv2.CAP_PROP_FOCUS], 500.0)

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_camera_session_opens_only_once_with_locking(self, mock_sleep, mock_video_capture):
        cap, _ = _probe_cap()
        mock_video_capture.return_value = cap

        vision.CameraSession(camera_index=1)

        mock_video_capture.assert_called_once()
        # Locking uses get()/set(), not extra read() calls beyond warm-up.
        self.assertEqual(cap.read.call_count, 10)

    @patch("cv2.VideoCapture")
    @patch("time.sleep")
    def test_close_idempotent(self, mock_sleep, mock_video_capture):
        cap, _ = _probe_cap()
        mock_video_capture.return_value = cap

        session = vision.CameraSession(camera_index=1)
        session.close()
        session.close()  # must not raise or double-release incorrectly

        cap.release.assert_called_once()
        self.assertIsNone(session.cap)


if __name__ == "__main__":
    unittest.main()

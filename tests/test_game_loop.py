"""Production full-loop tests transported from the physical application source.

Legacy image-classifier tests are intentionally excluded because app.vision is the published thinned camera-only slice.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import unittest
from unittest.mock import patch, MagicMock
from engine import new_board, apply_ai_turn, apply_turn
from game import HUMAN, AI

class TestGameLoop(unittest.TestCase):
    @patch("main.run_game")
    def test_entry_point_builds_camera_runtime(self, mock_run_game):
        import main

        main.main([
            "--send-to-plotter",
            "--plotter-url", "http://plotter",
            "--cv-camera", "2",
        ])

        args = mock_run_game.call_args.args[0]
        client = mock_run_game.call_args.args[2]
        self.assertEqual(args.cv_camera, 2)
        self.assertEqual(client.base_url, "http://plotter")

    def test_short_launcher_builds_fresh_and_existing_commands(self):
        import play

        fresh = play.build_game_command("http://plotter", 1, existing=False)
        existing = play.build_game_command("http://plotter", 1, existing=True)

        self.assertEqual(fresh[0], sys.executable)
        self.assertNotIn("--human-input", fresh)
        self.assertIn("--resume-at-park", fresh)
        self.assertEqual(fresh[fresh.index("--pen-angle") + 1], "50")
        self.assertEqual(fresh[fresh.index("--board-y") + 1], "100")
        self.assertNotIn("--skip-initial-board", fresh)
        self.assertIn("--skip-initial-board", existing)

    def test_ready_launcher_never_sends_a_positioning_test_path(self):
        import play

        client = MagicMock()
        client.get_state.return_value = {
            "phase": "BeginDrawing",
            "readyForUpload": True,
        }

        with patch("play.MuralClient", return_value=client):
            self.assertFalse(play.prepare_park("http://plotter"))
            self.assertTrue(
                play.prepare_park(
                    "http://plotter",
                    assume_parked_after_reset=True,
                )
            )

        client.draw_batch.assert_not_called()

    def test_apply_turn_ai_move(self):
        board = new_board()
        # Initial empty board, human plays at (1, 1)
        turn = apply_turn(board, 1, 1)
        
        # Human should be recorded on the board
        self.assertEqual(board[1][1], HUMAN)
        
        # AI should have made a move
        self.assertIsNotNone(turn["ai_move"])
        ai_row, ai_col = turn["ai_move"]
        self.assertEqual(board[ai_row][ai_col], AI)
        
        # Commands should not contain 'generate_x_commands' but should contain 'generate_o_commands'
        # Since we modified the command output to only contain AI moves, let's check that
        # there are commands in the list.
        self.assertTrue(len(turn["commands"]) > 0)

        # Let's inspect the commands. AI O commands start with circle points.
        # X commands are not present. Let's make sure the distance header reflects only O drawing.
        # Let's verify X is NOT drawn. We can check by running an empty board, and ensuring
        # only O's path exists in the commands.
        cmd_str = "".join(turn["commands"])
        # In commands.py, x_path and generate_x_commands are not called.
        # Let's make sure the command batch contains the header and commands for O, not X.

    def test_apply_turn_no_ai_move_on_game_over(self):
        # Setup a board where human wins next turn
        board = new_board()
        board[0][0] = HUMAN
        board[0][1] = HUMAN
        
        turn = apply_turn(board, 0, 2)
        # Game should be won by human, so AI shouldn't make a move
        self.assertIsNone(turn["ai_move"])
        self.assertEqual(turn["result"], HUMAN)
        
        # Plotter command batch should be empty
        self.assertEqual(turn["commands"], [])

    def test_apply_ai_turn_continues_recovered_human_move(self):
        board = [
            [HUMAN, HUMAN, ""],
            ["", AI, ""],
            ["", "", ""],
        ]

        turn = apply_ai_turn(board)

        self.assertEqual(turn["ai_move"], (0, 2))
        self.assertEqual(board[0][2], AI)
        self.assertTrue(turn["commands"])

    def test_ai_win_has_separate_strike_and_i_won_batch(self):
        board = [
            [AI, AI, ""],
            [HUMAN, HUMAN, ""],
            [HUMAN, "", ""],
        ]

        turn = apply_ai_turn(board)

        self.assertEqual(turn["ai_move"], (0, 2))
        self.assertEqual(turn["result"], AI)
        self.assertTrue(turn["commands"])
        self.assertTrue(turn["celebration_commands"])

    def test_forced_draw_is_announced_before_last_human_cell(self):
        board = [
            [HUMAN, AI, HUMAN],
            [HUMAN, AI, ""],
            [AI, HUMAN, ""],
        ]

        turn = apply_ai_turn(board)

        self.assertEqual(turn["result"], "draw")
        self.assertEqual(sum(cell == "" for row in board for cell in row), 1)
        self.assertTrue(turn["celebration_commands"])

    def test_end_message_stays_below_grid_and_returns_to_park(self):
        import commands
        from engine import setup_board_size

        setup_board_size(300.0, board_x=240.0, board_y=0.0, park_x=390.0, park_y=530.0)
        commands.COMMAND_HEIGHT = 550.0
        message = commands.generate_text_commands("DRAW!")
        points = [commands.parse_point(value) for value in message[2:] if " " in value]

        self.assertTrue(all(335.0 <= y <= 395.0 for _, y in points[:-1]))
        self.assertEqual(points[-1], (390.0, 530.0))

    def test_geometry_and_headers(self):
        from engine import setup_board_size
        import commands
        import patterns
        
        # Configure custom dimensions and park points
        setup_board_size(150.0, board_x=10.0, board_y=20.0, park_x=100.0, park_y=200.0)
        commands.COMMAND_HEIGHT = 999.0
        
        self.assertEqual(patterns.BOARD_X, 10.0)
        self.assertEqual(patterns.BOARD_Y, 20.0)
        self.assertEqual(patterns.CELL_SIZE, 50.0)
        self.assertEqual(commands.PARK_X, 100.0)
        self.assertEqual(commands.PARK_Y, 200.0)
        
        # Generate an O command and verify that custom heights and positions are reflected
        # For row 0, col 0, center should be:
        # x = BOARD_X + 0 * 50 + 25 = 35.0
        # y = BOARD_Y + 0 * 50 + 25 = 45.0
        cmds = commands.generate_o_commands(0, 0)
        self.assertEqual(cmds[1], "h999.0")
        
        # Park command at the end of the batch should be PARK_X PARK_Y
        # The second to last command is the park point (before the last command which is p0, but actually the order is:
        # add_park(commands) adds:
        # commands.append("p0")
        # commands.append(point_to_command((PARK_X, PARK_Y)))
        # Then generate_o_commands adds:
        # commands.append("p0")
        # add_park(commands)
        # So we have: ..., "p0", "p0", "PARK_X PARK_Y"
        self.assertEqual(cmds[-1], "100.0 200.0")

    def test_client_setup_and_resume(self):
        from mural_client import MuralClient
        client = MuralClient()
        self.assertEqual(client.base_url, "http://mural.local")
        self.assertEqual(client.request_timeout, 10)

    def test_load_resumed_board_valid(self):
        import json
        import os
        import tempfile
        from tracker_state import load_resumed_board

        state_data = {"board": ["OX.", " . ", "X.O"]}
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as temp_file:
            json.dump(state_data, temp_file)
            temp_path = temp_file.name
        try:
            self.assertEqual(load_resumed_board(temp_path), [
                ["O", "X", ""],
                ["", "", ""],
                ["X", "", "O"],
            ])
        finally:
            os.remove(temp_path)

    def test_load_resumed_board_invalid_key(self):
        import json
        import os
        import tempfile
        from tracker_state import load_resumed_board

        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as temp_file:
            json.dump({"not_board": ["OX.", "...", "..."]}, temp_file)
            temp_path = temp_file.name
        try:
            with self.assertRaisesRegex(ValueError, "does not contain a 'board' key"):
                load_resumed_board(temp_path)
        finally:
            os.remove(temp_path)

    def test_load_resumed_board_invalid_shape(self):
        import json
        import os
        import tempfile
        from tracker_state import load_resumed_board

        cases = [
            {"board": ["OX.", "..."]},
            {"board": ["OX.", "...", "...."]},
            {"board": "OX......"},
            {"board": [123, "...", "..."]},
        ]
        for state_data in cases:
            with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as temp_file:
                json.dump(state_data, temp_file)
                temp_path = temp_file.name
            try:
                with self.assertRaises(ValueError):
                    load_resumed_board(temp_path)
            finally:
                os.remove(temp_path)

    def test_load_resumed_board_invalid_content(self):
        import json
        import os
        import tempfile
        from tracker_state import load_resumed_board

        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8") as temp_file:
            json.dump({"board": ["OX.", "YZ.", "..."]}, temp_file)
            temp_path = temp_file.name
        try:
            with self.assertRaisesRegex(ValueError, "Invalid character 'Y'"):
                load_resumed_board(temp_path)
        finally:
            os.remove(temp_path)


class TestCameraRuntimeRetries(unittest.TestCase):
    @patch("builtins.input")
    @patch("vision.capture_camera_frame")
    def test_establish_reference_retries(self, mock_capture, mock_input):
        from cv_runtime import establish_reference

        detector = MagicMock()
        detector.set_reference.side_effect = [
            (False, "localization_failed"),
            (True, "success"),
        ]
        mock_capture.return_value = "fake_img"

        success, image = establish_reference(
            detector,
            camera_index=1,
            auto_capture=True,
            retry_limit=5,
            retry_interval=0.001,
        )
        self.assertTrue(success)
        self.assertEqual(image, "fake_img")
        self.assertEqual(detector.set_reference.call_count, 2)

    @patch("vision.save_move_diagnostic", return_value=None)
    @patch("vision.read_new_human_move")
    @patch("vision.capture_camera_frame")
    def test_absolute_scan_retries_then_accepts(self, mock_capture, mock_read_move, mock_save):
        from cv_runtime import wait_for_human_move_camera

        detector = MagicMock()
        detector.ref_corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        mock_read_move.side_effect = [
            (None, "no_change", {}),
            ((1, 1), "accepted", {"candidate": (1, 1)}),
        ]
        mock_capture.return_value = "fake_img"
        board = [["", "", ""], ["", "", ""], ["", "", ""]]

        move = wait_for_human_move_camera(
            detector,
            camera_index=1,
            board=board,
            auto_capture=True,
            retry_limit=5,
            retry_interval=0.001,
        )
        self.assertEqual(move, (1, 1))
        self.assertEqual(mock_read_move.call_count, 2)
        self.assertEqual(mock_capture.call_count, 10)

    @patch("vision.save_move_diagnostic", return_value=None)
    @patch("vision.read_new_human_move")
    @patch("vision.capture_camera_frame")
    def test_ambiguous_never_advances(self, mock_capture, mock_read_move, mock_save):
        from cv_runtime import wait_for_human_move_camera

        detector = MagicMock()
        detector.ref_corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        mock_read_move.return_value = (
            None,
            "ambiguous_multiple",
            {"moves": [(0, 0), (2, 2)]},
        )
        mock_capture.side_effect = ["fake_img"] * 5 + [RuntimeError("camera disconnected")]
        board = [["", "", ""], ["", "", ""], ["", "", ""]]

        move = wait_for_human_move_camera(
            detector,
            camera_index=1,
            board=board,
            auto_capture=True,
            retry_limit=1,
            retry_interval=0.001,
        )
        self.assertIsNone(move)
        self.assertEqual(mock_read_move.call_count, 1)

    @patch("vision.capture_camera_frame")
    def test_camera_failure_bounded(self, mock_capture):
        from cv_runtime import wait_for_human_move_camera

        detector = MagicMock()
        mock_capture.side_effect = RuntimeError("Camera locked")
        board = [["", "", ""], ["", "", ""], ["", "", ""]]

        move = wait_for_human_move_camera(
            detector,
            camera_index=1,
            board=board,
            auto_capture=True,
            retry_limit=3,
            retry_interval=0.001,
        )
        self.assertIsNone(move)
        self.assertEqual(mock_capture.call_count, 3)

class TestReferenceFrameSpacing(unittest.TestCase):
    @patch("cv_runtime._read_frame")
    @patch("time.sleep")
    def test_reference_frames_spaced_over_time(self, mock_sleep, mock_read_frame):
        import numpy as np
        from cv_runtime import establish_reference, REFERENCE_FRAME_SPACING_SECONDS

        mock_read_frame.return_value = np.ones((480, 640, 3), dtype=np.uint8) * 255
        detector = MagicMock()
        detector.set_reference.return_value = (True, "success")

        success, _ = establish_reference(
            detector, camera_index=1, auto_capture=True, retry_limit=5, retry_interval=0.001
        )

        self.assertTrue(success)
        self.assertGreaterEqual(REFERENCE_FRAME_SPACING_SECONDS, 0.2)
        spacing_calls = [c for c in mock_sleep.call_args_list if c.args[0] == REFERENCE_FRAME_SPACING_SECONDS]
        self.assertEqual(len(spacing_calls), 5)


class TestReliablePlotterContract(unittest.TestCase):
    def _state(self, **overrides):
        state = {
            "phase": "BeginDrawing",
            "runnerStopped": True,
            "apiVersion": 1,
            "runStatus": "completed",
            "runId": 1,
            "readyForUpload": True,
            "progress": 100,
            "bootId": 10,
            "uptimeMs": 100,
            "resetReason": "power_on",
        }
        state.update(overrides)
        return state

    @patch("mural_client._probe_plotter_url")
    def test_discovery_scans_when_mdns_is_stale(self, mock_probe):
        from mural_client import discover_plotter_url

        mock_probe.side_effect = lambda url, timeout: url == "http://192.168.137.77"

        discovered = discover_plotter_url(
            scan_hosts=["http://192.168.137.44", "http://192.168.137.77"]
        )

        self.assertEqual(discovered, "http://192.168.137.77")

    @patch("mural_client._probe_plotter_url", return_value=False)
    def test_discovery_fails_closed_when_no_plotter_is_found(self, mock_probe):
        from mural_client import discover_plotter_url

        self.assertIsNone(discover_plotter_url(scan_hosts=[]))

    def test_explicit_bare_ip_gets_http_scheme(self):
        from mural_client import discover_plotter_url

        self.assertEqual(
            discover_plotter_url("192.168.137.77"),
            "http://192.168.137.77",
        )

    @patch("mural_client.requests.post")
    def test_run_rejects_stale_completed_status(self, mock_post):
        from mural_client import MuralClient

        mock_post.return_value.raise_for_status.return_value = None
        client = MuralClient()
        client.get_state = MagicMock(return_value=self._state(runId=4))

        self.assertFalse(client.run_batch(expected_boot_id=10, previous_run_id=4))
        self.assertEqual(client._active_run_id, 5)

    def test_wait_until_done_rejects_reboot(self):
        from mural_client import MuralClient

        client = MuralClient()
        client._active_boot_id = 10
        client._active_run_id = 2
        client._known_parked = False
        client.get_state = MagicMock(return_value=self._state(bootId=11, runId=0, runStatus="idle"))

        self.assertFalse(client.wait_until_done(poll_interval=0, timeout=1))
        self.assertFalse(client._known_parked)

    def test_between_batch_recovery_resumes_from_configured_park(self):
        from mural_client import MuralClient

        client = MuralClient(park_position=(390, 530))
        client._known_parked = True
        client._known_position = (390.0, 530.0)
        client._recovery_distance = 1300
        client._recovery_pen_angle = 50
        client._post_resume = MagicMock(return_value=True)
        client.get_state = MagicMock(
            return_value=self._state(bootId=11, runId=0, runStatus="idle")
        )

        recovered = client._recover_between_batches(
            self._state(
                phase="SetTopDistance",
                bootId=11,
                runId=0,
                runStatus="idle",
                readyForUpload=False,
                progress=0,
            )
        )

        self.assertIsNotNone(recovered)
        client._post_resume.assert_called_once_with(
            1300,
            50,
            current_position=(390, 530),
        )

    def test_initial_resume_at_home_is_not_mistaken_for_lower_park(self):
        from mural_client import MuralClient

        client = MuralClient(park_position=(390, 530))
        ready_state = self._state(**{
            "homeX": 390,
            "homeY": 460,
            "parkX": 390,
            "parkY": 530,
        })
        client.get_state = MagicMock(return_value=ready_state)

        self.assertTrue(client.resume_calibration(1300, 50))
        self.assertFalse(client._known_parked)
        self.assertEqual(client._known_position, (390.0, 460.0))

    def test_explicit_initial_resume_at_park_restores_park_coordinate(self):
        from mural_client import MuralClient

        client = MuralClient(park_position=(390, 530))
        initial_state = self._state(
            phase="SetTopDistance",
            readyForUpload=False,
        )
        ready_state = self._state(**{
            "homeX": 390,
            "homeY": 460,
            "parkX": 390,
            "parkY": 530,
        })
        client.get_state = MagicMock(side_effect=[initial_state, ready_state])
        client._post_resume = MagicMock(return_value=True)

        self.assertTrue(
            client.resume_calibration(1300, 50, current_position=(390, 530))
        )
        self.assertTrue(client._known_parked)
        self.assertEqual(client._known_position, (390.0, 530.0))

    def test_recovery_without_configured_park_fails_closed(self):
        from mural_client import MuralClient

        client = MuralClient()
        client._known_parked = True
        client._recovery_distance = 1300
        client._recovery_pen_angle = 50
        client._post_resume = MagicMock(return_value=True)

        recovered = client._recover_between_batches(
            self._state(
                phase="SetTopDistance",
                bootId=11,
                runId=0,
                runStatus="idle",
                readyForUpload=False,
                progress=0,
            )
        )

        self.assertIsNone(recovered)
        client._post_resume.assert_not_called()

    @patch("mural_client.time.monotonic", side_effect=[0.0, 1.0])
    def test_timeout_requests_soft_stop(self, mock_monotonic):
        from mural_client import MuralClient

        client = MuralClient()
        client._active_boot_id = 10
        client._active_run_id = 2
        client.get_state = MagicMock(
            return_value=self._state(runId=2, runStatus="running", progress=50, readyForUpload=False)
        )
        client.stop_batch = MagicMock(return_value=True)

        self.assertFalse(client.wait_until_done(poll_interval=0, timeout=0))
        client.stop_batch.assert_called_once_with()


class TestRobotMoveVerification(unittest.TestCase):
    @patch("vision.save_move_diagnostic", return_value=None)
    @patch("vision.verify_robot_cell")
    @patch("time.sleep")
    def test_accepts_only_commanded_robot_cell(self, mock_sleep, mock_verify, mock_save):
        from cv_runtime import verify_robot_move_camera

        detector = MagicMock()
        detector.ref_corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        mock_verify.return_value = (True, "verified", {"expected_move": (0, 2)})
        camera = MagicMock()
        camera.read.side_effect = ["frame1", "frame2", "frame3", "frame4", "frame5"]
        board_before_robot = [["", "", ""], ["", "X", ""], ["", "", ""]]

        success, image = verify_robot_move_camera(
            detector,
            camera,
            board_before_robot,
            expected_move=(0, 2),
            retry_limit=5,
            retry_interval=0,
        )

        self.assertTrue(success)
        self.assertEqual(image, "frame5")
        mock_verify.assert_called_once()
        self.assertEqual(mock_verify.call_args.args[2], (0, 2))

    @patch("vision.save_move_diagnostic", return_value=None)
    @patch("vision.verify_robot_cell")
    @patch("time.sleep")
    def test_rejects_ink_in_wrong_robot_cell(self, mock_sleep, mock_verify, mock_save):
        from cv_runtime import verify_robot_move_camera

        detector = MagicMock()
        detector.ref_corners = [[0, 0], [1, 0], [1, 1], [0, 1]]
        mock_verify.return_value = (
            False,
            "wrong_mark",
            {"expected_move": (0, 2), "counts": {"X": 5, "O": 0}},
        )
        camera = MagicMock()
        camera.read.return_value = "frame"

        success, _ = verify_robot_move_camera(
            detector,
            camera,
            [["", "", ""], ["", "X", ""], ["", "", ""]],
            expected_move=(0, 2),
            retry_limit=1,
            retry_interval=0,
        )

        self.assertFalse(success)


if __name__ == "__main__":
    unittest.main()

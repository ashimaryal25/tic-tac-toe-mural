"""Application orchestration for the camera-guided physical game."""

import vision

from cv_runtime import (
    establish_reference,
    read_stable_bootstrap_board,
    verify_robot_move_camera,
    wait_for_human_move_camera,
)
from engine import (
    apply_ai_turn,
    apply_turn,
    board_to_rows,
    initial_commands,
    new_board,
)
from game import AI, HUMAN, get_winner, is_valid_move, print_board
from tracker_state import (
    attach_cv_geometry,
    load_resumed_board,
    load_saved_cv_corners,
    load_tracker_state,
    write_tracker_state,
)


class GameRunner:
    def __init__(self, args, parser, client):
        self.args = args
        self.parser = parser
        self.client = client
        self.board = new_board()
        self.result = None
        self.detector = None
        self.camera = None
        self.saved_cv_corners = None
        self.stopped_early = False

    def run(self):
        if not self._prepare_plotter() or not self._load_state() or not self._prepare_board():
            return
        try:
            if not self._bootstrap_camera():
                return
            if not self._play_turns():
                return
            self._print_outcome()
        finally:
            if self.camera is not None:
                self.camera.close()

    def _prepare_plotter(self):
        if not self.args.resume_plotter:
            return True
        position = self.client.park_position if self.args.resume_at_park else None
        if self.client.resume_calibration(
            self.args.plotter_distance,
            self.args.pen_angle,
            current_position=position,
        ):
            return True
        print("Plotter resume/preflight failed. Stopping.")
        return False

    def _load_state(self):
        if not self.args.resume_game_state:
            return True
        try:
            state = load_tracker_state(self.args.state_file)
            self.board = load_resumed_board(self.args.state_file)
            self.saved_cv_corners = load_saved_cv_corners(state)
            self.result = get_winner(self.board)
            return True
        except Exception as error:
            self.parser.error(f"Failed to resume game state: {error}")
            return False

    def _prepare_board(self):
        if self.args.skip_initial_board:
            print("Skipping initial board drawing as requested.")
            return True
        if input("Type start to draw the board: ").strip().lower() != "start":
            print("Stopped.")
            return False

        commands = initial_commands()
        self._write_state("Initial board")
        if not self.client.draw_batch(commands):
            print("Plotter failed to draw the initial board. Stopping.")
            return False
        return True

    def _bootstrap_camera(self):
        self.detector = vision.BoardReference()
        print("Establishing initial board reference...")
        try:
            self.camera = vision.CameraSession(self.args.cv_camera)
        except Exception as error:
            print(f"Failed to start camera session: {error}")
            return False

        success, _ = establish_reference(
            self.detector,
            self.camera,
            self.args.cv_auto_capture,
            retry_limit=self.args.cv_retry_limit,
            retry_interval=self.args.cv_retry_interval,
            cached_corners=self.saved_cv_corners,
        )
        if not success:
            print("Failed to establish initial reference. Stopping.")
            return False

        scanned_board, status, _ = read_stable_bootstrap_board(
            self.detector,
            self.camera,
            retry_limit=self.args.cv_retry_limit,
            retry_interval=self.args.cv_retry_interval,
        )
        if status != "success":
            print(f"Could not read a complete stable board state: {status}. Stopping.")
            return False

        if scanned_board != self.board:
            print(f"Stored board {self._rows(self.board)} differs from camera board {self._rows(scanned_board)}.")
            print("Using the five-frame camera consensus and storing it immediately.")
        self.board = scanned_board
        self.result = get_winner(self.board)
        self._write_state("CV full-board bootstrap")
        print("CV board state stored; continuous detection will inspect only empty cells.")
        return self._recover_pending_ai_if_needed()

    @staticmethod
    def _rows(board):
        return ["".join(cell or "." for cell in row) for row in board]

    def _recover_pending_ai_if_needed(self):
        x_count = sum(cell == HUMAN for row in self.board for cell in row)
        o_count = sum(cell == AI for row in self.board for cell in row)
        if self.result is not None or x_count != o_count + 1:
            return True

        print("Recovered a board after the human move; drawing the pending AI response now.")
        before_robot = [row.copy() for row in self.board]
        turn = apply_ai_turn(self.board)
        if not self._send_and_verify(turn, before_robot, recovered=True):
            return False
        self.result = turn["result"]
        ai_move = turn["ai_move"]
        self._write_state(f"Recovered AI {ai_move[0]},{ai_move[1]}")
        return True

    def _play_turns(self):
        while self.result is None:
            print_board(self.board)
            move = self._read_human_move()
            if move is None:
                self.stopped_early = True
                break
            row, col = move
            if not is_valid_move(self.board, row, col):
                print("Invalid move. Choose an empty cell with row and col from 0 to 2.")
                continue
            if not self._play_turn(row, col):
                return False
        return True

    def _read_human_move(self):
        move = wait_for_human_move_camera(
            self.detector,
            self.camera,
            self.board,
            self.args.cv_auto_capture,
            retry_limit=self.args.cv_retry_limit,
            retry_interval=self.args.cv_retry_interval,
        )
        if move is not None:
            print(f"Inferred Human move from CV: row {move[0]}, col {move[1]}")
        return move

    def _play_turn(self, row, col):
        before_robot = [board_row.copy() for board_row in self.board]
        board_after_human = [board_row.copy() for board_row in self.board]
        board_after_human[row][col] = HUMAN

        self._write_state(
            f"Human {row},{col} accepted / AI pending",
            board=board_after_human,
        )

        turn = apply_turn(self.board, row, col)
        if turn["ai_move"] is not None:
            print(f"AI played at row {turn['ai_move'][0]}, col {turn['ai_move'][1]}")
        if not self._send_and_verify(turn, before_robot):
            return False

        self.result = turn["result"]
        ai_suffix = f" / AI {turn['ai_move'][0]},{turn['ai_move'][1]}" if turn["ai_move"] else ""
        self._write_state(f"Human {row},{col}{ai_suffix}")
        return True

    def _send_and_verify(self, turn, before_robot, recovered=False):
        if not self.client.draw_batch(turn["commands"]):
            prefix = "recovered AI move" if recovered else "latest batch"
            print(f"Plotter failed to draw the {prefix}. Stopping.")
            return False

        if turn["ai_move"] is not None:
            verified, _ = verify_robot_move_camera(
                self.detector,
                self.camera,
                before_robot,
                turn["ai_move"],
                retry_limit=self.args.cv_retry_limit,
                retry_interval=self.args.cv_retry_interval,
            )
            if not verified:
                prefix = "recovered AI" if recovered else "commanded AI"
                print(f"The {prefix} move was not visually verified. Stopping.")
                return False

        celebration = turn.get("celebration_commands", [])
        if celebration:
            print("Drawing the end-of-game result.")
            if not self.client.draw_batch(celebration):
                print("Plotter failed to draw the end-of-game result. Stopping.")
                return False
        return True

    def _write_state(
        self,
        label,
        *,
        board=None,
    ):
        active_board = self.board if board is None else board
        payload = {"label": label, "board": board_to_rows(active_board)}
        write_tracker_state(
            attach_cv_geometry(payload, self.detector),
            self.args.state_file,
        )

    def _print_outcome(self):
        print_board(self.board)
        if self.stopped_early and self.result is None:
            print("Stopped.")
        elif self.result == HUMAN:
            print("Human won.")
        elif self.result == AI:
            print("I WON!")
        else:
            print("DRAW!")


def run_game(args, parser, client):
    GameRunner(args, parser, client).run()

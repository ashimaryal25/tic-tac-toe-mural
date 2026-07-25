import commands as cmd_module
from commands import (
    combine_command_files,
    generate_board_commands,
    generate_o_commands,
    generate_text_commands,
    generate_win_line_commands,
)
from game import AI, HUMAN, create_board, get_available_moves, get_winner, is_valid_move
from minmax import find_best_move


WINNING_PATHS = (
    ((0, 0), (0, 1), (0, 2)),
    ((1, 0), (1, 1), (1, 2)),
    ((2, 0), (2, 1), (2, 2)),
    ((0, 0), (1, 0), (2, 0)),
    ((0, 1), (1, 1), (2, 1)),
    ((0, 2), (1, 2), (2, 2)),
    ((0, 0), (1, 1), (2, 2)),
    ((0, 2), (1, 1), (2, 0)),
)


def _winning_path(board, mark):
    for path in WINNING_PATHS:
        if all(board[row][col] == mark for row, col in path):
            return path
    return None


def _forced_draw_after_ai(board, result):
    if result is not None:
        return result
    remaining = get_available_moves(board)
    if len(remaining) != 1:
        return None
    row, col = remaining[0]
    projected = [board_row.copy() for board_row in board]
    projected[row][col] = HUMAN
    return "draw" if get_winner(projected) == "draw" else None


def _celebration_commands(board, result):
    if result == AI:
        return combine_command_files(
            generate_win_line_commands(_winning_path(board, AI), park_after=False),
            generate_text_commands("I WON!", glyph_height=70.0),
        )
    if result == "draw":
        return generate_text_commands("DRAW!", glyph_height=70.0)
    return []


def apply_turn(board, row, col):
    if not is_valid_move(board, row, col):
        raise ValueError(f"Invalid move: row {row}, col {col}")

    board[row][col] = HUMAN

    result = get_winner(board)
    ai_move = None
    command_files = []
    if result is None:
        ai_move = find_best_move(board)
        if ai_move is not None:
            ai_row, ai_col = ai_move
            board[ai_row][ai_col] = AI
            command_files.append(generate_o_commands(ai_row, ai_col))
            result = get_winner(board)

            # If only one human cell remains and it cannot form an X win, the
            # outcome is already fixed; do not make a visitor add a pointless
            # final mark before announcing the draw.
            result = _forced_draw_after_ai(board, result)

    return {
        "ai_move": ai_move,
        "result": result,
        "commands": combine_command_files(*command_files) if command_files else [],
        "celebration_commands": _celebration_commands(board, result),
    }


def apply_ai_turn(board):
    """Continue a recovered position where the human X was already recorded."""
    result = get_winner(board)
    if result is not None:
        return {"ai_move": None, "result": result, "commands": []}

    ai_move = find_best_move(board)
    if ai_move is None:
        return {"ai_move": None, "result": get_winner(board), "commands": []}

    ai_row, ai_col = ai_move
    board[ai_row][ai_col] = AI
    result = _forced_draw_after_ai(board, get_winner(board))
    return {
        "ai_move": ai_move,
        "result": result,
        "commands": combine_command_files(generate_o_commands(ai_row, ai_col)),
        "celebration_commands": _celebration_commands(board, result),
    }


def setup_board_size(size, board_x=0.0, board_y=0.0, park_x=0.0, park_y=0.0):
    import patterns
    cmd_module.BOARD_WIDTH = size
    cmd_module.BOARD_HEIGHT = size
    cmd_module.PARK_X = park_x
    cmd_module.PARK_Y = park_y
    patterns.CELL_SIZE = size / 3.0
    patterns.BOARD_X = board_x
    patterns.BOARD_Y = board_y


def initial_commands():
    return generate_board_commands()


def new_board():
    return create_board()


def board_to_rows(board):
    return ["".join(cell if cell else "." for cell in row) for row in board]


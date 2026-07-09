import json
from pathlib import Path

from commands import (
    combine_command_files,
    generate_board_commands,
    generate_o_commands,
)
from game import AI, HUMAN, create_board, get_winner, is_valid_move, print_board
from minmax import find_best_move


STATE_FILE = Path(__file__).with_name("tracker_state.json")


def previous_robot_commands(board, latest_ai=None):
    command_files = [generate_board_commands()]
    for row in range(3):
        for col in range(3):
            if board[row][col] == AI and (row, col) != latest_ai:
                command_files.append(generate_o_commands(row, col))
    return combine_command_files(*command_files)


def write_state(
    board,
    label,
    result=None,
    ai_move=None,
    commands=None,
    background_commands=None,
):
    payload = {
        "label": label,
        "board": ["".join(cell or "." for cell in row) for row in board],
        "human_moves": [
            [row, col]
            for row in range(3)
            for col in range(3)
            if board[row][col] == HUMAN
        ],
        "result": result,
        "ai_move": ai_move,
        "commands": commands or [],
        "background_commands": background_commands or [],
    }
    STATE_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def read_move(board):
    try:
        row = int(input("Enter row 0-2: "))
        col = int(input("Enter col 0-2: "))
    except (EOFError, ValueError):
        print("Enter row and column as numbers from 0 to 2.")
        return None
    if not is_valid_move(board, row, col):
        print("Invalid move. Choose an empty cell from 0 to 2.")
        return None
    return row, col


def main():
    board = create_board()
    result = None
    write_state(board, "Drawing board", commands=generate_board_commands())

    while result is None:
        print_board(board)
        move = read_move(board)
        if move is None:
            continue

        row, col = move
        board[row][col] = HUMAN
        result = get_winner(board)
        if result is not None:
            write_state(
                board,
                f"Human played {row},{col}",
                result=result,
                background_commands=previous_robot_commands(board),
            )
            break

        ai_row, ai_col = find_best_move(board)
        board[ai_row][ai_col] = AI
        result = get_winner(board)
        write_state(
            board,
            f"Human {row},{col} / AI {ai_row},{ai_col}",
            result=result,
            ai_move=[ai_row, ai_col],
            commands=generate_o_commands(ai_row, ai_col),
            background_commands=previous_robot_commands(
                board,
                latest_ai=(ai_row, ai_col),
            ),
        )
        print(f"AI played at row {ai_row}, col {ai_col}")

    print_board(board)
    print("Human won." if result == HUMAN else "AI won." if result == AI else "Draw.")


if __name__ == "__main__":
    main()

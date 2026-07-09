"""Tic-Tac-Toe rules used by the browser simulator prototype."""

AI = "O"
HUMAN = "X"
EMPTY = ""


def create_board():
    return [
        [EMPTY, EMPTY, EMPTY],
        [EMPTY, EMPTY, EMPTY],
        [EMPTY, EMPTY, EMPTY],
    ]


def print_board(board):
    print()

    for row in range(3):
        row_display = []

        for col in range(3):
            if board[row][col] == EMPTY:
                row_display.append(f"{row},{col}")
            else:
                row_display.append(board[row][col])

        print(" | ".join(row_display))

        if row < 2:
            print("----+-----+----")

    print()


def get_available_moves(board):
    moves = []

    for row in range(3):
        for col in range(3):
            if board[row][col] == EMPTY:
                moves.append((row, col))

    return moves


def get_winner(board):
    for row in range(3):
        if board[row][0] != EMPTY and board[row][0] == board[row][1] == board[row][2]:
            return board[row][0]

    for col in range(3):
        if board[0][col] != EMPTY and board[0][col] == board[1][col] == board[2][col]:
            return board[0][col]

    if board[0][0] != EMPTY and board[0][0] == board[1][1] == board[2][2]:
        return board[0][0]

    if board[0][2] != EMPTY and board[0][2] == board[1][1] == board[2][0]:
        return board[0][2]

    if len(get_available_moves(board)) == 0:
        return "draw"

    return None


def is_valid_move(board, row, col):
    if row < 0 or row > 2:
        return False

    if col < 0 or col > 2:
        return False

    if board[row][col] != EMPTY:
        return False

    return True

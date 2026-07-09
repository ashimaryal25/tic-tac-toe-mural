"""Unbeatable move selection for the browser simulator prototype."""

from game import AI, HUMAN, EMPTY, get_winner, get_available_moves


def minimax(board, is_ai_turn):
    result = get_winner(board)

    if result == AI:
        return 1

    if result == HUMAN:
        return -1

    if result == "draw":
        return 0

    if is_ai_turn:
        best_score = -999

        for row, col in get_available_moves(board):
            board[row][col] = AI
            score = minimax(board, False)
            board[row][col] = EMPTY

            if score > best_score:
                best_score = score

        return best_score

    best_score = 999

    for row, col in get_available_moves(board):
        board[row][col] = HUMAN
        score = minimax(board, True)
        board[row][col] = EMPTY

        if score < best_score:
            best_score = score

    return best_score


def find_best_move(board):
    best_score = -999
    best_move = None

    for row, col in get_available_moves(board):
        board[row][col] = AI
        score = minimax(board, False)
        board[row][col] = EMPTY

        if score > best_score:
            best_score = score
            best_move = (row, col)

    return best_move

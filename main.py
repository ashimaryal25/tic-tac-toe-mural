from game import AI, HUMAN, create_board, print_board, get_winner, is_valid_move
from minmax import find_best_move
from plotter_mock import draw_board, draw_x, draw_o

def main():
    board = create_board()
    draw_board()
    result = None

    while result is None:
        print_board(board)

        row = int(input("Enter row 0-2: "))
        col = int(input("Enter col 0-2: "))

        if not is_valid_move(board, row, col):
            print("Invalid move. Try again.")
            continue

        board[row][col] = HUMAN
        draw_x(row, col)

        result = get_winner(board)
        if result is not None:
            break

        ai_move = find_best_move(board)

        if ai_move is not None:
            ai_row, ai_col = ai_move
            board[ai_row][ai_col] = AI
            draw_o(ai_row, ai_col)

            print(f"AI played at row {ai_row}, col {ai_col}")

        result = get_winner(board)

    print_board(board)

    if result == HUMAN:
        print("Human won.")
    elif result == AI:
        print("AI won.")
    else:
        print("Draw.")


if __name__ == "__main__":
    main()
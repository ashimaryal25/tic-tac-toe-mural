from commands import generate_board_commands, generate_o_commands
from patterns import x_path


def print_command_preview(commands):
    print(f"  generated {len(commands)} command lines")

    preview_count = min(8, len(commands))
    for command in commands[:preview_count]:
        print(f"  {command}")

    if len(commands) > preview_count:
        print("  ...")


def draw_board():
    print("PLOTTER: drawing tic-tac-toe board")
    print_command_preview(generate_board_commands())


def draw_x(row, col):
    print(f"HUMAN/CAMERA: X detected at row {row}, col {col}")
    for start, end in x_path(row, col):
        print(f"  X line from {start} to {end}")


def draw_o(row, col):
    print(f"PLOTTER: drawing O at row {row}, col {col}")
    print_command_preview(generate_o_commands(row, col))

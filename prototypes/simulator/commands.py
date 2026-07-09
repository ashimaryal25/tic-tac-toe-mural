import math
from patterns import board_lines, o_path

BOARD_HEIGHT = 300
CIRCLE_SEGMENTS = 36


def point_to_command(point):
    x, y = point
    return f"{round(x, 1)} {round(y, 1)}"


def distance_between(a, b):
    ax, ay = a
    bx, by = b
    return math.sqrt((bx - ax) ** 2 + (by - ay) ** 2)


def add_line(commands, start, end):
    commands.append("p0")
    commands.append(point_to_command(start))
    commands.append("p1")
    commands.append(point_to_command(end))


def add_home(commands):
    commands.extend(["p0", "0 0"])


def generate_board_commands():
    commands = []

    for start, end in board_lines():
        add_line(commands, start, end)

    add_home(commands)
    return add_headers(commands, BOARD_HEIGHT)


def circle_points(center, radius, segments=CIRCLE_SEGMENTS):
    cx, cy = center
    points = []

    for i in range(segments + 1):
        angle = 2 * math.pi * i / segments
        x = cx + radius * math.cos(angle)
        y = cy + radius * math.sin(angle)
        points.append((x, y))

    return points


def generate_o_commands(row, col):
    circle = o_path(row, col)
    points = circle_points(circle["center"], circle["radius"])

    commands = ["p0", point_to_command(points[0]), "p1"]

    for point in points[1:]:
        commands.append(point_to_command(point))

    add_home(commands)
    return add_headers(commands, BOARD_HEIGHT)


def combine_command_files(*command_files):
    commands = []

    for command_file in command_files:
        commands.extend(command_file[2:])

    return add_headers(commands, BOARD_HEIGHT)


def add_headers(commands, height):
    total_distance = estimate_distance(commands)
    return [f"d{round(total_distance, 1)}", f"h{height}"] + commands


def parse_point(command):
    x_str, y_str = command.split()
    return float(x_str), float(y_str)


def estimate_distance(commands):
    distance = 0
    last_point = (0, 0)

    for command in commands:
        if command in ("p0", "p1"):
            continue

        point = parse_point(command)

        distance += distance_between(last_point, point)
        last_point = point

    return distance

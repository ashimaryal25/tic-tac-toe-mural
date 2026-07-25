import math
import patterns
from patterns import board_lines, o_path, x_path

BOARD_HEIGHT = 300
BOARD_WIDTH = 300
CIRCLE_SEGMENTS = 36
PARK_X = 0
PARK_Y = 0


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


def add_park(commands):
    commands.append("p0")
    commands.append(point_to_command((PARK_X, PARK_Y)))


COMMAND_HEIGHT = None


# Compact single-line font used for end-of-game messages. Coordinates are
# normalized to one glyph box; each nested list is one pen-down stroke.
MESSAGE_GLYPHS = {
    "I": [[(0.5, 0.0), (0.5, 1.0)]],
    "W": [[(0.0, 0.0), (0.2, 1.0), (0.5, 0.55), (0.8, 1.0), (1.0, 0.0)]],
    "O": [[(0.15, 0.0), (0.85, 0.0), (1.0, 0.15), (1.0, 0.85),
           (0.85, 1.0), (0.15, 1.0), (0.0, 0.85), (0.0, 0.15), (0.15, 0.0)]],
    "N": [[(0.0, 1.0), (0.0, 0.0), (1.0, 1.0), (1.0, 0.0)]],
    "D": [[(0.0, 1.0), (0.0, 0.0), (0.7, 0.0), (1.0, 0.25),
           (1.0, 0.75), (0.7, 1.0), (0.0, 1.0)]],
    "R": [[(0.0, 1.0), (0.0, 0.0), (0.75, 0.0), (1.0, 0.2),
           (1.0, 0.45), (0.75, 0.55), (0.0, 0.55), (1.0, 1.0)]],
    "A": [[(0.0, 1.0), (0.5, 0.0), (1.0, 1.0)], [(0.2, 0.6), (0.8, 0.6)]],
    "!": [[(0.5, 0.0), (0.5, 0.72)], [(0.5, 0.92), (0.5, 1.0)]],
}


def generate_board_commands():
    commands = []

    for start, end in board_lines():
        add_line(commands, start, end)

    commands.append("p0")
    add_park(commands)
    height = COMMAND_HEIGHT if COMMAND_HEIGHT is not None else BOARD_HEIGHT
    return add_headers(commands, height)


def generate_x_commands(row, col):
    commands = []

    for start, end in x_path(row, col):
        add_line(commands, start, end)

    commands.append("p0")
    add_park(commands)
    height = COMMAND_HEIGHT if COMMAND_HEIGHT is not None else BOARD_HEIGHT
    return add_headers(commands, height)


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

    commands.append("p0")
    add_park(commands)
    height = COMMAND_HEIGHT if COMMAND_HEIGHT is not None else BOARD_HEIGHT
    return add_headers(commands, height)


def generate_text_commands(text, glyph_height=60.0):
    """Generate centered vector text in the clear area below the grid."""
    text = text.upper()
    glyph_width = glyph_height * 0.58
    spacing = glyph_height * 0.18
    space_width = glyph_height * 0.42
    advances = [space_width if char == " " else glyph_width for char in text]
    total_width = sum(advances) + spacing * max(0, len(text) - 1)
    origin_x = patterns.BOARD_X + (BOARD_WIDTH - total_width) / 2.0
    origin_y = patterns.BOARD_Y + BOARD_HEIGHT + 35.0

    commands = []
    cursor_x = origin_x
    for char, advance in zip(text, advances):
        if char != " ":
            if char not in MESSAGE_GLYPHS:
                raise ValueError(f"Unsupported plotter message character: {char}")
            for stroke in MESSAGE_GLYPHS[char]:
                points = [
                    (cursor_x + x * glyph_width, origin_y + y * glyph_height)
                    for x, y in stroke
                ]
                commands.append("p0")
                commands.append(point_to_command(points[0]))
                commands.append("p1")
                commands.extend(point_to_command(point) for point in points[1:])
        cursor_x += advance + spacing

    commands.append("p0")
    add_park(commands)
    height = COMMAND_HEIGHT if COMMAND_HEIGHT is not None else BOARD_HEIGHT
    return add_headers(commands, height)


def generate_win_line_commands(cells, park_after=True):
    """Draw a strike through the centers of a three-cell winning path."""
    if len(cells) != 3:
        raise ValueError("A winning path must contain exactly three cells")
    start = patterns.cell_center(*cells[0])
    end = patterns.cell_center(*cells[-1])
    commands = []
    add_line(commands, start, end)
    commands.append("p0")
    if park_after:
        add_park(commands)
    height = COMMAND_HEIGHT if COMMAND_HEIGHT is not None else BOARD_HEIGHT
    return add_headers(commands, height)


def strip_headers(commands):
    if len(commands) >= 2 and commands[0].startswith("d") and commands[1].startswith("h"):
        return commands[2:]

    return commands[:]


def combine_command_files(*command_files):
    combined = []

    for command_file in command_files:
        combined.extend(strip_headers(command_file))

    # Keeping park moves between shapes is intentional for physical recovery:
    # the pen returns to the observation point after each generated mark.
    height = COMMAND_HEIGHT if COMMAND_HEIGHT is not None else BOARD_HEIGHT
    return add_headers(combined, height)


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

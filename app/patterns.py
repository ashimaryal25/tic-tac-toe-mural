BOARD_X = 0
BOARD_Y = 0
CELL_SIZE = 100


def cell_center(row, col):
    x = BOARD_X + col * CELL_SIZE + CELL_SIZE / 2
    y = BOARD_Y + row * CELL_SIZE + CELL_SIZE / 2
    return x, y


def board_lines():
    x0 = BOARD_X
    y0 = BOARD_Y
    x1 = BOARD_X + CELL_SIZE * 3
    y1 = BOARD_Y + CELL_SIZE * 3

    return [
        ((x0 + CELL_SIZE, y0), (x0 + CELL_SIZE, y1)),
        ((x0 + CELL_SIZE * 2, y0), (x0 + CELL_SIZE * 2, y1)),
        ((x0, y0 + CELL_SIZE), (x1, y0 + CELL_SIZE)),
        ((x0, y0 + CELL_SIZE * 2), (x1, y0 + CELL_SIZE * 2)),
    ]


def o_path(row, col):
    center_x, center_y = cell_center(row, col)
    radius = CELL_SIZE * 0.3

    return {
        "type": "circle",
        "center": (center_x, center_y),
        "radius": radius,
    }


def x_path(row, col):
    x0 = BOARD_X + col * CELL_SIZE
    y0 = BOARD_Y + row * CELL_SIZE
    padding = CELL_SIZE * 0.25

    return [
        ((x0 + padding, y0 + padding), (x0 + CELL_SIZE - padding, y0 + CELL_SIZE - padding)),
        ((x0 + CELL_SIZE - padding, y0 + padding), (x0 + padding, y0 + CELL_SIZE - padding)),
    ]


"""Short, safe launcher for the physical wall-plotter game."""

import argparse
from pathlib import Path
import subprocess
import sys

from mural_client import MuralClient, discover_plotter_url


DEFAULT_PLOTTER_URL = "auto"
PARK_POSITION = (390, 530)
TOP_DISTANCE = 1300
PEN_ANGLE = 50


def build_game_command(plotter_url, camera, existing):
    command = [
        sys.executable,
        "-u",
        str(Path(__file__).with_name("main.py")),
        "--cv-camera", str(camera),
        "--cv-auto-capture",
        "--cv-retry-limit", "600",
        "--cv-retry-interval", "0.2",
        "--send-to-plotter",
        "--plotter-url", plotter_url,
        "--resume-plotter",
        "--resume-at-park",
        "--plotter-distance", str(TOP_DISTANCE),
        "--pen-angle", str(PEN_ANGLE),
        "--board-size", "300",
        "--board-x", "240",
        "--board-y", "100",
        "--command-height", "550",
        "--park-x", str(PARK_POSITION[0]),
        "--park-y", str(PARK_POSITION[1]),
    ]
    if existing:
        command.append("--skip-initial-board")
    return command


def prepare_park(plotter_url, assume_parked_after_reset=False):
    client = MuralClient(
        plotter_url,
        park_position=PARK_POSITION,
    )
    state = client.get_state()
    if state is None:
        print("Plotter is unreachable; refusing to start the game.")
        return False

    phase = state.get("phase")
    if phase == "SetTopDistance":
        if not assume_parked_after_reset:
            print(
                "The ESP lost calibration. Do not continue from an arbitrary "
                "stopped point. First return the gondola to the known physical "
                "park (390,530); only then rerun with --parked."
            )
            return False
        return client.resume_calibration(
            TOP_DISTANCE,
            PEN_ANGLE,
            current_position=PARK_POSITION,
        )

    if phase != "BeginDrawing" or not state.get("readyForUpload"):
        print(f"Plotter is not ready (phase={phase!r}).")
        return False

    if not assume_parked_after_reset:
        print(
            "The plotter is calibrated, but this launcher cannot prove its physical "
            "position. Put the gondola at (390,530), then rerun with --parked. "
            "No positioning test path was sent."
        )
        return False

    print(
        "Using the asserted park position (390,530) without sending an extra "
        "positioning/test path."
    )
    return True


def main():
    parser = argparse.ArgumentParser(description="Start the physical plotter Tic-Tac-Toe game")
    parser.add_argument(
        "--existing",
        action="store_true",
        help="Use the grid already on the board instead of drawing a new one",
    )
    parser.add_argument(
        "--parked",
        action="store_true",
        help="Assert that the gondola is physically at (390,530) right now",
    )
    parser.add_argument("--camera", type=int, default=1, help="Board camera index (default: 1)")
    parser.add_argument(
        "--plotter-url",
        default=DEFAULT_PLOTTER_URL,
        help="Plotter IP or URL, for example 192.168.137.250 (default: auto-discover)",
    )
    args = parser.parse_args()

    plotter_url = discover_plotter_url(args.plotter_url)
    if plotter_url is None:
        return 1

    if not prepare_park(
        plotter_url,
        assume_parked_after_reset=args.parked,
    ):
        return 1

    mode = "existing board" if args.existing else "fresh board"
    print(f"Starting {mode} game...")
    return subprocess.call(
        build_game_command(
            plotter_url,
            args.camera,
            args.existing,
        ),
        cwd=Path(__file__).parent,
    )


if __name__ == "__main__":
    raise SystemExit(main())

"""Command-line configuration and dependency construction."""

import argparse

import commands
from engine import setup_board_size
from mural_client import MuralClient, discover_plotter_url
from tracker_state import TRACKER_STATE_PATH


def build_parser():
    parser = argparse.ArgumentParser(description="Plotter Tac Toe")
    parser.add_argument("--send-to-plotter", action="store_true", help="Send commands to the hardware plotter")
    parser.add_argument(
        "--plotter-url",
        default="auto",
        help="Plotter URL, or 'auto' to verify mDNS then scan the hotspot",
    )
    parser.add_argument("--board-size", type=float, default=300.0, help="Physical board size in mm")
    parser.add_argument("--cv-camera", type=int, default=1, help="Camera index")
    parser.add_argument("--cv-auto-capture", action="store_true", help="Capture without Enter prompts")
    parser.add_argument("--cv-retry-limit", type=int, default=30, help="Bounded CV retry count")
    parser.add_argument("--cv-retry-interval", type=float, default=0.2, help="Seconds between CV retries")
    parser.add_argument("--resume-plotter", action="store_true", help="Restore plotter calibration")
    parser.add_argument(
        "--resume-at-park",
        action="store_true",
        help="Assert that the stationary gondola is physically at the configured park coordinate",
    )
    parser.add_argument("--plotter-distance", type=float, default=1300.0)
    parser.add_argument("--pen-angle", type=float, default=50.0)
    parser.add_argument("--skip-initial-board", action="store_true")
    parser.add_argument("--board-x", type=float, default=240.0)
    parser.add_argument("--board-y", type=float, default=100.0)
    parser.add_argument("--command-height", type=float, default=550.0)
    parser.add_argument("--park-x", type=float, default=390.0)
    parser.add_argument("--park-y", type=float, default=530.0)
    parser.add_argument("--resume-game-state", action="store_true")
    parser.add_argument("--state-file", default=TRACKER_STATE_PATH)
    return parser


def parse_config(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return parser, args


def configure_geometry(args):
    setup_board_size(
        args.board_size,
        board_x=args.board_x,
        board_y=args.board_y,
        park_x=args.park_x,
        park_y=args.park_y,
    )
    commands.COMMAND_HEIGHT = args.command_height


def create_plotter_client(args):
    plotter_url = discover_plotter_url(args.plotter_url)
    if plotter_url is None:
        raise RuntimeError(
            "Could not find exactly one plotter. Connect it to the hotspot or "
            "pass --plotter-url http://<current-ip>."
        )
    park_position = (args.park_x, args.park_y) if args.park_x or args.park_y else None
    return MuralClient(
        base_url=plotter_url,
        park_position=park_position,
    )

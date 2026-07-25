"""CLI entry point for wall-plotter Tic-Tac-Toe."""

from app_config import configure_geometry, create_plotter_client, parse_config
from game_runner import run_game


def main(argv=None):
    parser, args = parse_config(argv)
    if not args.send_to_plotter:
        parser.error("--send-to-plotter is required for the physical application")
    configure_geometry(args)
    try:
        client = create_plotter_client(args)
    except RuntimeError as error:
        parser.error(str(error))
    run_game(args, parser, client)


if __name__ == "__main__":
    main()

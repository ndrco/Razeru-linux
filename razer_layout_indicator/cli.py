from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .app import App
from .config import DEFAULT_CONFIG_PATH, ensure_default_config, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Change Razer keyboard color on layout switch")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--once", action="store_true", help="Apply current layout once and exit")
    parser.add_argument("--print-layout", action="store_true", help="Print current layout and exit")
    parser.add_argument("--list-devices", action="store_true", help="List OpenRazer devices and exit")
    parser.add_argument("--verbose", action="store_true")
    return parser


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    ensure_default_config(args.config)
    config = load_config(args.config)
    app = App(config)

    if args.list_devices:
        for dev in app.razer.list_devices():
            print(f"{dev.name}\t{dev.serial}")
        return 0

    if args.print_layout:
        print(app.print_layout())
        return 0

    if args.once:
        app.apply_layout_once()
        return 0

    app.loop_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

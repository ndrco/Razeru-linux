from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .app import App
from .config import DEFAULT_CONFIG_PATH, load_config
from .layout_backend import LayoutBackend


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Razer layout scene daemon (layout-based effects, fixed keys, keypress overlay)"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--validate-config", action="store_true", help="Validate config and exit")
    parser.add_argument("--once", action="store_true", help="Apply current layout once and exit")
    parser.add_argument("--print-layout", action="store_true", help="Print current layout and exit")
    parser.add_argument("--list-devices", action="store_true", help="List OpenRazer devices and exit")
    parser.add_argument(
        "--dump-capabilities",
        action="store_true",
        help="Print lighting capabilities for selected devices and exit",
    )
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

    try:
        config = load_config(args.config)
    except Exception as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    if args.validate_config:
        print(f"OK\t{args.config}")
        return 0

    # Layout diagnostics should also work without a connected Razer device.
    if args.print_layout:
        try:
            backend = LayoutBackend(config.backend)
            layout = backend.current_layout()
            if not layout:
                raise RuntimeError("Current layout could not be determined")
            print(layout)
            return 0
        except Exception as exc:
            print(f"Layout error: {exc}", file=sys.stderr)
            return 3

    try:
        app = App(config, config_path=args.config)
    except Exception as exc:
        print(f"Startup error: {exc}", file=sys.stderr)
        return 3

    if args.list_devices:
        for dev in app.razer.list_devices():
            print(f"{dev.name}\t{dev.serial}")
        return 0

    if args.dump_capabilities:
        for cap in app.razer.capabilities():
            matrix = (
                f"{cap.matrix_rows}x{cap.matrix_cols}"
                if cap.matrix_rows > 0 and cap.matrix_cols > 0
                else "-"
            )
            print(
                f"{cap.name}\t{cap.serial}\tmatrix={matrix}"
                f"\tstatic={int(cap.supports_static)}"
                f"\twave={int(cap.supports_wave)}"
                f"\tspectrum={int(cap.supports_spectrum)}"
                f"\tbreath={int(cap.supports_breath_single)}"
                f"\treactive={int(cap.supports_reactive)}"
                f"\tripple={int(cap.supports_ripple)}"
            )
        return 0

    if args.once:
        app.apply_layout_once()
        return 0

    app.loop_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

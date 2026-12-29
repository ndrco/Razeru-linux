from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

from .app import App
from .config import DEFAULT_CONFIG_PATH, load_config
from .keychron import find_leds, led_status
from .keychron_usb import find_via
from .layout_backend import LayoutBackend


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Layout lighting for OpenRazer and Keychron K1 V6"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--validate-config", action="store_true", help="Validate config and exit")
    parser.add_argument("--once", action="store_true", help="Apply current layout once and exit")
    parser.add_argument("--print-layout", action="store_true", help="Print current layout and exit")
    parser.add_argument("--list-devices", action="store_true", help="List Keychron and enabled OpenRazer devices")
    parser.add_argument(
        "--check-keychron", action="store_true",
        help="Read K1 V6 Linux Scroll Lock state without starting OpenRazer",
    )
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

    if args.check_keychron:
        leds = find_leds()
        if not leds:
            print("No Keychron K1 V6 ANSI RGB Scroll Lock LED found", file=sys.stderr)
            return 1
        for led in leds:
            print(led_status(led))
        return 0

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

    if args.list_devices or args.dump_capabilities:
        for led in find_leds():
            caps = "\tsignal=scroll_lock\tfirmware=razeru-qmk-required" if args.dump_capabilities else ""
            print(f"{led_status(led)}{caps}")
        for path in find_via():
            print(f"Keychron K1 Version 6 (USB VIA)\t/dev/{path.name}\tstatic=1")
        if app.razer is None:
            return 0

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
        try:
            app.apply_layout_once()
        except Exception as exc:
            print(f"Apply error: {exc}", file=sys.stderr)
            return 1
        return 0

    # systemd sends SIGTERM on stop. Unwind the loop to restore volatile
    # Keychron state and release any evdev grabs.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    app.loop_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

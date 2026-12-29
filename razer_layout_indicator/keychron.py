"""One-bit layout signalling for the Keychron K1 Version 6 ANSI RGB."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path

LOG = logging.getLogger(__name__)
HID_ROOT = Path("/sys/bus/hid/devices")
MODEL = "Keychron K1 Version 6"


@dataclass(frozen=True)
class ScrollLed:
    transport: str
    brightness: Path

    def read(self) -> bool:
        value = self.brightness.read_text().strip()
        if value not in ("0", "1"):
            raise OSError(f"Unexpected LED value {value!r} in {self.brightness}")
        return value == "1"

    def write(self, on: bool) -> None:
        self.brightness.write_text("1\n" if on else "0\n")


def is_k1(device: Path) -> bool:
    # USB can prefix the product with the vendor.
    info = (device / "uevent").read_text().splitlines()
    return f"HID_NAME={MODEL}" in info or f"HID_NAME=Keychron {MODEL}" in info


def find_leds(root: Path = HID_ROOT) -> list[ScrollLed]:
    """Use the HID parent, never a global input number or the first keyboard."""
    leds = []
    for device in sorted(root.glob("000[35]:3434:0D10.*")):
        try:
            if not is_k1(device):
                continue
            transport = "Bluetooth" if device.name.startswith("0005:") else "USB"
            for path in device.glob("input/input*/input*::scrolllock/brightness"):
                leds.append(ScrollLed(transport, path))
        except OSError:
            # Device disappeared during enumeration.
            continue
    return leds


def led_status(led: ScrollLed) -> str:
    try:
        state = str(int(led.read()))
    except OSError as exc:
        state = f"unavailable ({exc})"
    return f"{MODEL} ({led.transport})\t{led.brightness.parent.name}\tscroll_lock={state}"


class KeychronController:
    """Optional direct output for desktops without XKB group indication."""

    def __init__(self, alternate_layout: str):
        self.alternate_layout = alternate_layout
        self._changed: dict[ScrollLed, tuple[bool, bool]] = {}
        self._errors: set[ScrollLed] = set()

    def apply(self, layout: str) -> int:
        desired = layout == self.alternate_layout
        leds = find_leds()
        self._errors.intersection_update(leds)
        for led in self._changed.keys() - set(leds):
            del self._changed[led]
        applied = 0
        for led in leds:
            try:
                current = led.read()
                if current != desired:
                    led.write(desired)
                    original, _ = self._changed.get(led, (current, current))
                    self._changed[led] = (original, desired)
                self._errors.discard(led)
                applied += 1
            except OSError as exc:
                if led not in self._errors:
                    LOG.warning("Keychron Scroll Lock unavailable: %s", exc)
                    self._errors.add(led)
        return applied

    def restore(self) -> None:
        for led, (original, last) in self._changed.items():
            try:
                if original != last and led.read() == last:
                    led.write(original)
            except OSError as exc:
                LOG.debug("Cannot restore Keychron LED: %s", exc)
        self._changed.clear()

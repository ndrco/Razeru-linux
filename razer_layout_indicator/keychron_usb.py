"""Volatile VIA RGB Matrix controls on the K1 V6's dedicated USB Raw HID interface."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import select
from typing import BinaryIO

from .config import Color
from .keychron import HID_ROOT, is_k1

LOG = logging.getLogger(__name__)
# Vendor usage FF60:61, two 32-byte reports, no report IDs. Never open
# the keyboard/consumer input collections, even on the same USB device.
VIA_DESCRIPTOR = bytes.fromhex(
    "06 60 ff 09 61 a1 01 09 62 15 00 26 ff 00 95 20 75 08 81 02 "
    "09 63 15 00 26 ff 00 95 20 75 08 91 02 c0"
)
GET, SET, CHANNEL = 0x08, 0x07, 3
EFFECT, COLOR = 2, 4
SOLID = 1


def find_via(root: Path = HID_ROOT) -> list[Path]:
    result = []
    for device in sorted(root.glob("0003:3434:0D10.*")):
        try:
            if is_k1(device) and (device / "report_descriptor").read_bytes() == VIA_DESCRIPTOR:
                result.extend(device.glob("hidraw/hidraw*"))
        except OSError:
            continue
    return result


def _exchange(stream: BinaryIO, *command: int, prefix_len: int = 3) -> bytes:
    payload = bytes(command)
    packet = b"\0" + payload.ljust(32, b"\0")
    if stream.write(packet) != len(packet) or not select.select([stream], [], [], 0.4)[0]:
        raise OSError("VIA write failed or timed out")
    reply = stream.read(32)
    if len(reply) != 32 or not reply.startswith(payload[:prefix_len]):
        raise OSError("Unexpected VIA reply")
    return reply


@dataclass(frozen=True)
class Lighting:
    effect: int
    hue: int
    saturation: int

    @classmethod
    def from_rgb(cls, rgb: Color) -> Lighting:
        # Preserve on-board brightness. K1 V6 1.0 scales a VIA brightness
        # write of 255 down to 254, so writing it back is lossy.
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        return cls(SOLID if v else 0, round(h * 255), round(s * 255))

    @classmethod
    def read(cls, stream: BinaryIO) -> Lighting:
        version = _exchange(stream, 1)
        if int.from_bytes(version[1:3], "big") != 12:
            raise OSError("Expected VIA protocol 12")
        mode = _exchange(stream, GET, CHANNEL, EFFECT)[3]
        hue, sat = _exchange(stream, GET, CHANNEL, COLOR)[3:5]
        return cls(mode, hue, sat)

    def write(self, stream: BinaryIO) -> None:
        # QMK ignores color changes while disabled. Restore the color first.
        _exchange(stream, SET, CHANNEL, EFFECT, self.effect or SOLID)
        _exchange(stream, SET, CHANNEL, COLOR, self.hue, self.saturation)
        if not self.effect:
            _exchange(stream, SET, CHANNEL, EFFECT, 0)
        # No VIA custom_save (0x09) or keymap writes.


class ViaController:
    def __init__(self) -> None:
        self._states: dict[Path, tuple[Lighting, Lighting]] = {}
        self._errors: set[Path] = set()

    @staticmethod
    def _open(interface: Path) -> BinaryIO:
        stream = (Path("/dev") / interface.name).open("r+b", buffering=0)
        try:
            number = os.fstat(stream.fileno()).st_rdev
            if (interface / "dev").read_text().strip() != f"{os.major(number)}:{os.minor(number)}":
                raise OSError("Keychron USB device changed")
        except Exception:
            stream.close()
            raise
        return stream

    def apply(self, color: Color) -> int:
        target = Lighting.from_rgb(color)
        devices = find_via()
        self._errors.intersection_update(devices)
        for path in self._states.keys() - set(devices):
            del self._states[path]
        count = 0
        for path in devices:
            if path in self._states and self._states[path][1] == target:
                count += 1
                continue
            try:
                with self._open(path) as stream:
                    current = Lighting.read(stream)
                    original = self._states[path][0] if path in self._states else current
                    if current != target:
                        try:
                            target.write(stream)
                            if Lighting.read(stream) != target:
                                raise OSError("VIA lighting readback mismatch")
                        except OSError:
                            current.write(stream)
                            raise
                    self._states[path] = (original, target)
                self._errors.discard(path)
                count += 1
            except OSError as exc:
                if path not in self._errors:
                    LOG.warning("Keychron VIA unavailable: %s", exc)
                    self._errors.add(path)
        return count

    def restore(self) -> None:
        for path, (original, last) in self._states.items():
            try:
                with self._open(path) as stream:
                    if original != last and Lighting.read(stream) == last:
                        original.write(stream)
            except OSError as exc:
                LOG.debug("Cannot restore VIA lighting: %s", exc)
        self._states.clear()

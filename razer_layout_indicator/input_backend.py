from __future__ import annotations

import logging
import re
import select
import threading
from typing import Callable, Iterable, List, Optional, Pattern

from .keymap import keycode_to_matrix_pos

LOG = logging.getLogger(__name__)


class InputBackendError(RuntimeError):
    pass


class EvdevInputBackend:
    """
    Read keyboard press events from /dev/input/event* and map them to
    keyboard matrix coordinates.
    """

    def __init__(
        self,
        device_filters: Optional[Iterable[str]] = None,
        grab: bool = False,
    ):
        self._device_filters = [self._compile_filter(item) for item in (device_filters or [])]
        self._grab = bool(grab)
        self._devices: List[object] = []
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._callback: Optional[Callable[[int, int], None]] = None

    @staticmethod
    def _compile_filter(text: str) -> Pattern[str]:
        try:
            return re.compile(text)
        except re.error:
            return re.compile(re.escape(text))

    def _matches_filter(self, path: str, name: str) -> bool:
        if not self._device_filters:
            return True
        hay = f"{path} {name}"
        return any(regex.search(hay) for regex in self._device_filters)

    @staticmethod
    def _is_keyboard_like(keys: set[int], ecodes) -> bool:
        # Filters out most non-keyboard input nodes.
        must_have_any = {
            ecodes.KEY_A,
            ecodes.KEY_Q,
            ecodes.KEY_Z,
            ecodes.KEY_1,
            ecodes.KEY_SPACE,
            ecodes.KEY_ENTER,
        }
        return any(code in keys for code in must_have_any)

    def _discover_devices(self) -> List[object]:
        try:
            from evdev import InputDevice, ecodes, list_devices
        except Exception as exc:  # pragma: no cover - optional dependency
            raise InputBackendError(
                "python3-evdev is unavailable. Install it to enable keypress effects."
            ) from exc

        devices = []
        for path in list_devices():
            try:
                dev = InputDevice(path)
                caps = dev.capabilities()
                key_codes = set(caps.get(ecodes.EV_KEY, []))
                if not key_codes:
                    dev.close()
                    continue
                if not self._is_keyboard_like(key_codes, ecodes):
                    dev.close()
                    continue
                if not self._matches_filter(path, dev.name or ""):
                    dev.close()
                    continue
                devices.append(dev)
            except Exception:
                continue

        return devices

    def start(self, callback: Callable[[int, int], None]) -> int:
        if self._thread and self._thread.is_alive():
            return len(self._devices)

        devices = self._discover_devices()
        if not devices:
            raise InputBackendError(
                "No keyboard event devices found (or no permissions for /dev/input/event*)."
            )

        self._callback = callback
        self._devices = devices
        self._stop_event.clear()

        if self._grab:
            for dev in self._devices:
                try:
                    dev.grab()
                except Exception:
                    LOG.warning("Unable to grab input device: %s", getattr(dev, "path", "?"))

        self._thread = threading.Thread(
            target=self._run_loop,
            name="evdev-input-backend",
            daemon=True,
        )
        self._thread.start()
        return len(self._devices)

    def _run_loop(self) -> None:
        try:
            from evdev import ecodes
        except Exception:  # pragma: no cover - optional dependency
            return

        while not self._stop_event.is_set():
            try:
                ready, _, _ = select.select(self._devices, [], [], 0.20)
            except Exception:
                continue

            for dev in ready:
                try:
                    events = dev.read()
                except BlockingIOError:
                    continue
                except OSError:
                    continue
                except Exception:
                    continue

                for event in events:
                    if event.type != ecodes.EV_KEY:
                        continue
                    # 1=press, 2=autorepeat
                    if event.value not in (1, 2):
                        continue
                    pos = keycode_to_matrix_pos(event.code)
                    if not pos or self._callback is None:
                        continue
                    row, col = pos
                    self._callback(row, col)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

        for dev in self._devices:
            if self._grab:
                try:
                    dev.ungrab()
                except Exception:
                    pass
            try:
                dev.close()
            except Exception:
                pass

        self._devices = []
        self._thread = None

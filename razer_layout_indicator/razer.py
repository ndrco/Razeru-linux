from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Pattern


class RazerError(RuntimeError):
    pass


@dataclass(slots=True)
class DeviceInfo:
    name: str
    serial: str


class RazerController:
    def __init__(self, device_name_regex: Optional[str] = None):
        self._device_regex: Optional[Pattern[str]] = (
            re.compile(device_name_regex) if device_name_regex else None
        )
        self._manager = self._create_manager()
        self._devices = self._select_devices(self._manager.devices)

    @staticmethod
    def _create_manager():
        try:
            import openrazer.client
        except Exception as exc:  # pragma: no cover
            raise RazerError(
                "python3-openrazer is unavailable in this interpreter. "
                "Install it with apt and use a venv created with --system-site-packages."
            ) from exc

        try:
            return openrazer.client.DeviceManager()
        except Exception as exc:
            raise RazerError("Unable to connect to OpenRazer daemon") from exc

    def _select_devices(self, devices: Iterable[object]) -> List[object]:
        selected = []
        for dev in devices:
            name = getattr(dev, "name", "") or ""
            if self._device_regex and not self._device_regex.search(name):
                continue
            if not hasattr(dev, "fx"):
                continue
            if not hasattr(getattr(dev, "fx"), "static"):
                continue
            selected.append(dev)
        return selected

    def list_devices(self) -> List[DeviceInfo]:
        result: List[DeviceInfo] = []
        for dev in self._manager.devices:
            result.append(
                DeviceInfo(
                    name=str(getattr(dev, "name", "Unknown")),
                    serial=str(getattr(dev, "serial", "")),
                )
            )
        return result

    @property
    def selected_count(self) -> int:
        return len(self._devices)

    def set_static(self, r: int, g: int, b: int) -> int:
        applied = 0
        for dev in self._devices:
            dev.fx.static(int(r), int(g), int(b))
            applied += 1
        if applied == 0:
            raise RazerError(
                "No matching Razer devices with a static lighting effect were found"
            )
        return applied

from __future__ import annotations

import re
from dataclasses import dataclass, field
import logging
import threading
import time
from typing import Callable, Iterable, List, Optional, Pattern, Sequence, Tuple

Color = Tuple[int, int, int]
Frame = Sequence[Sequence[Color]]
LOG = logging.getLogger(__name__)


class RazerError(RuntimeError):
    pass


class RazerDeviceWatcher:
    """Watch OpenRazer's D-Bus hotplug signals on a private event loop."""

    def __init__(self) -> None:
        self._callback: Optional[Callable[[str], None]] = None
        self._bus = None
        self._loop = None
        self._matches: list[object] = []
        self._thread: Optional[threading.Thread] = None

    @staticmethod
    def _open_bus_and_loop():
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib

        loop = GLib.MainLoop()
        # DeviceManager has already opened the shared session bus without a
        # GLib loop. A private connection avoids changing its dispatch model.
        bus = dbus.SessionBus(private=True, mainloop=DBusGMainLoop())
        return bus, loop

    def _emit(self, event: str) -> None:
        callback = self._callback
        if callback is None:
            return
        try:
            callback(event)
        except Exception:
            LOG.exception("OpenRazer device event callback failed")

    def start(self, callback: Callable[[str], None]) -> bool:
        self.stop()
        try:
            bus, loop = self._open_bus_and_loop()
            matches = [
                bus.add_signal_receiver(
                    lambda: self._emit("removed"),
                    signal_name="device_removed",
                    dbus_interface="razer.devices",
                    bus_name="org.razer",
                    path="/org/razer",
                ),
                bus.add_signal_receiver(
                    lambda: self._emit("added"),
                    signal_name="device_added",
                    dbus_interface="razer.devices",
                    bus_name="org.razer",
                    path="/org/razer",
                ),
            ]
        except Exception:
            LOG.exception("failed to subscribe to OpenRazer device events")
            return False

        self._callback = callback
        self._bus = bus
        self._loop = loop
        self._matches = matches
        thread = threading.Thread(
            target=loop.run,
            name="openrazer-device-monitor",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        return True

    def stop(self) -> None:
        self._callback = None
        for match in self._matches:
            try:
                match.remove()
            except Exception:
                LOG.debug("failed to remove OpenRazer signal match", exc_info=True)
        self._matches = []

        loop = self._loop
        self._loop = None
        if loop is not None:
            try:
                loop.quit()
            except Exception:
                LOG.debug("failed to stop OpenRazer event loop", exc_info=True)

        thread = self._thread
        self._thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)

        bus = self._bus
        self._bus = None
        if bus is not None:
            try:
                bus.close()
            except Exception:
                LOG.debug("failed to close OpenRazer event bus", exc_info=True)

    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()


@dataclass(slots=True)
class DeviceInfo:
    name: str
    serial: str


@dataclass(slots=True)
class DeviceCapabilitiesInfo:
    name: str
    serial: str
    matrix_rows: int
    matrix_cols: int
    supports_static: bool
    supports_wave: bool
    supports_spectrum: bool
    supports_breath_single: bool
    supports_reactive: bool
    supports_ripple: bool


@dataclass(slots=True)
class SelectedDevice:
    name: str
    serial: str
    device_type: str
    supports_matrix: bool
    matrix_rows: int
    matrix_cols: int
    supports_static: bool
    supports_wave: bool
    supports_spectrum: bool
    supports_breath_single: bool
    supports_reactive: bool
    supports_ripple: bool
    device: object = field(repr=False)


class RazerController:
    def __init__(self, device_name_regex: Optional[str] = None):
        self._device_regex: Optional[Pattern[str]] = (
            re.compile(device_name_regex) if device_name_regex else None
        )
        self._last_refresh_attempt_monotonic = 0.0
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

    @staticmethod
    def _cap_bool(caps: dict, key: str, fallback: bool = False) -> bool:
        value = caps.get(key)
        if isinstance(value, bool):
            return value
        if value is None:
            return fallback
        return bool(value)

    def _to_selected_device(self, dev: object) -> Optional[SelectedDevice]:
        name = str(getattr(dev, "name", "") or "")
        if self._device_regex and not self._device_regex.search(name):
            return None

        fx = getattr(dev, "fx", None)
        if fx is None:
            return None

        caps = getattr(dev, "capabilities", {})
        if not isinstance(caps, dict):
            caps = {}

        advanced = getattr(fx, "advanced", None)
        supports_matrix = (
            self._cap_bool(caps, "lighting_led_matrix") and advanced is not None
        )
        matrix_rows = int(getattr(advanced, "rows", 0)) if supports_matrix else 0
        matrix_cols = int(getattr(advanced, "cols", 0)) if supports_matrix else 0

        supports_static = self._cap_bool(caps, "lighting_static", hasattr(fx, "static"))
        supports_wave = self._cap_bool(caps, "lighting_wave", hasattr(fx, "wave"))
        supports_spectrum = self._cap_bool(
            caps, "lighting_spectrum", hasattr(fx, "spectrum")
        )
        supports_breath_single = self._cap_bool(
            caps, "lighting_breath_single", hasattr(fx, "breath_single")
        )
        supports_reactive = self._cap_bool(
            caps, "lighting_reactive", hasattr(fx, "reactive")
        )
        supports_ripple = self._cap_bool(caps, "lighting_ripple", hasattr(fx, "ripple"))

        if not any(
            [
                supports_matrix,
                supports_static,
                supports_wave,
                supports_spectrum,
                supports_breath_single,
                supports_reactive,
                supports_ripple,
            ]
        ):
            return None

        return SelectedDevice(
            name=name or "Unknown",
            serial=str(getattr(dev, "serial", "")),
            device_type=str(getattr(dev, "type", "") or "").strip().lower(),
            supports_matrix=supports_matrix,
            matrix_rows=matrix_rows,
            matrix_cols=matrix_cols,
            supports_static=supports_static,
            supports_wave=supports_wave,
            supports_spectrum=supports_spectrum,
            supports_breath_single=supports_breath_single,
            supports_reactive=supports_reactive,
            supports_ripple=supports_ripple,
            device=dev,
        )

    def _select_devices(self, devices: Iterable[object]) -> List[SelectedDevice]:
        selected: List[SelectedDevice] = []
        for dev in devices:
            info = self._to_selected_device(dev)
            if info is not None:
                selected.append(info)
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
    def has_matrix_devices(self) -> bool:
        return any(dev.supports_matrix for dev in self._devices)

    def capabilities(self) -> List[DeviceCapabilitiesInfo]:
        out: List[DeviceCapabilitiesInfo] = []
        for dev in self._devices:
            out.append(
                DeviceCapabilitiesInfo(
                    name=dev.name,
                    serial=dev.serial,
                    matrix_rows=dev.matrix_rows,
                    matrix_cols=dev.matrix_cols,
                    supports_static=dev.supports_static,
                    supports_wave=dev.supports_wave,
                    supports_spectrum=dev.supports_spectrum,
                    supports_breath_single=dev.supports_breath_single,
                    supports_reactive=dev.supports_reactive,
                    supports_ripple=dev.supports_ripple,
                )
            )
        return out

    def selected_devices(self) -> List[SelectedDevice]:
        return list(self._devices)

    def _apply_matrix_frame(self, info: SelectedDevice, frame: Frame) -> bool:
        if not info.supports_matrix:
            return False
        fx = getattr(info.device, "fx", None)
        if fx is None or getattr(fx, "advanced", None) is None:
            return False
        advanced = fx.advanced

        rows = min(info.matrix_rows, len(frame))
        cols = min(info.matrix_cols, len(frame[0]) if rows else 0)
        if rows <= 0 or cols <= 0:
            return False

        advanced.matrix.reset()
        for row in range(rows):
            row_data = frame[row]
            for col in range(cols):
                advanced.matrix[row, col] = row_data[col]
        advanced.draw()
        return True

    def _refresh_manager_devices(self) -> bool:
        self._last_refresh_attempt_monotonic = time.monotonic()
        try:
            manager = self._create_manager()
            devices = self._select_devices(manager.devices)
        except Exception:
            LOG.exception("failed to reconnect to OpenRazer daemon")
            return False
        self._manager = manager
        self._devices = devices
        LOG.info("reconnected to OpenRazer daemon, selected devices=%s", len(devices))
        return True

    def refresh_devices(self) -> bool:
        """Replace cached OpenRazer handles after a USB hotplug event."""
        return self._refresh_manager_devices()

    def daemon_device_count(self) -> int:
        """Return the unfiltered device count currently reported by OpenRazer."""
        dbus_devices = getattr(self._manager, "_dbus_devices", None)
        get_devices = getattr(dbus_devices, "getDevices", None)
        if get_devices is not None:
            return len(get_devices())
        # Keep this usable with alternative/fake DeviceManager implementations.
        return len(self._manager.devices)

    def _maybe_refresh_manager_devices(self, min_interval_s: float = 3.0) -> bool:
        last_attempt = getattr(self, "_last_refresh_attempt_monotonic", 0.0)
        if (time.monotonic() - last_attempt) < min_interval_s:
            return False
        return self._refresh_manager_devices()

    def _apply_matrix_frames_once(
        self, frame_provider: Callable[[int, int], Frame]
    ) -> tuple[int, int, int]:
        applied = 0
        failed = 0
        attempted = 0
        for info in self._devices:
            if not info.supports_matrix:
                continue
            attempted += 1
            try:
                frame = frame_provider(info.matrix_rows, info.matrix_cols)
                if self._apply_matrix_frame(info, frame):
                    applied += 1
            except Exception:
                failed += 1
                LOG.exception("failed to apply matrix frame on %s (%s)", info.name, info.serial)
        return applied, failed, attempted

    def apply_matrix_frames(
        self, frame_provider: Callable[[int, int], Frame]
    ) -> int:
        applied, failed, attempted = self._apply_matrix_frames_once(frame_provider)
        if attempted == 0 and self._maybe_refresh_manager_devices():
            retry_applied, _, _ = self._apply_matrix_frames_once(frame_provider)
            return retry_applied
        if attempted > 0 and applied == 0 and failed > 0:
            LOG.warning(
                "matrix frame updates failed on all devices, trying OpenRazer reconnect"
            )
            if self._refresh_manager_devices():
                retry_applied, _, _ = self._apply_matrix_frames_once(frame_provider)
                return retry_applied
        return applied

    def _apply_hardware_scene_to_device(
        self,
        info: SelectedDevice,
        effect: str,
        primary: Color,
        direction: str,
    ) -> bool:
        fx = getattr(info.device, "fx", None)
        if fx is None:
            return False

        if effect == "spectrum" and info.supports_spectrum:
            fx.spectrum()
            return True

        if effect in {"wave", "wave_sweep"} and info.supports_wave:
            try:
                from openrazer.client import constants as c
            except Exception:
                c = None
            if c is None:
                return False
            wave_dir = c.WAVE_LEFT if direction == "right_to_left" else c.WAVE_RIGHT
            fx.wave(wave_dir)
            return True

        if effect == "breath" and info.supports_breath_single:
            fx.breath_single(*primary)
            return True

        if info.supports_static:
            fx.static(*primary)
            return True
        return False

    def apply_non_matrix_scene(
        self, effect: str, primary: Color, direction: str = "left_to_right"
    ) -> int:
        if not self._devices:
            self._maybe_refresh_manager_devices()

        applied = 0
        for info in self._devices:
            if info.supports_matrix:
                continue
            try:
                if self._apply_hardware_scene_to_device(info, effect, primary, direction):
                    applied += 1
            except Exception:
                LOG.exception(
                    "failed to apply hardware scene on %s (%s)",
                    info.name,
                    info.serial,
                )
        return applied

    @staticmethod
    def _call_static_if_supported(target: object, color: Color) -> bool:
        static_fn = getattr(target, "static", None)
        if static_fn is None:
            return False
        result = static_fn(int(color[0]), int(color[1]), int(color[2]))
        # OpenRazer methods usually return bool, but treat None as "called".
        return True if result is None else bool(result)

    def _apply_misc_leds_static(self, fx: object, color: Color) -> bool:
        misc = getattr(fx, "misc", None)
        if misc is None:
            return False

        updated = False
        # Many mice expose per-zone LEDs instead of global fx.static.
        zone_attrs = (
            "logo",
            "scroll_wheel",
            "left",
            "right",
            "backlight",
            "charging",
            "fast_charging",
            "fully_charged",
        )
        for zone_attr in zone_attrs:
            led = getattr(misc, zone_attr, None)
            if led is None:
                continue
            try:
                if self._call_static_if_supported(led, color):
                    updated = True
            except Exception:
                LOG.exception("failed to set mouse zone '%s' static color", zone_attr)
        return updated

    def apply_mouse_static(
        self, color: Color, include_unfiltered: bool = False
    ) -> int:
        applied = 0
        devices = self._manager.devices if include_unfiltered else [d.device for d in self._devices]
        if not devices and self._maybe_refresh_manager_devices():
            devices = self._manager.devices if include_unfiltered else [d.device for d in self._devices]
        for dev in devices:
            try:
                dev_type = str(getattr(dev, "type", "") or "").strip().lower()
                if dev_type not in {"mouse", "mousemat"}:
                    continue

                fx = getattr(dev, "fx", None)
                if fx is None:
                    continue

                device_applied = False

                if hasattr(fx, "static"):
                    try:
                        device_applied = self._call_static_if_supported(fx, color)
                    except Exception:
                        LOG.exception(
                            "failed to apply global static for mouse on %s (%s)",
                            str(getattr(dev, "name", "Unknown")),
                            str(getattr(dev, "serial", "")),
                        )

                if not device_applied:
                    advanced = getattr(fx, "advanced", None)
                    if advanced is not None:
                        rows = int(getattr(advanced, "rows", 0))
                        cols = int(getattr(advanced, "cols", 0))
                        if rows > 0 and cols > 0:
                            advanced.matrix.reset()
                            for row in range(rows):
                                for col in range(cols):
                                    advanced.matrix[row, col] = (
                                        int(color[0]),
                                        int(color[1]),
                                        int(color[2]),
                                    )
                            advanced.draw()
                            device_applied = True

                if not device_applied:
                    device_applied = self._apply_misc_leds_static(fx, color)

                if device_applied:
                    applied += 1
            except Exception:
                LOG.exception(
                    "failed to apply mouse static on %s (%s)",
                    str(getattr(dev, "name", "Unknown")),
                    str(getattr(dev, "serial", "")),
                )
        return applied

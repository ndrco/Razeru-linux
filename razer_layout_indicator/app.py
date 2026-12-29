from __future__ import annotations

from collections import deque
import logging
import subprocess
import time
from pathlib import Path
import threading
from typing import TYPE_CHECKING, Deque, Dict, List, Optional, Tuple

from .config import AppConfig, SceneConfig, load_config
from .effects import (
    KeypressPoint,
    apply_fixed_keys,
    apply_keypress_overlay,
    render_scene_frame,
)
from .input_backend import EvdevInputBackend, InputBackendError
from .keychron import KeychronController
from .keychron_usb import ViaController
from .layout_backend import LayoutBackend

if TYPE_CHECKING:
    from .razer import RazerController, RazerDeviceWatcher

LOG = logging.getLogger(__name__)
OPENRAZER_EMPTY_GRACE_S = 5.0
OPENRAZER_RESTART_COOLDOWN_S = 30.0
RAZER_DRIVER_PATHS = (
    Path("/sys/bus/hid/drivers/razerkbd"),
    Path("/sys/bus/hid/drivers/razermouse"),
)


class App:
    def __init__(self, config: AppConfig, config_path: Optional[Path] = None):
        self.config = config
        self.config_path = config_path
        self.backend = LayoutBackend(config.backend)
        self.razer = self._build_razer(config)
        self.keychron = self._build_keychron(config)
        self.via = ViaController() if config.devices.keychron_usb else None
        self._mouse_razer: Optional[RazerController] = None
        self._last_layout: Optional[str] = None
        self._layout_since_monotonic: float = time.monotonic()

        self._keypress_points: Deque[KeypressPoint] = deque()
        self._keypress_lock = threading.Lock()
        self._input_backend: Optional[EvdevInputBackend] = None
        self._layout_events: Deque[str] = deque()
        self._layout_events_lock = threading.Lock()
        self._wake = threading.Event()
        self._layout_event_watcher_active = False
        self._razer_device_events: Deque[str] = deque()
        self._razer_device_events_lock = threading.Lock()
        self._razer_device_watcher: Optional[RazerDeviceWatcher] = None
        self._razer_device_watcher_active = False
        self._openrazer_empty_since: Optional[float] = None
        self._openrazer_last_restart: Optional[float] = None
        self._openrazer_recovery_pending = False

        self._matrix_force_render = True
        self._had_keypress_points = False
        self._last_config_mtime_ns = self._read_config_mtime_ns()
        self._mouse_sync_no_device_warned = False
        self._refresh_mouse_controller()

    def _read_config_mtime_ns(self) -> Optional[int]:
        if not self.config_path:
            return None
        try:
            return self.config_path.stat().st_mtime_ns
        except Exception:
            return None

    @staticmethod
    def _build_razer(cfg: AppConfig) -> Optional[RazerController]:
        if not cfg.devices.openrazer:
            return None
        from .razer import RazerController

        return RazerController(cfg.device_name_regex)

    @staticmethod
    def _build_keychron(cfg: AppConfig) -> Optional[KeychronController]:
        if not cfg.devices.keychron_direct:
            return None
        return KeychronController(cfg.devices.keychron_layout)

    @staticmethod
    def _build_mouse_controller(cfg: AppConfig) -> tuple[Optional[RazerController], bool]:
        if not cfg.devices.openrazer or not cfg.engine.sync_mouse:
            return None, False
        from .razer import RazerController

        try:
            # Mouse sync should not depend on keyboard regex filter.
            return RazerController(None), False
        except Exception as exc:
            LOG.warning("mouse sync disabled: %s", exc)
            return None, False

    def _refresh_mouse_controller(self) -> None:
        self._mouse_razer, self._mouse_sync_no_device_warned = self._build_mouse_controller(
            self.config
        )

    def _apply_mouse_sync(self, color: Tuple[int, int, int]) -> int:
        if self._mouse_razer is None:
            return 0
        try:
            applied = self._mouse_razer.apply_mouse_static(color, include_unfiltered=True)
            if applied <= 0 and not self._mouse_sync_no_device_warned:
                LOG.warning(
                    "mouse sync enabled, but no compatible mouse lighting zones were found"
                )
                self._mouse_sync_no_device_warned = True
            return applied
        except Exception:
            LOG.exception("failed to sync mouse lighting")
            return 0

    @staticmethod
    def _scene_is_dynamic(scene: SceneConfig) -> bool:
        return scene.effect in {"gradient_shift", "breath", "wave_sweep"}

    def _effective_scene(self, scene: SceneConfig) -> SceneConfig:
        if not self.config.engine.disable_effects:
            return scene
        return SceneConfig(
            effect="static",
            primary=scene.primary,
            secondary=None,
            speed=0.0,
            direction="left_to_right",
        )

    def _keypress_callback(self, row: int, col: int) -> None:
        with self._keypress_lock:
            self._keypress_points.append(
                KeypressPoint(timestamp=time.monotonic(), row=row, col=col)
            )

    def _prune_keypress_points(self, now_s: float) -> None:
        duration_s = max(0.001, self.config.keypress.duration_ms / 1000.0)
        with self._keypress_lock:
            while self._keypress_points:
                oldest = self._keypress_points[0]
                if now_s - oldest.timestamp <= duration_s:
                    break
                self._keypress_points.popleft()

    def _snapshot_keypress_points(self) -> List[KeypressPoint]:
        with self._keypress_lock:
            return list(self._keypress_points)

    def _stop_input_backend(self) -> None:
        if self._input_backend is not None:
            self._input_backend.stop()
            self._input_backend = None

    def _layout_event_callback(self, layout: str) -> None:
        with self._layout_events_lock:
            if self._layout_events and self._layout_events[-1] == layout:
                return
            self._layout_events.append(layout)
        self._wake.set()

    def _drain_layout_events(self) -> List[str]:
        with self._layout_events_lock:
            events = list(self._layout_events)
            self._layout_events.clear()
        return events

    def _consume_layout_events(self, now_s: float) -> bool:
        consumed = False
        for layout in self._drain_layout_events():
            if layout and layout != self._last_layout:
                self._activate_layout(layout, now_s)
                consumed = True
        return consumed

    def _start_layout_event_watcher(self) -> None:
        self._layout_event_watcher_active = False
        try:
            self.backend.stop_layout_events()
        except Exception:
            LOG.exception("failed to stop previous layout event watcher")

        try:
            self._layout_event_watcher_active = self.backend.start_layout_events(
                self._layout_event_callback
            )
        except Exception:
            LOG.exception("failed to start layout event watcher")
            self._layout_event_watcher_active = False

        if self._layout_event_watcher_active:
            LOG.info("layout event watcher started")
        else:
            LOG.info("layout event watcher unavailable, using polling")

    def _stop_layout_event_watcher(self) -> None:
        self._layout_event_watcher_active = False
        try:
            self.backend.stop_layout_events()
        except Exception:
            LOG.exception("failed to stop layout event watcher")
        with self._layout_events_lock:
            self._layout_events.clear()

    def _razer_device_event_callback(self, event: str) -> None:
        with self._razer_device_events_lock:
            self._razer_device_events.append(event)
        self._wake.set()

    def _start_razer_device_watcher(self) -> None:
        if self.razer is None:
            return
        from .razer import RazerDeviceWatcher

        if self._razer_device_watcher is None:
            self._razer_device_watcher = RazerDeviceWatcher()
        self._razer_device_watcher_active = False
        try:
            self._razer_device_watcher_active = self._razer_device_watcher.start(
                self._razer_device_event_callback
            )
        except Exception:
            LOG.exception("failed to start OpenRazer device watcher")

        if self._razer_device_watcher_active:
            LOG.info("OpenRazer device watcher started")
        else:
            LOG.warning(
                "OpenRazer device watcher unavailable; using periodic device refresh"
            )

    def _stop_razer_device_watcher(self) -> None:
        self._razer_device_watcher_active = False
        try:
            if self._razer_device_watcher is not None:
                self._razer_device_watcher.stop()
        except Exception:
            LOG.exception("failed to stop OpenRazer device watcher")
        self._razer_device_watcher = None
        with self._razer_device_events_lock:
            self._razer_device_events.clear()

    def _drain_razer_device_events(self) -> List[str]:
        with self._razer_device_events_lock:
            events = list(self._razer_device_events)
            self._razer_device_events.clear()
        return events

    def _refresh_razer_devices(self, restart_input: bool = False) -> bool:
        if self.razer is None:
            return False
        refreshed = False
        try:
            refreshed = self.razer.refresh_devices()
        except Exception:
            LOG.exception("failed to refresh OpenRazer devices")

        if self._mouse_razer is not None:
            try:
                self._mouse_razer.refresh_devices()
            except Exception:
                LOG.exception("failed to refresh OpenRazer mouse devices")

        if restart_input:
            self._start_input_backend_if_needed()

        # A static matrix scene normally renders only once. Force the next
        # frame onto the newly created OpenRazer device object.
        self._matrix_force_render = True
        if self._last_layout:
            scene = self._effective_scene(self._get_scene_for_layout(self._last_layout))
            self._apply_non_matrix_scene(scene)
            self._apply_mouse_sync(scene.primary)
        return refreshed

    def _consume_razer_device_events(self) -> bool:
        events = self._drain_razer_device_events()
        if not events:
            return False
        LOG.info("OpenRazer device change detected: %s", ", ".join(events))
        return self._refresh_razer_devices(restart_input="added" in events)

    def _razer_device_events_running(self) -> bool:
        if not self._razer_device_watcher_active or self._razer_device_watcher is None:
            return False
        if self._razer_device_watcher.running():
            return True
        self._razer_device_watcher_active = False
        LOG.warning(
            "OpenRazer device watcher stopped; switching to periodic device refresh"
        )
        return False

    @staticmethod
    def _razer_driver_devices_present(
        driver_paths: Tuple[Path, ...] = RAZER_DRIVER_PATHS,
    ) -> bool:
        for driver_path in driver_paths:
            try:
                for entry in driver_path.iterdir():
                    if entry.name != "module" and entry.is_dir():
                        return True
            except (FileNotFoundError, PermissionError, OSError):
                continue
        return False

    @staticmethod
    def _restart_openrazer_daemon() -> bool:
        try:
            result = subprocess.run(
                [
                    "systemctl",
                    "--user",
                    "restart",
                    "openrazer-daemon.service",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=15.0,
            )
        except Exception:
            LOG.exception("failed to restart openrazer-daemon.service")
            return False

        if result.returncode == 0:
            LOG.warning("restarted openrazer-daemon.service after stalled hotplug")
            return True
        detail = (result.stderr or result.stdout).strip()
        LOG.error(
            "failed to restart openrazer-daemon.service: exit=%s%s",
            result.returncode,
            f": {detail}" if detail else "",
        )
        return False

    def _check_openrazer_health(self, now_s: float) -> bool:
        """Recover when kernel devices exist but OpenRazer's list stays empty."""
        if self.razer is None or not self._razer_driver_devices_present():
            self._openrazer_empty_since = None
            self._openrazer_recovery_pending = False
            return False

        try:
            device_count = self.razer.daemon_device_count()
        except Exception:
            LOG.warning("unable to query OpenRazer device list", exc_info=True)
            return False

        if device_count > 0:
            was_unhealthy = self._openrazer_empty_since is not None
            self._openrazer_empty_since = None
            if was_unhealthy or self._openrazer_recovery_pending:
                LOG.info("OpenRazer device list recovered: devices=%s", device_count)
                self._refresh_razer_devices(restart_input=True)
            self._openrazer_recovery_pending = False
            return False

        if self._openrazer_empty_since is None:
            self._openrazer_empty_since = now_s
            LOG.warning(
                "Razer kernel devices are present, but OpenRazer reports none; "
                "waiting %.1fs before recovery",
                OPENRAZER_EMPTY_GRACE_S,
            )
            return False

        if (now_s - self._openrazer_empty_since) < OPENRAZER_EMPTY_GRACE_S:
            return False
        if (
            self._openrazer_last_restart is not None
            and (now_s - self._openrazer_last_restart)
            < OPENRAZER_RESTART_COOLDOWN_S
        ):
            return False

        self._openrazer_last_restart = now_s
        self._openrazer_empty_since = now_s
        restarted = self._restart_openrazer_daemon()
        if restarted:
            self._openrazer_recovery_pending = True
            # Recreate the private D-Bus subscription against the new daemon.
            self._start_razer_device_watcher()
        return restarted

    def _layout_poll_interval_s(self) -> float:
        base = max(0.05, self.config.poll_interval)
        if self._layout_event_watcher_active and not self.backend.layout_events_running():
            self._layout_event_watcher_active = False
            LOG.warning("layout event watcher is not running, switching to polling mode")
        if self._layout_event_watcher_active:
            return max(1.0, base)
        return base

    def _start_input_backend_if_needed(self) -> None:
        self._stop_input_backend()
        if (
            self.razer is None
            or not self.config.input.enabled
            or not self.config.keypress.enabled
            or self.config.engine.disable_effects
        ):
            return

        backend_name = self.config.input.backend.strip().lower()
        if backend_name != "evdev":
            LOG.warning("Input backend '%s' is not supported, keypress disabled", backend_name)
            return

        backend = EvdevInputBackend(
            device_filters=self.config.input.devices,
            grab=self.config.input.grab,
        )
        try:
            count = backend.start(self._keypress_callback)
            self._input_backend = backend
            LOG.info("keypress input backend started: evdev devices=%s", count)
        except InputBackendError as exc:
            LOG.warning("keypress backend unavailable: %s", exc)
        except Exception:
            LOG.exception("failed to start keypress backend")

    def _get_scene_for_layout(self, layout: str) -> SceneConfig:
        return self.config.layouts.get(layout, self.config.layouts["default"])

    def _build_frame(
        self, scene: SceneConfig, rows: int, cols: int, now_s: float
    ) -> List[List[Tuple[int, int, int]]]:
        effective_scene = self._effective_scene(scene)
        frame = render_scene_frame(
            rows,
            cols,
            effect=effective_scene.effect,
            primary=effective_scene.primary,
            secondary=effective_scene.secondary,
            speed=effective_scene.speed,
            direction=effective_scene.direction,
            now_s=now_s - self._layout_since_monotonic,
        )
        if not self.config.engine.disable_effects:
            apply_fixed_keys(frame, self.config.fixed_keys)

        if self.config.keypress.enabled and not self.config.engine.disable_effects:
            points = self._snapshot_keypress_points()
            if points:
                apply_keypress_overlay(
                    frame,
                    points,
                    effect=self.config.keypress.effect,
                    color=self.config.keypress.color,
                    blend_mode=self.config.keypress.blend_mode,
                    duration_ms=self.config.keypress.duration_ms,
                    radius=self.config.keypress.radius,
                    now_s=now_s,
                )
        return frame

    def _apply_non_matrix_scene(self, scene: SceneConfig) -> int:
        if self.razer is None:
            return 0
        try:
            return self.razer.apply_non_matrix_scene(
                effect=scene.effect,
                primary=scene.primary,
                direction=scene.direction,
            )
        except Exception:
            LOG.exception("failed to apply non-matrix scene")
            return 0

    def _apply_keychron(self, layout: str) -> int:
        if self.via:
            return self.via.apply(self._get_scene_for_layout(layout).primary)
        if self.keychron:
            return self.keychron.apply(layout)
        return 0

    def _activate_layout(self, layout: str, now_s: float) -> int:
        self._last_layout = layout
        self._layout_since_monotonic = now_s
        keychron = self._apply_keychron(layout)
        scene = self._effective_scene(self._get_scene_for_layout(layout))
        non_matrix = self._apply_non_matrix_scene(scene)
        mouse_synced = self._apply_mouse_sync(scene.primary)
        self._matrix_force_render = True
        LOG.info(
            "layout=%s scene=%s primary=%s non_matrix_devices=%s mouse_synced=%s keychron=%s",
            layout,
            scene.effect,
            scene.primary,
            non_matrix,
            mouse_synced,
            keychron,
        )
        return keychron

    def _render_matrix_tick(self, now_s: float) -> int:
        if self.razer is None or not self.razer.has_matrix_devices or not self._last_layout:
            return 0

        scene = self._effective_scene(self._get_scene_for_layout(self._last_layout))
        points = (
            self._snapshot_keypress_points()
            if self.config.keypress.enabled and not self.config.engine.disable_effects
            else []
        )
        has_points = bool(points)
        scene_dynamic = self._scene_is_dynamic(scene)

        should_render = scene_dynamic or has_points or self._matrix_force_render or self._had_keypress_points
        if not should_render:
            return 0

        frame_cache: Dict[Tuple[int, int], List[List[Tuple[int, int, int]]]] = {}

        def frame_provider(rows: int, cols: int):
            key = (rows, cols)
            frame = frame_cache.get(key)
            if frame is None:
                frame = self._build_frame(scene, rows, cols, now_s)
                frame_cache[key] = frame
            return frame

        applied = self.razer.apply_matrix_frames(frame_provider)

        self._had_keypress_points = has_points
        if not scene_dynamic and not has_points:
            self._matrix_force_render = False
        return applied

    def _maybe_reload_config(self, now_s: float) -> None:
        if not self.config_path or not self.config.engine.reload_on_change:
            return

        mtime_ns = self._read_config_mtime_ns()
        if mtime_ns is None or mtime_ns == self._last_config_mtime_ns:
            return

        new_cfg = load_config(self.config_path)
        old_cfg = self.config
        backend_changed = old_cfg.backend != new_cfg.backend

        new_backend = self.backend
        if backend_changed:
            new_backend = LayoutBackend(new_cfg.backend)

        razer_toggled = old_cfg.devices.openrazer != new_cfg.devices.openrazer
        refresh_razer = razer_toggled or old_cfg.device_name_regex != new_cfg.device_name_regex
        new_razer = self._build_razer(new_cfg) if refresh_razer else self.razer
        new_keychron = self.keychron
        if old_cfg.devices.keychron_direct != new_cfg.devices.keychron_direct:
            new_keychron = self._build_keychron(new_cfg)
        new_via = self.via
        if old_cfg.devices.keychron_usb != new_cfg.devices.keychron_usb:
            new_via = ViaController() if new_cfg.devices.keychron_usb else None

        refresh_mouse = (
            old_cfg.engine.sync_mouse != new_cfg.engine.sync_mouse
            or refresh_razer
        )
        new_mouse_razer = self._mouse_razer
        new_mouse_warned = self._mouse_sync_no_device_warned
        if refresh_mouse:
            new_mouse_razer, new_mouse_warned = self._build_mouse_controller(new_cfg)

        watch_changed = backend_changed or old_cfg.devices.active != new_cfg.devices.active
        if watch_changed:
            self._stop_layout_event_watcher()
            self._last_layout = None
        if razer_toggled:
            self._stop_razer_device_watcher()
            self._openrazer_empty_since = self._openrazer_last_restart = None
            self._openrazer_recovery_pending = False
        if self.keychron and not new_keychron:
            self.keychron.restore()
        if self.via and not new_via:
            self.via.restore()

        # Commit atomically only after all critical components are ready.
        self.config = new_cfg
        self.backend = new_backend
        self.razer = new_razer
        self.keychron = new_keychron
        self.via = new_via
        if self.keychron:
            self.keychron.alternate_layout = new_cfg.devices.keychron_layout
        if refresh_mouse:
            self._mouse_razer = new_mouse_razer
            self._mouse_sync_no_device_warned = new_mouse_warned
        self._last_config_mtime_ns = mtime_ns

        if watch_changed and new_cfg.devices.active:
            self._start_layout_event_watcher()
        if razer_toggled and self.razer is not None:
            self._start_razer_device_watcher()

        self._start_input_backend_if_needed()
        self._matrix_force_render = True
        self._prune_keypress_points(now_s)

        if self._last_layout:
            self._apply_keychron(self._last_layout)
            scene = self._effective_scene(self._get_scene_for_layout(self._last_layout))
            self._apply_non_matrix_scene(scene)
            self._apply_mouse_sync(scene.primary)

        LOG.info("configuration reloaded: %s", self.config_path)

    def apply_layout_once(self) -> str:
        if not self.config.devices.active:
            raise RuntimeError("No daemon outputs enabled. Use --check-keychron for XKB.")
        layout = self.backend.current_layout()
        if not layout:
            raise RuntimeError("Current layout could not be determined")

        now_s = time.monotonic()
        keychron = self._activate_layout(layout, now_s)
        scene = self._effective_scene(self._get_scene_for_layout(layout))
        matrix = 0
        if self.razer is not None:
            matrix = self.razer.apply_matrix_frames(
                lambda rows, cols: self._build_frame(scene, rows, cols, now_s)
            )
        if (self.keychron or self.via) and not keychron:
            raise RuntimeError("Keychron unavailable. Check connection and device permissions.")
        LOG.info(
            "layout=%s scene=%s matrix_devices=%s",
            layout,
            scene.effect,
            matrix,
        )
        return layout

    def print_layout(self) -> str:
        layout = self.backend.current_layout()
        if not layout:
            raise RuntimeError("Current layout could not be determined")
        return layout

    def loop_forever(self) -> None:
        self._start_input_backend_if_needed()
        if self.config.devices.active:
            self._start_layout_event_watcher()
        if self.razer is not None:
            self._start_razer_device_watcher()
        next_layout_check = 0.0
        next_render = 0.0
        next_reload_check = 0.0
        next_device_check = 0.0

        try:
            while True:
                now_s = time.monotonic()
                try:
                    if now_s >= next_reload_check:
                        next_reload_check = now_s + 1.0
                        try:
                            self._maybe_reload_config(now_s)
                        except Exception:
                            LOG.exception("configuration reload failed, keeping previous outputs")
                    if not self.config.devices.active:
                        # Native XKB signalling needs no layout or device polling.
                        if not self.config.engine.reload_on_change:
                            return
                        self._wake.wait(1.0)
                        self._wake.clear()
                        continue

                    self._consume_layout_events(now_s)
                    if self.razer is not None:
                        self._consume_razer_device_events()

                    if now_s >= next_layout_check:
                        layout = self.backend.current_layout()
                        if layout and layout != self._last_layout:
                            self._activate_layout(layout, now_s)
                        next_layout_check = now_s + self._layout_poll_interval_s()

                    if self.razer is not None and now_s >= next_render:
                        self._prune_keypress_points(now_s)
                        self._render_matrix_tick(now_s)
                        tick_s = max(0.010, self.config.engine.tick_ms / 1000.0)
                        next_render = now_s + tick_s

                    if now_s >= next_device_check:
                        if self.razer is not None:
                            if not self._razer_device_events_running():
                                self._refresh_razer_devices(restart_input=True)
                            self._check_openrazer_health(now_s)
                        if (self.keychron or self.via) and self._last_layout:
                            # Reconnects and desktop LED updates can reset the bit.
                            self._apply_keychron(self._last_layout)
                        next_device_check = now_s + 1.0
                except Exception:
                    LOG.exception("iteration failed")
                    next_layout_check = now_s + 0.25
                    next_render = now_s + 0.10
                    next_reload_check = now_s + 1.0
                    next_device_check = now_s + 1.0

                sleep_until = min(
                    next_layout_check,
                    next_render if self.razer is not None else float("inf"),
                    next_reload_check,
                    next_device_check,
                )
                sleep_for = max(0.005, sleep_until - time.monotonic())
                self._wake.wait(sleep_for)
                self._wake.clear()
        finally:
            if self.via:
                self.via.restore()
            if self.keychron:
                self.keychron.restore()
            self._stop_razer_device_watcher()
            self._stop_layout_event_watcher()
            self._stop_input_backend()

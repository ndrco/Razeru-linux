from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from razer_layout_indicator.razer import RazerController, SelectedDevice


class _FakeLed:
    def __init__(self, ok: bool = True):
        self.ok = ok
        self.calls = []

    def static(self, r: int, g: int, b: int) -> bool:
        self.calls.append((r, g, b))
        return self.ok


class _FakeFX:
    def __init__(self, static_result: bool | None, misc: object | None = None):
        self._static_result = static_result
        self.misc = misc
        self.static_calls = []

    def static(self, r: int, g: int, b: int):
        self.static_calls.append((r, g, b))
        return self._static_result


class _FakeManager:
    def __init__(self, devices):
        self.devices = devices


class _FakeDBusDevices:
    def __init__(self, devices):
        self._devices = devices

    def getDevices(self):
        return self._devices


class _FakeMatrix:
    def __init__(self):
        self.reset_calls = 0
        self.values = {}

    def reset(self):
        self.reset_calls += 1

    def __setitem__(self, key, value):
        self.values[key] = value


class _FakeAdvanced:
    def __init__(self, fail_draw: bool = False):
        self.rows = 1
        self.cols = 1
        self.matrix = _FakeMatrix()
        self.fail_draw = fail_draw
        self.draw_calls = 0

    def draw(self):
        self.draw_calls += 1
        if self.fail_draw:
            raise RuntimeError("stale device handle")


class RazerMouseSyncTests(unittest.TestCase):
    @staticmethod
    def _new_controller(devices):
        controller = object.__new__(RazerController)
        controller._manager = _FakeManager(devices)
        controller._devices = []
        return controller

    @staticmethod
    def _matrix_device(name: str, serial: str, fail_draw: bool):
        advanced = _FakeAdvanced(fail_draw=fail_draw)
        fx = SimpleNamespace(advanced=advanced)
        dev = SimpleNamespace(type="keyboard", name=name, serial=serial, fx=fx)
        info = SelectedDevice(
            name=name,
            serial=serial,
            device_type="keyboard",
            supports_matrix=True,
            matrix_rows=1,
            matrix_cols=1,
            supports_static=False,
            supports_wave=False,
            supports_spectrum=False,
            supports_breath_single=False,
            supports_reactive=False,
            supports_ripple=False,
            device=dev,
        )
        return info, advanced

    def test_apply_mouse_static_uses_misc_leds_when_global_static_returns_false(self):
        logo = _FakeLed(ok=True)
        scroll = _FakeLed(ok=True)
        misc = SimpleNamespace(
            logo=logo,
            scroll_wheel=scroll,
            left=None,
            right=None,
            backlight=None,
            charging=None,
            fast_charging=None,
            fully_charged=None,
        )
        mouse = SimpleNamespace(type="mouse", name="Mouse", serial="M1", fx=_FakeFX(False, misc))
        controller = self._new_controller([mouse])

        applied = controller.apply_mouse_static((12, 34, 56), include_unfiltered=True)

        self.assertEqual(applied, 1)
        self.assertEqual(logo.calls, [(12, 34, 56)])
        self.assertEqual(scroll.calls, [(12, 34, 56)])

    def test_apply_mouse_static_ignores_non_mouse_devices(self):
        keyboard = SimpleNamespace(
            type="keyboard",
            name="Keyboard",
            serial="K1",
            fx=_FakeFX(True, None),
        )
        controller = self._new_controller([keyboard])

        applied = controller.apply_mouse_static((1, 2, 3), include_unfiltered=True)

        self.assertEqual(applied, 0)
        self.assertEqual(keyboard.fx.static_calls, [])

    def test_daemon_device_count_uses_unfiltered_openrazer_list(self):
        controller = self._new_controller([])
        controller._manager._dbus_devices = _FakeDBusDevices(["K1", "M1"])

        self.assertEqual(controller.daemon_device_count(), 2)

    def test_apply_matrix_frames_reconnects_after_total_failure(self):
        stale_info, stale_advanced = self._matrix_device("Keyboard", "OLD", fail_draw=True)
        fresh_info, fresh_advanced = self._matrix_device("Keyboard", "NEW", fail_draw=False)
        controller = self._new_controller([stale_info.device])
        controller._devices = [stale_info]

        controller._create_manager = lambda: _FakeManager([fresh_info.device])  # type: ignore[attr-defined]
        controller._select_devices = (  # type: ignore[attr-defined]
            lambda _devices: [fresh_info]
        )

        applied = controller.apply_matrix_frames(lambda _rows, _cols: [[(12, 34, 56)]])

        self.assertEqual(applied, 1)
        self.assertEqual(stale_advanced.draw_calls, 1)
        self.assertEqual(fresh_advanced.draw_calls, 1)
        self.assertEqual(controller._devices[0].serial, "NEW")

    def test_apply_matrix_frames_refreshes_when_selected_devices_are_temporarily_empty(self):
        fresh_info, fresh_advanced = self._matrix_device("Keyboard", "NEW", fail_draw=False)
        controller = self._new_controller([])
        controller._devices = []

        controller._create_manager = lambda: _FakeManager([fresh_info.device])  # type: ignore[attr-defined]
        controller._select_devices = (  # type: ignore[attr-defined]
            lambda _devices: [fresh_info]
        )

        with patch("razer_layout_indicator.razer.time.monotonic", return_value=10.0):
            applied = controller.apply_matrix_frames(lambda _rows, _cols: [[(12, 34, 56)]])

        self.assertEqual(applied, 1)
        self.assertEqual(fresh_advanced.draw_calls, 1)
        self.assertEqual(controller._devices[0].serial, "NEW")


if __name__ == "__main__":
    unittest.main()

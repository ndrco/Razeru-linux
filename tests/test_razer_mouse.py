from __future__ import annotations

from types import SimpleNamespace
import unittest

from razer_layout_indicator.razer import RazerController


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


class RazerMouseSyncTests(unittest.TestCase):
    @staticmethod
    def _new_controller(devices):
        controller = object.__new__(RazerController)
        controller._manager = _FakeManager(devices)
        controller._devices = []
        return controller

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


if __name__ == "__main__":
    unittest.main()

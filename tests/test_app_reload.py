from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from razer_layout_indicator.app import App
from razer_layout_indicator.config import AppConfig


class AppReloadTests(unittest.TestCase):
    @staticmethod
    def _cfg(regex: str | None) -> AppConfig:
        cfg = AppConfig()
        cfg.engine.reload_on_change = True
        cfg.device_name_regex = regex
        return cfg

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    @patch("razer_layout_indicator.app.load_config")
    def test_reload_is_transactional_on_controller_error(
        self,
        load_config_mock,
        razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        old_cfg = self._cfg("old")
        new_cfg = deepcopy(old_cfg)
        new_cfg.device_name_regex = "new"
        load_config_mock.return_value = new_cfg

        old_razer = object()
        razer_cls_mock.side_effect = [old_razer, RuntimeError("boom")]

        app = App(old_cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._read_config_mtime_ns = lambda: 2  # type: ignore[method-assign]
        app._last_config_mtime_ns = 1

        with self.assertRaises(RuntimeError):
            app._maybe_reload_config(now_s=0.0)

        self.assertEqual(app.config.device_name_regex, "old")
        self.assertIs(app.razer, old_razer)
        self.assertEqual(app._last_config_mtime_ns, 1)

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    @patch("razer_layout_indicator.app.load_config")
    def test_reload_commits_on_success(
        self,
        load_config_mock,
        razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        old_cfg = self._cfg("old")
        new_cfg = deepcopy(old_cfg)
        new_cfg.device_name_regex = "new"
        load_config_mock.return_value = new_cfg

        old_razer = object()
        new_razer = object()
        razer_cls_mock.side_effect = [old_razer, new_razer]

        app = App(old_cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._read_config_mtime_ns = lambda: 2  # type: ignore[method-assign]
        app._last_config_mtime_ns = 1

        app._maybe_reload_config(now_s=0.0)

        self.assertEqual(app.config.device_name_regex, "new")
        self.assertIs(app.razer, new_razer)
        self.assertEqual(app._last_config_mtime_ns, 2)

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    def test_consume_layout_events_applies_without_poll_wait(
        self,
        _razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        cfg = self._cfg("old")
        app = App(cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._activate_layout = Mock()

        now_s = 12.5
        app._layout_event_callback("ru")
        consumed = app._consume_layout_events(now_s)

        self.assertTrue(consumed)
        app._activate_layout.assert_called_once_with("ru", now_s)

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    def test_layout_poll_interval_uses_fallback_when_watcher_active(
        self,
        _razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        cfg = self._cfg("old")
        cfg.poll_interval = 0.35
        app = App(cfg, config_path=Path("/tmp/razeru-test-config.toml"))

        app._layout_event_watcher_active = False
        self.assertEqual(app._layout_poll_interval_s(), 0.35)

        app.backend.layout_events_running.return_value = True
        app._layout_event_watcher_active = True
        self.assertEqual(app._layout_poll_interval_s(), 1.0)

        app.backend.layout_events_running.return_value = False
        app._layout_event_watcher_active = True
        with patch("razer_layout_indicator.app.LOG.warning"):
            self.assertEqual(app._layout_poll_interval_s(), 0.35)
        self.assertFalse(app._layout_event_watcher_active)

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    def test_device_added_refreshes_handles_and_reapplies_static_scene(
        self,
        razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        cfg = self._cfg("old")
        controller = razer_cls_mock.return_value
        controller.refresh_devices.return_value = True
        app = App(cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._last_layout = "us"
        app._matrix_force_render = False
        app._apply_non_matrix_scene = Mock()
        app._apply_mouse_sync = Mock()
        app._start_input_backend_if_needed = Mock()

        app._razer_device_event_callback("added")
        refreshed = app._consume_razer_device_events()

        self.assertTrue(refreshed)
        controller.refresh_devices.assert_called_once_with()
        app._start_input_backend_if_needed.assert_called_once_with()
        app._apply_non_matrix_scene.assert_called_once()
        app._apply_mouse_sync.assert_called_once_with((0, 255, 0))
        self.assertTrue(app._matrix_force_render)

    def test_detects_devices_bound_to_razer_kernel_drivers(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            keyboard_driver = root / "razerkbd"
            mouse_driver = root / "razermouse"
            keyboard_driver.mkdir()
            mouse_driver.mkdir()

            self.assertFalse(
                App._razer_driver_devices_present((keyboard_driver, mouse_driver))
            )
            (keyboard_driver / "0003:1532:026B.0001").mkdir()
            self.assertTrue(
                App._razer_driver_devices_present((keyboard_driver, mouse_driver))
            )

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    def test_restarts_stalled_openrazer_after_grace_period(
        self,
        razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        cfg = self._cfg("old")
        controller = razer_cls_mock.return_value
        controller.daemon_device_count.return_value = 0
        app = App(cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._razer_driver_devices_present = Mock(return_value=True)
        app._restart_openrazer_daemon = Mock(return_value=True)
        app._start_razer_device_watcher = Mock()
        app._refresh_razer_devices = Mock()

        self.assertFalse(app._check_openrazer_health(10.0))
        self.assertFalse(app._check_openrazer_health(14.9))
        self.assertTrue(app._check_openrazer_health(15.0))

        app._restart_openrazer_daemon.assert_called_once_with()
        app._start_razer_device_watcher.assert_called_once_with()
        app._refresh_razer_devices.assert_not_called()

        # The cooldown prevents a restart loop if OpenRazer is still empty.
        self.assertFalse(app._check_openrazer_health(20.0))
        app._restart_openrazer_daemon.assert_called_once_with()

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    def test_refreshes_devices_when_openrazer_list_recovers(
        self,
        razer_cls_mock,
        _layout_backend_cls_mock,
    ):
        cfg = self._cfg("old")
        controller = razer_cls_mock.return_value
        controller.daemon_device_count.return_value = 2
        app = App(cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._razer_driver_devices_present = Mock(return_value=True)
        app._refresh_razer_devices = Mock()
        app._openrazer_empty_since = 10.0
        app._openrazer_recovery_pending = True

        self.assertFalse(app._check_openrazer_health(12.0))

        app._refresh_razer_devices.assert_called_once_with(restart_input=True)
        self.assertIsNone(app._openrazer_empty_since)
        self.assertFalse(app._openrazer_recovery_pending)

    @patch("razer_layout_indicator.app.LayoutBackend")
    @patch("razer_layout_indicator.razer.RazerController")
    @patch("razer_layout_indicator.app.load_config")
    def test_reload_restarts_layout_watcher_when_backend_changes(
        self,
        load_config_mock,
        razer_cls_mock,
        layout_backend_cls_mock,
    ):
        old_cfg = self._cfg("old")
        new_cfg = deepcopy(old_cfg)
        new_cfg.backend = "gnome"
        load_config_mock.return_value = new_cfg

        old_backend = Mock()
        new_backend = Mock()
        layout_backend_cls_mock.side_effect = [old_backend, new_backend]

        razer_cls_mock.return_value = object()
        app = App(old_cfg, config_path=Path("/tmp/razeru-test-config.toml"))
        app._read_config_mtime_ns = lambda: 2  # type: ignore[method-assign]
        app._last_config_mtime_ns = 1
        app._start_layout_event_watcher = Mock()

        app._maybe_reload_config(now_s=0.0)

        old_backend.stop_layout_events.assert_called_once()
        app._start_layout_event_watcher.assert_called_once()
        self.assertIs(app.backend, new_backend)


if __name__ == "__main__":
    unittest.main()

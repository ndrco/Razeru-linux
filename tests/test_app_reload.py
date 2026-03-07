from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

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
    @patch("razer_layout_indicator.app.RazerController")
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
    @patch("razer_layout_indicator.app.RazerController")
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


if __name__ == "__main__":
    unittest.main()

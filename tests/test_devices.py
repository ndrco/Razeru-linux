from __future__ import annotations

from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from razer_layout_indicator import cli, desktop
from razer_layout_indicator.app import App
from razer_layout_indicator.config import AppConfig, load_config, save_config
from razer_layout_indicator.keychron import KeychronController, ScrollLed, find_leds


class DevicesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "config.toml"

    def test_device_defaults_and_round_trip(self):
        self.config.write_text("config_version = 2\n")
        cfg = load_config(self.config)
        self.assertTrue(cfg.devices.openrazer)
        self.assertFalse(cfg.devices.keychron_direct)
        cfg.devices.openrazer = False
        cfg.devices.keychron_direct = True
        cfg.devices.keychron_layout = "de"
        save_config(cfg, self.config)
        self.assertEqual(load_config(self.config).devices, cfg.devices)
        self.config.write_text('[devices]\nopenrazer = "false"')
        with self.assertRaises(ValueError):
            load_config(self.config)

    def test_disabled_startup_does_not_import_razer_or_open_inputs(self):
        cfg = AppConfig()
        cfg.devices.openrazer = False
        cfg.engine.sync_mouse = cfg.input.enabled = cfg.keypress.enabled = True
        cfg.engine.reload_on_change = False
        cfg.device_name_regex = "["  # even the optional Razer regex must not be used
        save_config(cfg, self.config)
        code = """
import sys
from pathlib import Path
from razer_layout_indicator.app import App
from razer_layout_indicator.config import load_config
a = App(load_config(Path(sys.argv[1])))
a.loop_forever()
assert a.razer is None and a._mouse_razer is None and a._input_backend is None
assert a._razer_device_watcher is None
assert 'razer_layout_indicator.razer' not in sys.modules
assert 'openrazer' not in sys.modules
"""
        subprocess.run([sys.executable, "-c", code, str(self.config)], check=True, timeout=5)

    @patch("razer_layout_indicator.razer.RazerDeviceWatcher")
    @patch("razer_layout_indicator.razer.RazerController")
    @patch("razer_layout_indicator.app.LayoutBackend")
    def test_toggle_on_off_avoids_mouse_evdev_and_health_checks(self, backend, controller, watcher):
        cfg = AppConfig()
        cfg.engine.sync_mouse = cfg.input.enabled = cfg.keypress.enabled = True
        cfg.devices.openrazer = False
        save_config(cfg, self.config)
        app = App(cfg, self.config)
        controller.assert_not_called()
        watcher.assert_not_called()
        enabled = deepcopy(cfg)
        enabled.devices.openrazer = True
        with patch("razer_layout_indicator.app.EvdevInputBackend") as evdev:
            for current in (enabled, cfg):
                save_config(current, self.config)
                app._last_config_mtime_ns = -1
                app._maybe_reload_config(5.0)
                if current is enabled:
                    app._razer_device_event_callback("added")
                    app._openrazer_recovery_pending = True
            evdev.assert_called_once()
            evdev.return_value.stop.assert_called_once()
        watcher.return_value.start.assert_called_once()
        watcher.return_value.stop.assert_called_once()
        self.assertEqual(controller.call_count, 2)
        self.assertIsNone(app.razer)
        self.assertIsNone(app._mouse_razer)
        self.assertFalse(app._openrazer_recovery_pending)
        self.assertFalse(app._consume_razer_device_events())
        with patch.object(app, "_razer_driver_devices_present") as probe:
            self.assertFalse(app._check_openrazer_health(42.0))
            probe.assert_not_called()
        backend.return_value.start_layout_events.assert_called_once()

    def make_led(self, hid: str, model="Keychron K1 Version 6", name="scrolllock") -> Path:
        device = self.root / hid
        path = device / "input/input47" / f"input47::{name}" / "brightness"
        path.parent.mkdir(parents=True)
        path.write_text("0\n")
        (device / "uevent").write_text(f"HID_NAME={model}\n")
        return path

    def test_exact_model_bus_and_led_selection(self):
        bt = self.make_led("0005:3434:0D10.001D")
        usb = self.make_led("0003:3434:0D10.0003", "Keychron Keychron K1 Version 6")
        self.make_led("0005:3434:0D10.001D", name="capslock")
        self.make_led("0003:3434:0D10.0004", "Other keyboard")
        self.make_led("0003:1532:026B.0005")
        self.make_led("0005:3434:0D11.0006")
        self.assertEqual(find_leds(self.root), [ScrollLed("USB", usb), ScrollLed("Bluetooth", bt)])

    def test_layout_changes_no_duplicate_writes_reconnect_and_restore(self):
        led = Mock(spec=ScrollLed)
        led.read.side_effect = [False, True, False, True]
        ctl = KeychronController("ru")
        with patch("razer_layout_indicator.keychron.find_leds", return_value=[led]) as find:
            self.assertEqual(ctl.apply("ru"), 1)
            ctl.apply("ru")
            led.write.assert_called_once_with(True)
            find.return_value = []
            self.assertEqual(ctl.apply("us"), 0)
            find.return_value = [led]
            ctl.apply("ru")
            ctl.restore()
        self.assertEqual(led.write.call_args_list, [call(True), call(True), call(False)])

    def test_keychron_only_cli(self):
        cfg = AppConfig()
        cfg.devices.openrazer = False
        cfg.devices.keychron_direct = True
        save_config(cfg, self.config)
        path = self.make_led("0005:3434:0D10.001D")
        with patch("razer_layout_indicator.keychron.find_leds", return_value=find_leds(self.root)), \
             patch.object(cli, "find_leds", return_value=find_leds(self.root)), \
             patch.object(cli, "find_via", return_value=[]), \
             patch("razer_layout_indicator.app.LayoutBackend") as backend, \
             patch("razer_layout_indicator.razer.RazerController") as controller:
            backend.return_value.current_layout.return_value = "ru"
            args = ["--config", str(self.config)]
            self.assertEqual(cli.main(args + ["--once"]), 0)
            self.assertEqual(path.read_text().strip(), "1")
            for flag in ("--list-devices", "--dump-capabilities"):
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(cli.main(args + [flag]), 0)
                self.assertIn("Keychron K1 Version 6 (Bluetooth)", output.getvalue())
            backend.return_value.current_layout.return_value = "us"
            with patch.object(ScrollLed, "write", side_effect=PermissionError), redirect_stderr(StringIO()):
                self.assertEqual(cli.main(args + ["--once"]), 1)
            controller.assert_not_called()

    def test_diagnostic_skips_config_and_openrazer(self):
        with patch.object(cli, "load_config") as load, patch.object(cli, "find_leds", return_value=[]), \
             redirect_stderr(StringIO()):
            self.assertEqual(cli.main(["--check-keychron"]), 1)
            load.assert_not_called()

    @patch.dict(os.environ, {"XKB_DEFAULT_OPTIONS": "grp:ctrl_shift_toggle"})
    def test_kde_preserves_inherited_options_and_subsequent_edits(self):
        backup = self.root / "backup.json"
        values = {}

        def write(key, value, **_kwargs):
            if value is None:
                values.pop(key, None)
            else:
                values[key] = value

        with patch.object(desktop, "_read_layout", values.get), patch.object(desktop, "_write_layout", write):
            desktop._update_kde_options(True, backup)
            desktop._update_kde_options(True, backup)
            self.assertEqual(values["Options"], "grp:ctrl_shift_toggle,grp_led:scroll")
            desktop._update_kde_options(False, backup)
            self.assertEqual(values, {})
            desktop._update_kde_options(True, backup)
            values["Options"] += ",compose:ralt"
            desktop._update_kde_options(False, backup)
            self.assertEqual(values["Options"], "grp:ctrl_shift_toggle,compose:ralt")

    @patch.object(desktop, "_run")
    def test_service_changes_are_user_scoped(self, run):
        desktop.switch_openrazer_service(False)
        desktop.switch_openrazer_service(True)
        self.assertEqual(run.call_args_list, [
            call("systemctl", "--user", "mask", "--now", "openrazer-daemon.service"),
            call("systemctl", "--user", "unmask", "openrazer-daemon.service"),
            call("systemctl", "--user", "start", "openrazer-daemon.service"),
        ])


if __name__ == "__main__":
    unittest.main()

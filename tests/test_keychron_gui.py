"""Exercise the actual GTK callbacks with a temporary config and no USB writes."""

from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from razer_layout_indicator.config import AppConfig, KeychronTimers, load_config, save_config
from razer_layout_indicator.keychron_profile import encode_profile


class ProfileGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from razer_layout_indicator import gui
            from gi.repository import Gio
        except (ImportError, ValueError) as exc:
            raise unittest.SkipTest(f"GTK 4 unavailable: {exc}") from exc
        if gui.Gdk.Display.get_default() is None:
            raise unittest.SkipTest("No graphical display")
        cls.gui = gui
        cls.app = gui.Gtk.Application(
            application_id="org.razeru.ProfileTests", flags=Gio.ApplicationFlags.NON_UNIQUE
        )
        cls.app.register(None)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "config.toml"
        save_config(AppConfig(), self.path)
        self.window = self.gui.MainWindow(self.app, self.path)
        self.addCleanup(self.window.destroy)
        self.warn = self.enterContext(patch.object(self.window, "_warn"))

    def apply(self):
        self.window._on_apply_clicked(None)
        return self.wait_for_result()

    def wait_for_result(self):
        deadline = time.monotonic() + 3
        context = self.gui.GLib.MainContext.default()
        while not self.window.button_row.get_sensitive():
            self.assertLess(time.monotonic(), deadline)
            context.iteration(False)
            time.sleep(0.001)
        return self.window.status_label.get_text()

    def test_only_opted_in_apply_touches_profile_and_preserves_both_scenes(self):
        w = self.window
        with patch.object(self.gui, "request_via_access") as access, \
                patch.object(self.gui, "upload_profile", return_value=True) as upload:
            self.apply()
            w.openrazer_check.set_active(False)
            w.profile_check.set_active(True)
            self.assertFalse(w.usb_check.get_sensitive())
            self.assertTrue(w.keypress_enabled_check.get_sensitive())
            w.layout_combo.set_active(1)  # ru
            w.scene_speed_spin.set_value(0.65)
            w.layout_combo.set_active(2)  # us
            w.scene_speed_spin.set_value(0.8)
            w.primary_combo.set_selected(1)    # ru
            w.alternate_combo.set_selected(2)  # us
            w._on_save_clicked(None)
            access.assert_not_called()
            upload.assert_not_called()
            self.assertIn("проверен", self.apply())
            cfg = load_config(self.path)
            self.assertEqual(cfg.layouts["ru"].speed, 0.65)
            self.assertEqual(cfg.layouts["us"].speed, 0.8)
            self.assertEqual(cfg.devices.keychron_primary, "ru")
            self.assertFalse(cfg.devices.active)
            access.assert_called_once_with()
            upload.assert_called_once_with(encode_profile(cfg), None)
            w.scene_speed_spin.set_value(3)
            w._on_reload_clicked(None)
            self.assertEqual(w.config.layouts["us"].speed, 0.8)

    def test_no_cable_keeps_local_changes(self):
        self.window.profile_check.set_active(True)
        with patch("razer_layout_indicator.desktop.find_via", return_value=[]), \
                patch.object(self.gui, "upload_profile") as upload:
            message = self.apply()
            self.assertIn("Cable", message)
            self.assertIn("сохранены на ПК", message)
            self.assertTrue(load_config(self.path).devices.keychron_profile)
            upload.assert_not_called()
            self.warn.assert_called_once()
            title, detail = self.warn.call_args.args
            self.assertIn("Keychron K1 V6", title)
            for text in ("недоступна по USB", "сохранены на ПК", "Cable", "Apply"):
                self.assertIn(text, detail)

    def test_scrolling_over_closed_selectors_does_not_change_the_layout_pair(self):
        w = self.window
        w.profile_check.set_active(True)
        for selector in (w.primary_combo, w.alternate_combo):
            for controller in selector.observe_controllers():
                if isinstance(controller, self.gui.Gtk.EventControllerScroll):
                    controller.emit("scroll", 0.0, 1.0)
        w._on_save_clicked(None)
        w._on_reload_clicked(None)
        devices = w._collect_ui_to_config().devices
        self.assertEqual((devices.keychron_primary, devices.keychron_alternate), ("us", "ru"))
        self.warn.assert_not_called()

    def test_duplicate_layout_needs_confirmation_before_save_or_upload(self):
        w = self.window
        w.profile_check.set_active(True)
        w.alternate_combo.set_selected(w.primary_combo.get_selected())
        before = self.path.read_bytes()
        with patch.object(self.gui, "request_via_access") as access, \
                patch.object(self.gui, "upload_profile", return_value=True) as upload:
            self.apply()
            self.warn.assert_called_once()
            self.assertIn("цвет останется прежним", self.warn.call_args.args[0])
            self.assertIn("«us»", self.warn.call_args.args[1])
            access.assert_not_called()
            upload.assert_not_called()
            self.assertEqual(self.path.read_bytes(), before)
            self.warn.call_args.kwargs["proceed"]()
            self.wait_for_result()
            upload.assert_called_once()
            self.assertEqual(load_config(self.path).devices.keychron_alternate, "us")

    def test_timers_only_disconnect_during_transfer_shows_warning(self):
        self.window.timers_check.set_active(True)
        with patch.object(self.gui, "request_via_access"), \
                patch.object(self.gui, "upload_profile", side_effect=OSError("Кабель отключён")):
            self.apply()
        self.warn.assert_called_once()
        self.assertIn("Кабель отключён", self.warn.call_args.args[1])
        self.assertIn("сохранены на ПК", self.warn.call_args.args[1])
        self.assertTrue(self.window.notebook.get_sensitive())

    def test_missing_keyboard_in_stock_and_direct_modes(self):
        w = self.window
        with patch.object(self.gui, "find_via", return_value=[]), \
                patch.object(self.gui, "find_leds", return_value=[]):
            for control in (w.usb_check, w.direct_check):
                control.set_active(True)
                self.apply()
                self.warn.assert_called_once()
                self.assertIn("недоступна", self.warn.call_args.args[0])
                self.warn.reset_mock()
                control.set_active(False)
            self.apply()
            self.warn.assert_not_called()

    def test_read_short_sleep_does_not_opt_in_or_block_lighting(self):
        w = self.window
        w.profile_check.set_active(True)
        before = self.path.read_bytes()
        with patch.object(self.gui, "request_via_access"), \
                patch.object(self.gui, "read_timers", return_value=KeychronTimers(12, 30)), \
                patch.object(self.gui, "upload_profile", return_value=False) as upload:
            w.read_timers_btn.emit("clicked")
            self.assertIn("30 с", self.wait_for_result())
            self.assertEqual(self.path.read_bytes(), before)
            self.assertFalse(w.timers_check.get_active())
            self.assertEqual(w.backlight_spin.get_value_as_int(), 12)
            self.assertEqual(w.sleep_spin.get_value_as_int(), 30)
            upload.assert_not_called()
            self.apply()
            upload.assert_called_once_with(encode_profile(load_config(self.path)), None)
            w.timers_check.set_active(True)
            self.assertIn("60", self.apply())
            self.assertEqual(upload.call_count, 1)
            w.sleep_spin.set_value(120)
            self.assertIn("120 с", self.apply())
            upload.assert_called_with(encode_profile(load_config(self.path)), KeychronTimers(12, 120))

    def test_timers_only_save_apply_and_disable(self):
        w = self.window
        w.openrazer_check.set_active(False)
        self.assertFalse(w.backlight_spin.get_sensitive())
        w.timers_check.set_active(True)
        self.assertFalse(w.usb_check.get_sensitive())
        self.assertTrue(w.sleep_spin.get_sensitive())
        w.backlight_spin.set_value(120)
        w.sleep_spin.set_value(900)
        with patch.object(self.gui, "request_via_access") as access, \
                patch.object(self.gui, "upload_profile", return_value=True) as upload:
            w._on_save_clicked(None)
            cfg = load_config(self.path)
            self.assertFalse(cfg.devices.active)
            self.assertEqual(cfg.devices.keychron_timers, KeychronTimers(120, 900))
            access.assert_not_called()
            upload.assert_not_called()
            w.sleep_spin.set_value(200)
            w._on_reload_clicked(None)
            self.assertEqual(w.sleep_spin.get_value_as_int(), 900)
            self.assertIn("900 с", self.apply())
            upload.assert_called_once_with(None, KeychronTimers(120, 900))
            w.timers_check.set_active(False)
            self.apply()
            self.assertIsNone(load_config(self.path).devices.keychron_timers)
            access.assert_called_once()
            upload.assert_called_once()

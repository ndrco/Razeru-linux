from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from razer_layout_indicator.config import AppConfig, load_config, save_config


class ConfigTests(unittest.TestCase):
    def test_migrates_legacy_layout_colors_to_static_scenes(self):
        text = '''
poll_interval = 0.20
backend = "auto"

[layouts]
us = [0, 255, 0]
ru = [255, 0, 0]
default = [64, 64, 255]
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "config.toml"
            path.write_text(text, encoding="utf-8")
            cfg = load_config(path)

        self.assertEqual(cfg.layouts["us"].effect, "static")
        self.assertEqual(cfg.layouts["us"].primary, (0, 255, 0))
        self.assertEqual(cfg.layouts["ru"].primary, (255, 0, 0))
        self.assertEqual(cfg.layouts["default"].primary, (64, 64, 255))

    def test_parses_v2_sections_and_fixed_keys(self):
        text = '''
config_version = 2
poll_interval = 0.10
backend = "gnome"
device_name_regex = "(?i)Huntsman"

[engine]
tick_ms = 25
reload_on_change = false
disable_effects = true
sync_mouse = true

[input]
enabled = true
backend = "evdev"
grab = true
devices = ["event-kbd", "Razer"]

[keypress]
enabled = true
effect = "reactive"
blend_mode = "replace"
color = [200, 120, 40]
duration_ms = 333
radius = 5.5

[layouts.us.scene]
effect = "gradient_shift"
primary = [0, 255, 0]
secondary = [0, 20, 0]
speed = 1.2
direction = "right_to_left"

[fixed_keys]
R3C0 = [255, 255, 255]
"5,15" = [255, 120, 0]
'''
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "config.toml"
            path.write_text(text, encoding="utf-8")
            cfg = load_config(path)

        self.assertEqual(cfg.poll_interval, 0.10)
        self.assertEqual(cfg.backend, "gnome")
        self.assertEqual(cfg.engine.tick_ms, 25)
        self.assertFalse(cfg.engine.reload_on_change)
        self.assertTrue(cfg.engine.disable_effects)
        self.assertTrue(cfg.engine.sync_mouse)

        self.assertTrue(cfg.input.enabled)
        self.assertEqual(cfg.input.backend, "evdev")
        self.assertTrue(cfg.input.grab)
        self.assertEqual(cfg.input.devices, ["event-kbd", "Razer"])

        self.assertTrue(cfg.keypress.enabled)
        self.assertEqual(cfg.keypress.effect, "reactive")
        self.assertEqual(cfg.keypress.blend_mode, "replace")
        self.assertEqual(cfg.keypress.color, (200, 120, 40))
        self.assertEqual(cfg.keypress.duration_ms, 333)
        self.assertAlmostEqual(cfg.keypress.radius, 5.5)

        us = cfg.layouts["us"]
        self.assertEqual(us.effect, "gradient_shift")
        self.assertEqual(us.direction, "right_to_left")
        self.assertEqual(us.secondary, (0, 20, 0))

        self.assertEqual(cfg.fixed_keys[(3, 0)], (255, 255, 255))
        self.assertEqual(cfg.fixed_keys[(5, 15)], (255, 120, 0))

    def test_save_and_load_roundtrip(self):
        cfg = AppConfig()
        cfg.poll_interval = 0.30
        cfg.engine.tick_ms = 40
        cfg.engine.disable_effects = True
        cfg.engine.sync_mouse = True
        cfg.input.enabled = True
        cfg.input.devices = ["event-kbd"]
        cfg.keypress.enabled = True
        cfg.keypress.effect = "ripple"
        cfg.keypress.blend_mode = "replace"
        cfg.keypress.color = (9, 8, 7)
        cfg.fixed_keys[(4, 16)] = (255, 255, 255)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "config.toml"
            save_config(cfg, path)
            loaded = load_config(path)

        self.assertEqual(loaded.poll_interval, 0.30)
        self.assertEqual(loaded.engine.tick_ms, 40)
        self.assertTrue(loaded.engine.disable_effects)
        self.assertTrue(loaded.engine.sync_mouse)
        self.assertTrue(loaded.input.enabled)
        self.assertEqual(loaded.input.devices, ["event-kbd"])
        self.assertTrue(loaded.keypress.enabled)
        self.assertEqual(loaded.keypress.effect, "ripple")
        self.assertEqual(loaded.keypress.blend_mode, "replace")
        self.assertEqual(loaded.keypress.color, (9, 8, 7))
        self.assertEqual(loaded.fixed_keys[(4, 16)], (255, 255, 255))


if __name__ == "__main__":
    unittest.main()

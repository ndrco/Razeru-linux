import ctypes
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from razer_layout_indicator import keychron_profile as k1
from razer_layout_indicator.config import AppConfig, SceneConfig, load_config, save_config
from razer_layout_indicator.effects import render_scene_frame

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "firmware" / "keychron-k1-v6" / "razeru"


class ProfileTests(unittest.TestCase):
    def test_roundtrip_without_daemon(self):
        cfg = AppConfig()
        cfg.devices.openrazer = False
        cfg.devices.keychron_profile = True
        cfg.devices.keychron_primary = "ru"
        cfg.devices.keychron_alternate = "us"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            save_config(cfg, path)
            reloaded = load_config(path)
            self.assertEqual(cfg.devices, reloaded.devices)
            self.assertFalse(reloaded.devices.active)
            cfg.devices.keychron_usb = True
            save_config(cfg, path)
            with self.assertRaises(ValueError):
                load_config(path)

    def test_no_writes_without_firmware_signature(self):
        version = bytes([1, 0, 12])
        for info in (bytes(32), OSError("VIA unhandled")):
            with patch.object(k1, "_exchange", side_effect=[version, info]) as exchange:
                with self.assertRaises(OSError):
                    k1.transfer_profile(None, bytes(k1.SIZE))
                self.assertEqual([c.args[1] for c in exchange.call_args_list], [1, k1.GET])

    def test_require_exactly_one_usb_device(self):
        for devices in ([], [Path("one"), Path("two")]):
            with patch.object(k1, "find_via", return_value=devices), patch.object(k1.ViaController, "_open") as op:
                with self.assertRaises(OSError):
                    k1.upload_profile(bytes(k1.SIZE))
                op.assert_not_called()


@unittest.skipUnless(shutil.which("cc"), "Native K1 firmware tests need a C compiler")
class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        # Supply QMK's header paths without requiring a second QMK checkout.
        for stub in ("keychron/keymap.c", "lib/lib8tion/lib8tion.h", "transport.h", "wireless.h"):
            file = root / stub
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        (root / "eeprom.h").write_text(
            '#include "config.h"\n#include <stddef.h>\n'
            'void eeprom_read_block(void *, const void *, size_t);\n'
            'void eeprom_write_block(const void *, void *, size_t);\n'
        )
        (root / "razeru").mkdir()
        shutil.copy(FIRMWARE / "keymap.c", root / "razeru")
        lib = root / "sim.so"
        subprocess.run([
            "cc", "-std=c11", "-Wall", "-Werror", "-fPIC", "-shared", "-o", str(lib),
            "-DEXTERNAL_EEPROM_BYTE_COUNT=3072", "-DEXTERNAL_EEPROM_PAGE_SIZE=32",
            "-I", str(root), "-I", str(root / "razeru"), "-I", str(FIRMWARE),
            str(ROOT / "tests/firmware/k1_sim.c"), str(FIRMWARE / "profile.c"), "-lm",
        ], check=True)
        cls.sim = ctypes.CDLL(str(lib))
        for row in range(6):
            for col in range(17):
                pos = (row, col)
                cls.sim.set_led(row, col, k1.POSITIONS.index(pos) if pos in k1.POSITIONS else 255)

    def setUp(self):
        self.sim.reset_sim()
        self.cfg = AppConfig()
        self.cfg.layouts["us"] = SceneConfig(primary=(50, 0, 0))
        self.cfg.layouts["ru"] = SceneConfig(primary=(0, 0, 100))
        self.commands = []

    def write(self, packet):
        self.assertEqual(len(packet), 33)
        self.assertEqual(packet[0], 0)
        self.commands.append(packet[1])
        reply = bytearray(packet[1:])
        if reply[0] == 1:
            reply[2] = 12
        else:
            self.sim.via_custom_value_command_kb((ctypes.c_ubyte * 32).from_buffer(reply), 32)
        self.reply = bytes(reply)
        return len(packet)

    def read(self, size):
        return self.reply[:size]

    def apply(self):
        with patch("razer_layout_indicator.keychron_usb.select.select", return_value=([1], [], [])):
            return k1.transfer_profile(self, k1.encode_profile(self.cfg))

    def frame(self, t=0):
        colors = ctypes.create_string_buffer(87 * 3)
        self.sim.render(t, colors)
        return {pos: tuple(colors.raw[i*3:i*3+3]) for i, pos in enumerate(k1.POSITIONS)}

    def test_two_layouts_wake_and_timeouts(self):
        self.assertTrue(self.apply())
        self.assertEqual(self.frame()[0, 0], (50, 0, 0))
        self.sim.indicator(1)
        self.assertEqual(self.frame()[0, 0], (0, 0, 100))
        self.assertTrue(self.sim.wake(1))
        self.assertEqual(self.sim.timeout_count(), 1)
        self.sim.transport(0)
        self.sim.indicator(1)
        self.assertTrue(self.sim.wake(1))
        self.assertEqual(self.sim.timeout_count(), 1)
        self.assertEqual(self.frame()[0, 0], (0, 0, 100))
        self.sim.indicator(0)
        self.assertEqual(self.frame()[0, 0], (50, 0, 0))
        self.assertFalse(self.sim.wake(0))
        with self.assertRaises(OSError):
            self.apply()
        self.assertEqual(self.sim.write_count(), 1)

    def test_fixed_black_press_fade_and_disable(self):
        self.cfg.fixed_keys = {pos: (i, 0, 40) for i, pos in enumerate(k1.POSITIONS)}
        self.cfg.fixed_keys[5, 6] = (0, 0, 0)
        self.cfg.keypress.enabled = True
        self.cfg.keypress.effect = "reactive"
        self.cfg.keypress.duration_ms = 400
        self.cfg.keypress.color = (200, 80, 20)
        self.cfg.keypress.blend_mode = "replace"
        self.apply()
        self.assertEqual(self.frame(), self.cfg.fixed_keys)
        self.sim.hit(5, 6)
        self.assertEqual(self.frame()[5, 6], (200, 80, 20))
        self.assertEqual(self.frame(200)[5, 6], (100, 40, 10))
        self.assertEqual(self.frame(400), self.cfg.fixed_keys)
        self.cfg.engine.disable_effects = True
        self.apply()
        self.sim.hit(5, 6)
        self.assertEqual(set(self.frame(450).values()), {(50, 0, 0)})

    def test_ripple_max(self):
        self.cfg.keypress.enabled = True
        self.cfg.keypress.color = (0, 255, 0)
        self.cfg.keypress.duration_ms = 800
        self.apply()
        self.sim.hit(1, 1)
        frame = self.frame(100)
        self.assertEqual(frame[1, 1], (50, 0, 0))
        self.assertEqual(frame[1, 2], (50, 224, 0))

    def test_animated_scenes(self):
        scene = self.cfg.layouts["us"]
        scene.secondary = (0, 50, 50)
        scene.speed = 0.35
        scene.direction = "right_to_left"
        for effect in ("wave_sweep", "gradient_shift", "breath"):
            scene.effect = effect
            self.apply()
            frame = self.frame(500)
            expected = render_scene_frame(6, 17, effect=effect, primary=scene.primary,
                                          secondary=scene.secondary, speed=scene.speed,
                                          direction=scene.direction, now_s=0.5)
            for (r, c), color in frame.items():
                for x, y in zip(color, expected[r][c]):
                    self.assertLessEqual(abs(x - y), 1)
        for effect in ("wave", "spectrum"):
            scene.effect = effect
            self.apply()
            self.assertNotEqual(self.frame(0), self.frame(500))

    def test_interrupted_write_and_duplicate(self):
        self.apply()
        self.sim.rz_load()
        self.commands.clear()
        self.assertFalse(self.apply())
        self.assertNotIn(k1.SET, self.commands)
        self.assertEqual(self.sim.write_count(), 1)
        self.cfg.layouts["us"].primary = (12, 34, 56)
        self.sim.set_limit(80)
        with self.assertRaises(OSError):
            self.apply()
        self.sim.rz_load()
        self.assertEqual(self.frame()[0, 0], (50, 0, 0))
        self.sim.set_limit(320)
        self.apply()
        self.sim.rz_load()
        self.assertEqual(self.frame()[0, 0], (12, 34, 56))
        self.sim.corrupt(2752 + 15)
        self.sim.rz_load()
        self.assertEqual(self.frame()[0, 0], (50, 0, 0))

    def test_refuse_legacy_macros(self):
        self.sim.corrupt(2500)
        self.sim.rz_load()
        with self.assertRaisesRegex(OSError, "VIA"):
            self.apply()
        self.assertEqual(self.sim.write_count(), 0)

    def test_bad_crc_and_missing_packets(self):
        with patch.object(k1.zlib, "crc32", return_value=0):
            with self.assertRaises(OSError):
                self.apply()
        for op, index in ((1, 12), (1, 4), (2, 0)):
            self.write(bytes([0, k1.SET, k1.CHANNEL, op, index]).ljust(33, b"\0"))
            self.assertNotEqual(self.reply[31], k1.OK)
        self.assertEqual(self.sim.write_count(), 0)

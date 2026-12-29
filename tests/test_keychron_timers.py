from contextlib import nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from razer_layout_indicator import keychron_profile as k1
from razer_layout_indicator.config import AppConfig, KeychronTimers, load_config, render_config_toml


class TimerConfigTests(unittest.TestCase):
    def test_existing_config_leaves_timers_alone(self):
        self.assertNotIn("keychron_bt_", render_config_toml(AppConfig()))

    def test_validate_both_timers_before_usb_access(self):
        for pair in [(4, 60), (5, 59), (100, 100), (90, 60), (5, 65536), (5.0, 60), (True, 60)]:
            with self.subTest(pair=pair), patch.object(k1, "_exchange") as exchange:
                with self.assertRaises(ValueError):
                    k1.transfer_profile(None, bytes(k1.SIZE), KeychronTimers(*pair))
                exchange.assert_not_called()
        KeychronTimers(5, 60).validate_for_write()
        KeychronTimers(65534, 65535).validate_for_write()

    def test_reject_incomplete_or_conflicting_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            for extra in ("", "keychron_bt_sleep_s = 30", "keychron_bt_sleep_s = '600'",
                          "keychron_bt_sleep_s = 600\nkeychron_usb = true"):
                path.write_text("[devices]\nkeychron_bt_backlight_s = 15\n" + extra)
                with self.assertRaises(ValueError):
                    load_config(path)


class TimerProtocolTests(unittest.TestCase):
    """Exercise the actual HID packet framing, including SET's status byte."""

    def setUp(self):
        self.value = bytes.fromhex("0c 00 1e 00")
        self.commands = []
        self.reject = False
        self.ignore_write = False
        self.supported = True
        self.enterContext(patch("razer_layout_indicator.keychron_usb.select.select",
                                return_value=([1], [], [])))
        self.enterContext(patch.object(k1, "find_via", return_value=[Path("hidraw1")]))
        self.enterContext(patch.object(k1.ViaController, "_open", return_value=nullcontext(self)))

    def write(self, packet):
        self.assertEqual(len(packet), 33)
        self.assertEqual(packet[0], 0)
        data = bytearray(packet[1:])
        self.commands.append(bytes(data))
        if data[0] == 1:
            data[1:3] = bytes([0, 12])
        elif data[:3] == b"\x08\x52\x00":
            if self.supported:
                data[3:7] = b"RZU2"
                data[31] = 0xA5
        elif data[:2] == b"\xa7\x0b":
            data[2] = int(self.reject == "read")
            data[3:7] = self.value
        elif data[:2] == b"\xa7\x0c":
            if not self.reject and not self.ignore_write:
                self.value = bytes(data[2:6])
            data[2] = int(self.reject == "write")
        else:
            self.fail(f"Unexpected HID command {data[:3].hex()}")
        self.reply = bytes(data)
        return len(packet)

    def read(self, size):
        return self.reply[:size]

    def test_read_original_values_without_writes(self):
        self.assertEqual(k1.read_timers(), KeychronTimers(12, 30))
        self.assertEqual([cmd[0] for cmd in self.commands], [1, 8, 0xA7])
        self.assertEqual(self.commands[-1][:2], b"\xa7\x0b")

    def test_write_little_endian_then_read_back_and_skip_repeat(self):
        desired = KeychronTimers(300, 1800)
        self.assertTrue(k1.upload_profile(None, desired))
        self.assertEqual(self.commands[-2], bytes.fromhex("a7 0c 2c 01 08 07").ljust(32, b"\0"))
        self.assertEqual(self.commands[-1][:2], b"\xa7\x0b")
        self.assertFalse(k1.upload_profile(None, desired))
        self.assertEqual(sum(cmd[:2] == b"\xa7\x0c" for cmd in self.commands), 1)

    def test_unrecognized_firmware_or_failed_read_stops_before_writing(self):
        self.supported = False
        with self.assertRaises(OSError):
            k1.upload_profile(None, KeychronTimers(30, 600))
        self.assertEqual(len(self.commands), 2)
        self.supported = True
        self.reject = "read"
        with self.assertRaises(OSError):
            k1.upload_profile(bytes(k1.SIZE), KeychronTimers(30, 600))
        self.assertFalse(any(c[0] == 7 or c[:2] == b"\xa7\x0c" for c in self.commands))

    def test_rejected_write_or_mismatched_readback(self):
        self.reject = "write"
        with self.assertRaisesRegex(OSError, "отклонила"):
            k1.upload_profile(None, KeychronTimers(60, 600))
        self.reject = False
        self.ignore_write = True
        with self.assertRaisesRegex(OSError, "не совпали"):
            k1.upload_profile(None, KeychronTimers(60, 600))

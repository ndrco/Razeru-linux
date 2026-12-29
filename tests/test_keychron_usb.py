from contextlib import nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from razer_layout_indicator import keychron_usb as usb
from razer_layout_indicator.app import App
from razer_layout_indicator.config import AppConfig
from razer_layout_indicator.desktop import request_via_access


class FakeVia:
    """Respond only to the same volatile RGB commands as the K1 V6."""

    def __init__(self):
        self.values = {2: b"\x06", 4: b"\x00\xff"}
        self.commands = []
        self.version = 12

    def write(self, packet):
        assert len(packet) == 33 and packet[0] == 0
        self.commands.append(packet)
        command, channel, key = packet[1:4]
        if command == 1:
            self.reply = bytes((1, 0, self.version))
        else:
            assert command in (7, 8) and channel == 3 and key in self.values
            if command == 7:
                self.values[key] = packet[4:4 + len(self.values[key])]
            self.reply = packet[1:4] + self.values[key]
        return len(packet)

    def read(self, size):
        return self.reply.ljust(size, b"\0")


class UsbTests(unittest.TestCase):
    def test_selects_only_usb_via_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for device, desc in [
                ("0003:3434:0D10.001E", b"keyboard"),
                ("0003:3434:0D10.001F", usb.VIA_DESCRIPTOR),
                ("0005:3434:0D10.0020", usb.VIA_DESCRIPTOR),
            ]:
                parent = root / device
                (parent / "hidraw/hidraw1").mkdir(parents=True)
                (parent / "report_descriptor").write_bytes(desc)
                (parent / "uevent").write_text("HID_NAME=Keychron Keychron K1 Version 6")
            self.assertEqual(usb.find_via(root), [root / "0003:3434:0D10.001F/hidraw/hidraw1"])

    @patch("razer_layout_indicator.keychron_usb.select.select", return_value=([1], [], []))
    @patch("razer_layout_indicator.keychron_usb.find_via", return_value=[Path("hidraw1")])
    def test_scenes_and_restore_without_brightness_or_save_commands(self, find, _select):
        cfg = AppConfig()
        cfg.devices.openrazer = False
        cfg.devices.keychron_usb = True
        cfg.layouts["us"].primary = (0, 0, 160)
        cfg.layouts["ru"].primary = (113, 0, 160)
        app = App(cfg)
        keyboard = FakeVia()
        with patch.object(app.via, "_open", return_value=nullcontext(keyboard)):
            app._activate_layout("us", 0.0)
            self.assertEqual(keyboard.values, {2: bytes([1]), 4: bytes([170, 255])})
            count = len(keyboard.commands)
            app._apply_keychron("us")
            self.assertEqual(len(keyboard.commands), count)
            app._activate_layout("ru", 1.0)
            self.assertEqual(keyboard.values[4], bytes([200, 255]))
            app.via.restore()
            self.assertEqual(keyboard.values, {2: bytes([6]), 4: bytes([0, 255])})

    @patch("razer_layout_indicator.keychron_usb.select.select", return_value=([1], [], []))
    def test_unexpected_protocol_blocks_writes(self, _select):
        keyboard = FakeVia()
        keyboard.version = 9
        with self.assertRaises(OSError):
            usb.Lighting.read(keyboard)
        self.assertEqual(len(keyboard.commands), 1)

    @patch("razer_layout_indicator.desktop.subprocess.run")
    @patch("razer_layout_indicator.desktop.find_via", return_value=[])
    def test_no_access_request_without_valid_via(self, _find, run):
        with self.assertRaises(RuntimeError):
            request_via_access()
        run.assert_not_called()

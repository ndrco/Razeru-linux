from __future__ import annotations

import unittest

from razer_layout_indicator.keymap import (
    _short_label,
    keycode_to_matrix_pos,
    matrix_pos_to_label,
)


class KeymapTests(unittest.TestCase):
    def test_fallback_insert_label_matches_openrazer_label(self):
        self.assertEqual(_short_label("KEY_INSERT"), "INS")

    def test_visual_labels_for_problematic_keys(self):
        labels = matrix_pos_to_label()
        self.assertEqual(labels.get((2, 13)), "\\")
        self.assertEqual(labels.get((0, 13)), "F12")
        self.assertEqual(labels.get((1, 14)), "INS")
        self.assertEqual(labels.get((2, 14)), "DELETE")
        self.assertEqual(labels.get((5, 14)), "LEFT")
        self.assertEqual(labels.get((4, 15)), "UP")

    def test_evdev_codes_for_problematic_keys(self):
        self.assertEqual(keycode_to_matrix_pos(43), (2, 13))  # Backslash (below Backspace)
        self.assertEqual(keycode_to_matrix_pos(88), (0, 13))  # F12
        self.assertEqual(keycode_to_matrix_pos(110), (1, 14))  # Insert
        self.assertEqual(keycode_to_matrix_pos(111), (2, 14))  # Delete
        self.assertEqual(keycode_to_matrix_pos(105), (5, 14))  # Left arrow
        self.assertEqual(keycode_to_matrix_pos(103), (4, 15))  # Up arrow


if __name__ == "__main__":
    unittest.main()

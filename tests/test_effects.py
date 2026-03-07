from __future__ import annotations

import unittest

from razer_layout_indicator.effects import (
    KeypressPoint,
    apply_fixed_keys,
    apply_keypress_overlay,
    render_scene_frame,
)


class EffectsTests(unittest.TestCase):
    def test_render_static_scene(self):
        frame = render_scene_frame(
            3,
            4,
            effect="static",
            primary=(1, 2, 3),
            secondary=None,
            speed=0.0,
            direction="left_to_right",
            now_s=0.0,
        )
        for row in frame:
            for color in row:
                self.assertEqual(color, (1, 2, 3))

    def test_gradient_shift_changes_over_time(self):
        f1 = render_scene_frame(
            2,
            6,
            effect="gradient_shift",
            primary=(255, 0, 0),
            secondary=(0, 0, 0),
            speed=1.0,
            direction="left_to_right",
            now_s=0.0,
        )
        f2 = render_scene_frame(
            2,
            6,
            effect="gradient_shift",
            primary=(255, 0, 0),
            secondary=(0, 0, 0),
            speed=1.0,
            direction="left_to_right",
            now_s=0.5,
        )
        self.assertNotEqual(f1, f2)

    def test_apply_fixed_keys(self):
        frame = render_scene_frame(
            2,
            3,
            effect="static",
            primary=(0, 0, 0),
            secondary=None,
            speed=0.0,
            direction="left_to_right",
            now_s=0.0,
        )
        apply_fixed_keys(frame, {(1, 2): (9, 8, 7)})
        self.assertEqual(frame[1][2], (9, 8, 7))

    def test_keypress_reactive_overlay(self):
        now = 10.0
        frame = render_scene_frame(
            4,
            4,
            effect="static",
            primary=(0, 0, 0),
            secondary=None,
            speed=0.0,
            direction="left_to_right",
            now_s=now,
        )
        points = [KeypressPoint(timestamp=now, row=2, col=1)]
        apply_keypress_overlay(
            frame,
            points,
            effect="reactive",
            color=(255, 255, 255),
            blend_mode="max",
            duration_ms=500,
            radius=6.0,
            now_s=now,
        )
        self.assertNotEqual(frame[2][1], (0, 0, 0))

    def test_keypress_ripple_overlay(self):
        now = 20.0
        frame = render_scene_frame(
            5,
            5,
            effect="static",
            primary=(0, 0, 0),
            secondary=None,
            speed=0.0,
            direction="left_to_right",
            now_s=now,
        )
        points = [KeypressPoint(timestamp=now, row=2, col=2)]
        apply_keypress_overlay(
            frame,
            points,
            effect="ripple",
            color=(120, 80, 40),
            blend_mode="max",
            duration_ms=500,
            radius=6.0,
            now_s=now,
        )
        self.assertNotEqual(frame[2][2], (0, 0, 0))

    def test_keypress_replace_overlay_can_set_black(self):
        now = 30.0
        frame = render_scene_frame(
            3,
            3,
            effect="static",
            primary=(90, 90, 90),
            secondary=None,
            speed=0.0,
            direction="left_to_right",
            now_s=now,
        )
        points = [KeypressPoint(timestamp=now, row=1, col=1)]
        apply_keypress_overlay(
            frame,
            points,
            effect="reactive",
            color=(0, 0, 0),
            blend_mode="replace",
            duration_ms=500,
            radius=3.0,
            now_s=now,
        )
        self.assertEqual(frame[1][1], (0, 0, 0))

if __name__ == "__main__":
    unittest.main()

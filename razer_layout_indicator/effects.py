from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, Iterable, List, Tuple

Color = Tuple[int, int, int]
Frame = List[List[Color]]


@dataclass(slots=True)
class KeypressPoint:
    timestamp: float
    row: int
    col: int


def _clamp_u8(value: float) -> int:
    if value < 0:
        return 0
    if value > 255:
        return 255
    return int(value)


def _scale_color(color: Color, factor: float) -> Color:
    return (
        _clamp_u8(color[0] * factor),
        _clamp_u8(color[1] * factor),
        _clamp_u8(color[2] * factor),
    )


def _lerp_color(a: Color, b: Color, t: float) -> Color:
    return (
        _clamp_u8(a[0] + (b[0] - a[0]) * t),
        _clamp_u8(a[1] + (b[1] - a[1]) * t),
        _clamp_u8(a[2] + (b[2] - a[2]) * t),
    )


def _blend_max(base: Color, overlay: Color) -> Color:
    return (
        max(base[0], overlay[0]),
        max(base[1], overlay[1]),
        max(base[2], overlay[2]),
    )


def _blend_color(base: Color, overlay: Color, blend_mode: str) -> Color:
    if blend_mode == "replace":
        return overlay
    return _blend_max(base, overlay)


def render_scene_frame(
    rows: int,
    cols: int,
    *,
    effect: str,
    primary: Color,
    secondary: Color | None,
    speed: float,
    direction: str,
    now_s: float,
) -> Frame:
    secondary_color: Color = secondary if secondary is not None else (0, 0, 0)
    out: Frame = [[(0, 0, 0) for _ in range(cols)] for _ in range(rows)]

    if effect == "static":
        for r in range(rows):
            for c in range(cols):
                out[r][c] = primary
        return out

    # For directional effects: left_to_right(default), right_to_left
    direction_sign = -1.0 if direction == "right_to_left" else 1.0

    if effect == "gradient_shift":
        phase = (now_s * speed * direction_sign) % 1.0
        denom = max(1, cols - 1)
        for r in range(rows):
            for c in range(cols):
                x = ((c / denom) + phase) % 1.0
                out[r][c] = _lerp_color(primary, secondary_color, x)
        return out

    if effect == "breath":
        pulse = (math.sin(now_s * speed * math.tau) + 1.0) * 0.5
        # Keep a baseline brightness to avoid full black flicker.
        factor = 0.20 + pulse * 0.80
        color = _scale_color(primary, factor)
        for r in range(rows):
            for c in range(cols):
                out[r][c] = color
        return out

    if effect == "wave_sweep":
        denom = max(1, cols - 1)
        for r in range(rows):
            for c in range(cols):
                x = c / denom
                phase = (x * math.tau) + (now_s * speed * math.tau * direction_sign)
                t = (math.sin(phase) + 1.0) * 0.5
                out[r][c] = _lerp_color(secondary_color, primary, t)
        return out

    # Unknown effect -> static fallback.
    for r in range(rows):
        for c in range(cols):
            out[r][c] = primary
    return out


def apply_fixed_keys(frame: Frame, fixed_keys: Dict[Tuple[int, int], Color]) -> None:
    rows = len(frame)
    cols = len(frame[0]) if rows else 0
    for (row, col), color in fixed_keys.items():
        if 0 <= row < rows and 0 <= col < cols:
            frame[row][col] = color


def apply_keypress_overlay(
    frame: Frame,
    points: Iterable[KeypressPoint],
    *,
    effect: str,
    color: Color,
    blend_mode: str = "max",
    duration_ms: int,
    radius: float,
    now_s: float,
) -> None:
    if duration_ms <= 0:
        return
    rows = len(frame)
    cols = len(frame[0]) if rows else 0
    if rows == 0 or cols == 0:
        return

    duration_s = duration_ms / 1000.0
    if duration_s <= 0:
        return

    for point in points:
        age_s = now_s - point.timestamp
        if age_s < 0 or age_s > duration_s:
            continue

        decay = max(0.0, 1.0 - (age_s / duration_s))
        if effect == "reactive":
            if 0 <= point.row < rows and 0 <= point.col < cols:
                overlay = _scale_color(color, decay)
                frame[point.row][point.col] = _blend_color(
                    frame[point.row][point.col], overlay, blend_mode
                )
            continue

        if effect == "ripple":
            progress = (age_s / duration_s) * max(1.0, radius)
            thickness = 0.85
            for r in range(rows):
                for c in range(cols):
                    dist = math.sqrt((r - point.row) ** 2 + (c - point.col) ** 2)
                    delta = abs(dist - progress)
                    if delta > thickness:
                        continue
                    local = 1.0 - (delta / thickness)
                    overlay = _scale_color(color, decay * local)
                    frame[r][c] = _blend_color(frame[r][c], overlay, blend_mode)
            continue

        # Unknown keypress effect -> fallback to reactive.
        if 0 <= point.row < rows and 0 <= point.col < cols:
            overlay = _scale_color(color, decay)
            frame[point.row][point.col] = _blend_color(
                frame[point.row][point.col], overlay, blend_mode
            )

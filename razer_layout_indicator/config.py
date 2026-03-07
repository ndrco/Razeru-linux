from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib
from typing import Dict, List, Optional, Tuple

from .keymap import parse_fixed_key_id

Color = Tuple[int, int, int]
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "razeru-linux" / "config.toml"
DEFAULT_CONFIG_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "examples" / "config.toml"


@dataclass(slots=True)
class SceneConfig:
    effect: str = "static"
    primary: Color = (64, 64, 255)
    secondary: Optional[Color] = None
    speed: float = 0.35
    direction: str = "left_to_right"


@dataclass(slots=True)
class EngineConfig:
    tick_ms: int = 33
    reload_on_change: bool = True
    disable_effects: bool = False
    sync_mouse: bool = False


@dataclass(slots=True)
class InputConfig:
    enabled: bool = False
    backend: str = "evdev"
    grab: bool = False
    devices: List[str] = field(default_factory=list)


@dataclass(slots=True)
class KeypressConfig:
    enabled: bool = False
    effect: str = "ripple"
    blend_mode: str = "max"
    color: Color = (255, 255, 255)
    duration_ms: int = 450
    radius: float = 8.0


@dataclass(slots=True)
class AppConfig:
    config_version: int = 2
    poll_interval: float = 0.20
    backend: str = "auto"
    device_name_regex: Optional[str] = None
    engine: EngineConfig = field(default_factory=EngineConfig)
    input: InputConfig = field(default_factory=InputConfig)
    keypress: KeypressConfig = field(default_factory=KeypressConfig)
    layouts: Dict[str, SceneConfig] = field(
        default_factory=lambda: {
            "us": SceneConfig(
                effect="gradient_shift",
                primary=(0, 255, 0),
                secondary=(0, 40, 0),
                speed=0.35,
            ),
            "ru": SceneConfig(
                effect="gradient_shift",
                primary=(255, 0, 0),
                secondary=(40, 0, 0),
                speed=0.35,
            ),
            "default": SceneConfig(effect="static", primary=(64, 64, 255)),
        }
    )
    fixed_keys: Dict[Tuple[int, int], Color] = field(default_factory=dict)


def _default_config_text() -> str:
    try:
        return DEFAULT_CONFIG_TEMPLATE_PATH.read_text(encoding="utf-8")
    except Exception:
        return render_config_toml(AppConfig())


def ensure_default_config(path: Path = DEFAULT_CONFIG_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(_default_config_text(), encoding="utf-8")
    return path


def _coerce_color(value) -> Color:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"Invalid color: {value!r}")
    rgb = tuple(int(x) for x in value)
    if any(x < 0 or x > 255 for x in rgb):
        raise ValueError(f"RGB values must be between 0 and 255: {value!r}")
    return rgb  # type: ignore[return-value]


def _coerce_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return bool(value)


def _coerce_direction(value: object) -> str:
    if value is None:
        return "left_to_right"
    direction = str(value).strip().lower()
    if direction not in {"left_to_right", "right_to_left"}:
        return "left_to_right"
    return direction


def _coerce_blend_mode(value: object) -> str:
    if value is None:
        return "max"
    mode = str(value).strip().lower()
    if mode not in {"max", "replace"}:
        return "max"
    return mode


def _coerce_scene(value, fallback_color: Color = (64, 64, 255)) -> SceneConfig:
    # Backward-compatible path:
    # [layouts]
    # us = [0, 255, 0]
    if isinstance(value, (list, tuple)):
        return SceneConfig(effect="static", primary=_coerce_color(value))

    if not isinstance(value, dict):
        return SceneConfig(effect="static", primary=fallback_color)

    scene_data = value.get("scene", value)
    if not isinstance(scene_data, dict):
        return SceneConfig(effect="static", primary=fallback_color)

    effect = str(scene_data.get("effect", "static")).strip().lower()
    primary = _coerce_color(scene_data.get("primary", fallback_color))
    secondary_raw = scene_data.get("secondary")
    secondary = _coerce_color(secondary_raw) if secondary_raw is not None else None
    speed = float(scene_data.get("speed", 0.35))
    direction = _coerce_direction(scene_data.get("direction"))

    return SceneConfig(
        effect=effect or "static",
        primary=primary,
        secondary=secondary,
        speed=max(0.0, speed),
        direction=direction,
    )


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    path = ensure_default_config(path)
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    cfg = AppConfig()
    cfg.config_version = int(data.get("config_version", cfg.config_version))
    cfg.poll_interval = float(data.get("poll_interval", cfg.poll_interval))
    cfg.backend = str(data.get("backend", cfg.backend)).strip().lower()

    regex = data.get("device_name_regex", cfg.device_name_regex)
    cfg.device_name_regex = str(regex) if regex not in (None, "") else None

    engine = data.get("engine", {})
    if isinstance(engine, dict):
        cfg.engine.tick_ms = int(engine.get("tick_ms", cfg.engine.tick_ms))
        cfg.engine.tick_ms = max(10, cfg.engine.tick_ms)
        cfg.engine.reload_on_change = _coerce_bool(
            engine.get("reload_on_change"), cfg.engine.reload_on_change
        )
        cfg.engine.disable_effects = _coerce_bool(
            engine.get("disable_effects"), cfg.engine.disable_effects
        )
        cfg.engine.sync_mouse = _coerce_bool(
            engine.get("sync_mouse"), cfg.engine.sync_mouse
        )

    input_cfg = data.get("input", {})
    if isinstance(input_cfg, dict):
        cfg.input.enabled = _coerce_bool(input_cfg.get("enabled"), cfg.input.enabled)
        cfg.input.backend = str(input_cfg.get("backend", cfg.input.backend)).strip().lower()
        cfg.input.grab = _coerce_bool(input_cfg.get("grab"), cfg.input.grab)
        raw_devices = input_cfg.get("devices", [])
        if isinstance(raw_devices, list):
            cfg.input.devices = [str(item) for item in raw_devices]

    keypress = data.get("keypress", {})
    if isinstance(keypress, dict):
        cfg.keypress.enabled = _coerce_bool(keypress.get("enabled"), cfg.keypress.enabled)
        cfg.keypress.effect = str(keypress.get("effect", cfg.keypress.effect)).strip().lower()
        cfg.keypress.blend_mode = _coerce_blend_mode(
            keypress.get("blend_mode", cfg.keypress.blend_mode)
        )
        cfg.keypress.color = _coerce_color(keypress.get("color", cfg.keypress.color))
        cfg.keypress.duration_ms = max(
            1, int(keypress.get("duration_ms", cfg.keypress.duration_ms))
        )
        cfg.keypress.radius = max(1.0, float(keypress.get("radius", cfg.keypress.radius)))

    layouts_raw = data.get("layouts", {})
    if isinstance(layouts_raw, dict):
        parsed = dict(cfg.layouts)
        for key, value in layouts_raw.items():
            scene = _coerce_scene(value, fallback_color=(64, 64, 255))
            parsed[str(key)] = scene
        if "default" not in parsed:
            parsed["default"] = SceneConfig(effect="static", primary=(64, 64, 255))
        cfg.layouts = parsed

    fixed_keys_raw = data.get("fixed_keys", {})
    if isinstance(fixed_keys_raw, dict):
        parsed_fixed: Dict[Tuple[int, int], Color] = {}
        for key, value in fixed_keys_raw.items():
            pos = parse_fixed_key_id(str(key))
            parsed_fixed[pos] = _coerce_color(value)
        cfg.fixed_keys = parsed_fixed

    return cfg


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def _toml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _format_color(color: Color) -> str:
    return f"[{int(color[0])}, {int(color[1])}, {int(color[2])}]"


def render_config_toml(cfg: AppConfig) -> str:
    lines: List[str] = []
    lines.append(f"config_version = {int(cfg.config_version)}")
    lines.append(f"poll_interval = {cfg.poll_interval:.2f}")
    lines.append(f"backend = {_toml_quote(cfg.backend)}")
    if cfg.device_name_regex:
        lines.append(f"device_name_regex = {_toml_quote(cfg.device_name_regex)}")
    else:
        lines.append("device_name_regex = \"\"")
    lines.append("")

    lines.append("[engine]")
    lines.append(f"tick_ms = {int(cfg.engine.tick_ms)}")
    lines.append(f"reload_on_change = {_bool_text(cfg.engine.reload_on_change)}")
    lines.append(f"disable_effects = {_bool_text(cfg.engine.disable_effects)}")
    lines.append(f"sync_mouse = {_bool_text(cfg.engine.sync_mouse)}")
    lines.append("")

    lines.append("[input]")
    lines.append(f"enabled = {_bool_text(cfg.input.enabled)}")
    lines.append(f"backend = {_toml_quote(cfg.input.backend)}")
    lines.append(f"grab = {_bool_text(cfg.input.grab)}")
    if cfg.input.devices:
        serialized = ", ".join(_toml_quote(item) for item in cfg.input.devices)
        lines.append(f"devices = [{serialized}]")
    else:
        lines.append("devices = []")
    lines.append("")

    lines.append("[keypress]")
    lines.append(f"enabled = {_bool_text(cfg.keypress.enabled)}")
    lines.append(f"effect = {_toml_quote(cfg.keypress.effect)}")
    lines.append(f"blend_mode = {_toml_quote(cfg.keypress.blend_mode)}")
    lines.append(f"color = {_format_color(cfg.keypress.color)}")
    lines.append(f"duration_ms = {int(cfg.keypress.duration_ms)}")
    lines.append(f"radius = {float(cfg.keypress.radius):.2f}")
    lines.append("")

    for layout in sorted(cfg.layouts.keys()):
        scene = cfg.layouts[layout]
        lines.append(f"[layouts.{layout}.scene]")
        lines.append(f"effect = {_toml_quote(scene.effect)}")
        lines.append(f"primary = {_format_color(scene.primary)}")
        if scene.secondary is not None:
            lines.append(f"secondary = {_format_color(scene.secondary)}")
        lines.append(f"speed = {float(scene.speed):.3f}")
        lines.append(f"direction = {_toml_quote(scene.direction)}")
        lines.append("")

    lines.append("[fixed_keys]")
    for (row, col), color in sorted(cfg.fixed_keys.items()):
        lines.append(f"R{row}C{col} = {_format_color(color)}")
    lines.append("")
    return "\n".join(lines)


def save_config(cfg: AppConfig, path: Path = DEFAULT_CONFIG_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render_config_toml(cfg)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return path

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import tomllib
from typing import Dict, Optional, Tuple

Color = Tuple[int, int, int]
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "razer-layout-indicator" / "config.toml"
DEFAULT_CONFIG_TEXT = """poll_interval = 0.20
backend = "auto"
device_name_regex = "(?i)Huntsman"

[layouts]
us = [0, 255, 0]
ru = [255, 0, 0]
default = [64, 64, 255]
"""


@dataclass(slots=True)
class AppConfig:
    poll_interval: float = 0.20
    backend: str = "auto"
    device_name_regex: Optional[str] = None
    layouts: Dict[str, Color] = field(
        default_factory=lambda: {
            "us": (0, 255, 0),
            "ru": (255, 0, 0),
            "default": (64, 64, 255),
        }
    )

    def compiled_device_regex(self):
        if not self.device_name_regex:
            return None
        return re.compile(self.device_name_regex)


def ensure_default_config(path: Path = DEFAULT_CONFIG_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    return path


def _coerce_color(value) -> Color:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"Invalid color: {value!r}")
    rgb = tuple(int(x) for x in value)
    if any(x < 0 or x > 255 for x in rgb):
        raise ValueError(f"RGB values must be between 0 and 255: {value!r}")
    return rgb  # type: ignore[return-value]


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    path = ensure_default_config(path)
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    cfg = AppConfig()
    cfg.poll_interval = float(data.get("poll_interval", cfg.poll_interval))
    cfg.backend = str(data.get("backend", cfg.backend)).strip().lower()

    regex = data.get("device_name_regex", cfg.device_name_regex)
    cfg.device_name_regex = str(regex) if regex not in (None, "") else None

    layouts = data.get("layouts", {})
    if isinstance(layouts, dict):
        parsed = dict(cfg.layouts)
        for key, value in layouts.items():
            parsed[str(key)] = _coerce_color(value)
        cfg.layouts = parsed

    return cfg

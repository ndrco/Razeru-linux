from __future__ import annotations

import logging
import time
from typing import Optional

from .config import AppConfig
from .layout_backend import LayoutBackend
from .razer import RazerController

LOG = logging.getLogger(__name__)


class App:
    def __init__(self, config: AppConfig):
        self.config = config
        self.backend = LayoutBackend(config.backend)
        self.razer = RazerController(config.device_name_regex)
        self._last_layout: Optional[str] = None

    def get_color_for_layout(self, layout: str):
        return self.config.layouts.get(layout, self.config.layouts["default"])

    def apply_layout_once(self) -> str:
        layout = self.backend.current_layout()
        if not layout:
            raise RuntimeError("Current layout could not be determined")

        color = self.get_color_for_layout(layout)
        applied = self.razer.set_static(*color)
        LOG.info("layout=%s color=%s devices=%s", layout, color, applied)
        self._last_layout = layout
        return layout

    def print_layout(self) -> str:
        layout = self.backend.current_layout()
        if not layout:
            raise RuntimeError("Current layout could not be determined")
        return layout

    def loop_forever(self) -> None:
        while True:
            try:
                layout = self.backend.current_layout()
                if layout and layout != self._last_layout:
                    color = self.get_color_for_layout(layout)
                    applied = self.razer.set_static(*color)
                    LOG.info("layout=%s color=%s devices=%s", layout, color, applied)
                    self._last_layout = layout
            except Exception:
                LOG.exception("iteration failed")
            time.sleep(self.config.poll_interval)

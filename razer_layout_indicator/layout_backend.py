from __future__ import annotations

import ast
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Optional


class LayoutBackendError(RuntimeError):
    pass


@dataclass(slots=True)
class LayoutBackend:
    mode: str = "auto"
    _gnome_layout_strategy: Optional[str] = field(default=None, init=False, repr=False)

    def resolve(self) -> str:
        mode = self.mode.lower()
        if mode in {"gnome", "gsettings", "x11"}:
            return mode

        session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
        if session_type == "x11" and shutil.which("xkblayout-state"):
            return "x11"
        return "gnome"

    def current_layout(self) -> Optional[str]:
        mode = self.resolve()
        if mode == "x11":
            layout = self._current_layout_x11()
            if layout:
                return layout
        return self._current_layout_gnome()

    @staticmethod
    def _run(*args: str) -> str:
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL).strip()

    def _list_keys(self) -> set[str]:
        try:
            out = self._run("gsettings", "list-keys", "org.gnome.desktop.input-sources")
            return {line.strip() for line in out.splitlines() if line.strip()}
        except Exception:
            return set()

    def _detect_gnome_layout_strategy(self) -> str:
        if self._gnome_layout_strategy is not None:
            return self._gnome_layout_strategy

        keys = self._list_keys()
        if not keys or "mru-sources" in keys:
            self._gnome_layout_strategy = "mru"
            return self._gnome_layout_strategy

        if {"current", "sources"}.issubset(keys):
            self._gnome_layout_strategy = "current_sources"
            return self._gnome_layout_strategy

        # Unknown schema shape: try the newer path first.
        self._gnome_layout_strategy = "mru"
        return self._gnome_layout_strategy

    @staticmethod
    def _extract_layout_from_sources_literal(text: str, index: int = 0) -> Optional[str]:
        try:
            sources = ast.literal_eval(text)
        except Exception:
            return None

        if not sources or index < 0 or index >= len(sources):
            return None

        cur = sources[index]
        if isinstance(cur, tuple) and len(cur) >= 2:
            return str(cur[1])
        return None

    def _current_layout_x11(self) -> Optional[str]:
        if not shutil.which("xkblayout-state"):
            return None
        try:
            out = self._run("xkblayout-state", "print", "%s")
            return out or None
        except Exception:
            return None

    def _current_layout_gnome_mru(self) -> Optional[str]:
        try:
            out = self._run(
                "gsettings", "get", "org.gnome.desktop.input-sources", "mru-sources"
            )
            return self._extract_layout_from_sources_literal(out, 0)
        except Exception:
            return None

    def _current_layout_gnome_current_sources(self) -> Optional[str]:
        try:
            current_str = self._run(
                "gsettings", "get", "org.gnome.desktop.input-sources", "current"
            )
            sources_str = self._run(
                "gsettings", "get", "org.gnome.desktop.input-sources", "sources"
            )
            current_idx = int(str(current_str).replace("uint32", "").strip())
            return self._extract_layout_from_sources_literal(sources_str, current_idx)
        except Exception:
            return None

    def _current_layout_gnome(self) -> Optional[str]:
        strategy = self._detect_gnome_layout_strategy()

        if strategy == "mru":
            layout = self._current_layout_gnome_mru()
            if layout:
                return layout
            layout = self._current_layout_gnome_current_sources()
            if layout:
                self._gnome_layout_strategy = "current_sources"
                return layout
        else:
            layout = self._current_layout_gnome_current_sources()
            if layout:
                return layout
            layout = self._current_layout_gnome_mru()
            if layout:
                self._gnome_layout_strategy = "mru"
                return layout

        raise LayoutBackendError("Unable to determine current layout via GNOME gsettings")

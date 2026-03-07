from __future__ import annotations

import ast
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional


class LayoutBackendError(RuntimeError):
    pass


@dataclass(slots=True)
class LayoutBackend:
    mode: str = "auto"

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

    def _current_layout_gnome(self) -> Optional[str]:
        keys = self._list_keys()

        # Основной путь для GNOME: активная раскладка — первый элемент mru-sources
        if not keys or "mru-sources" in keys:
            try:
                out = self._run(
                    "gsettings", "get", "org.gnome.desktop.input-sources", "mru-sources"
                )
                layout = self._extract_layout_from_sources_literal(out, 0)
                if layout:
                    return layout
            except Exception:
                pass

        # Запасной путь: current + sources
        if not keys or {"current", "sources"}.issubset(keys):
            try:
                current_str = self._run(
                    "gsettings", "get", "org.gnome.desktop.input-sources", "current"
                )
                sources_str = self._run(
                    "gsettings", "get", "org.gnome.desktop.input-sources", "sources"
                )
                current_idx = int(str(current_str).replace("uint32", "").strip())
                layout = self._extract_layout_from_sources_literal(sources_str, current_idx)
                if layout:
                    return layout
            except Exception:
                pass

        raise LayoutBackendError("Unable to determine current layout via GNOME gsettings")

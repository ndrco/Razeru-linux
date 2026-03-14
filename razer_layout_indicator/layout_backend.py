from __future__ import annotations

import ast
import logging
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from typing import Callable, Optional


class LayoutBackendError(RuntimeError):
    pass


LOG = logging.getLogger(__name__)
COMMAND_TIMEOUT_S = 1.5


@dataclass(slots=True)
class LayoutBackend:
    mode: str = "auto"
    _gnome_layout_strategy: Optional[str] = field(default=None, init=False, repr=False)
    _layout_event_callback: Optional[Callable[[str], None]] = field(
        default=None, init=False, repr=False
    )
    _layout_event_last: Optional[str] = field(default=None, init=False, repr=False)
    _layout_event_stop: threading.Event = field(
        default_factory=threading.Event, init=False, repr=False
    )
    _layout_event_thread: Optional[threading.Thread] = field(
        default=None, init=False, repr=False
    )
    _layout_event_proc: Optional[subprocess.Popen[str]] = field(
        default=None, init=False, repr=False
    )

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
        return subprocess.check_output(
            args,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=COMMAND_TIMEOUT_S,
        ).strip()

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

    def _emit_layout_event(self, layout: Optional[str]) -> None:
        if not layout:
            return
        if layout == self._layout_event_last:
            return
        self._layout_event_last = layout
        callback = self._layout_event_callback
        if callback is None:
            return
        try:
            callback(layout)
        except Exception:
            LOG.exception("layout event callback failed")

    def _layout_event_monitor_loop(self, proc: subprocess.Popen[str]) -> None:
        stdout = proc.stdout
        if stdout is None:
            return
        try:
            for line in stdout:
                if self._layout_event_stop.is_set():
                    break
                if not line.strip():
                    continue
                try:
                    layout = self._current_layout_gnome()
                except Exception:
                    LOG.exception("failed to read layout from event watcher")
                    continue
                self._emit_layout_event(layout)
        finally:
            try:
                stdout.close()
            except Exception:
                pass
            if self._layout_event_proc is proc:
                self._layout_event_proc = None
            if not self._layout_event_stop.is_set():
                LOG.warning("layout event monitor stopped, falling back to polling")

    def start_layout_events(self, callback: Callable[[str], None]) -> bool:
        self.stop_layout_events()
        mode = self.resolve()
        if mode not in {"gnome", "gsettings"}:
            return False
        if shutil.which("gsettings") is None:
            return False

        try:
            proc = subprocess.Popen(
                [
                    "gsettings",
                    "monitor",
                    "org.gnome.desktop.input-sources",
                    "mru-sources",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except Exception:
            return False

        if proc.stdout is None or proc.poll() is not None:
            try:
                proc.terminate()
            except Exception:
                pass
            return False

        self._layout_event_callback = callback
        self._layout_event_last = None
        self._layout_event_stop.clear()
        self._layout_event_proc = proc
        thread = threading.Thread(
            target=self._layout_event_monitor_loop,
            args=(proc,),
            name="layout-event-monitor",
            daemon=True,
        )
        self._layout_event_thread = thread
        thread.start()
        return True

    def stop_layout_events(self) -> None:
        self._layout_event_stop.set()

        proc = self._layout_event_proc
        self._layout_event_proc = None
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=0.3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=0.3)
                except Exception:
                    pass

        thread = self._layout_event_thread
        self._layout_event_thread = None
        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=0.5)

        self._layout_event_callback = None

    def layout_events_running(self) -> bool:
        thread = self._layout_event_thread
        proc = self._layout_event_proc
        return thread is not None and thread.is_alive() and proc is not None

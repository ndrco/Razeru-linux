from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from razer_layout_indicator.layout_backend import LayoutBackend


class _FakeStdout:
    def __init__(self, lines):
        self._lines = list(lines)
        self.closed = False

    def __iter__(self):
        return iter(self._lines)

    def close(self):
        self.closed = True


class _FakeProc:
    def __init__(self, lines=None, poll_result=None):
        self.stdout = _FakeStdout(lines or [])
        self._poll_result = poll_result
        self.terminated = False
        self.killed = False
        self.wait_calls = 0

    def poll(self):
        return self._poll_result

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        self.wait_calls += 1
        return 0

    def kill(self):
        self.killed = True


class LayoutBackendTests(unittest.TestCase):
    @patch("razer_layout_indicator.layout_backend.subprocess.check_output", return_value="us\n")
    def test_run_uses_timeout(self, check_output_mock):
        backend = LayoutBackend(mode="gnome")

        value = backend._run("gsettings", "get", "org.gnome.desktop.input-sources", "mru-sources")

        self.assertEqual(value, "us")
        self.assertEqual(check_output_mock.call_args.kwargs["timeout"], 1.5)

    def test_caches_gnome_strategy_probe(self):
        backend = LayoutBackend(mode="gnome")
        with patch.object(LayoutBackend, "_list_keys", return_value={"mru-sources"}) as list_keys:
            with patch.object(LayoutBackend, "_run", return_value="[('xkb', 'us')]"):
                self.assertEqual(backend._current_layout_gnome(), "us")
                self.assertEqual(backend._current_layout_gnome(), "us")

        list_keys.assert_called_once()

    def test_switches_strategy_when_mru_path_has_no_layout(self):
        backend = LayoutBackend(mode="gnome")
        called_keys: list[str] = []

        def fake_run(*args: str) -> str:
            key = args[-1]
            called_keys.append(key)
            if key == "mru-sources":
                return "[]"
            if key == "current":
                return "uint32 1"
            if key == "sources":
                return "[('xkb', 'us'), ('xkb', 'ru')]"
            raise AssertionError(f"unexpected args: {args!r}")

        with patch.object(LayoutBackend, "_list_keys", return_value={"mru-sources"}):
            with patch.object(LayoutBackend, "_run", side_effect=fake_run):
                self.assertEqual(backend._current_layout_gnome(), "ru")
                self.assertEqual(backend._gnome_layout_strategy, "current_sources")
                self.assertEqual(backend._current_layout_gnome(), "ru")

        self.assertEqual(
            called_keys,
            ["mru-sources", "current", "sources", "current", "sources"],
        )

    @patch("razer_layout_indicator.layout_backend.shutil.which", return_value="/usr/bin/gsettings")
    @patch("razer_layout_indicator.layout_backend.subprocess.Popen", side_effect=OSError("boom"))
    def test_start_layout_events_returns_false_when_monitor_unavailable(
        self,
        _popen_mock,
        _which_mock,
    ):
        backend = LayoutBackend(mode="gnome")
        started = backend.start_layout_events(lambda _layout: None)
        self.assertFalse(started)

    @patch("razer_layout_indicator.layout_backend.shutil.which", return_value="/usr/bin/gsettings")
    @patch("razer_layout_indicator.layout_backend.subprocess.Popen")
    def test_start_layout_events_returns_true(self, popen_mock, _which_mock):
        backend = LayoutBackend(mode="gnome")
        popen_mock.return_value = _FakeProc(lines=["changed\n"], poll_result=None)

        with patch.object(LayoutBackend, "_layout_event_monitor_loop", return_value=None):
            started = backend.start_layout_events(lambda _layout: None)
        backend.stop_layout_events()

        self.assertTrue(started)

    def test_layout_event_callback_deduplicates_same_layout(self):
        backend = LayoutBackend(mode="gnome")
        received = []
        backend._layout_event_callback = received.append
        proc = _FakeProc(lines=["a\n", "b\n", "c\n"], poll_result=None)

        with patch.object(
            LayoutBackend,
            "_current_layout_gnome",
            side_effect=["us", "us", "ru"],
        ):
            with patch("razer_layout_indicator.layout_backend.LOG.warning"):
                backend._layout_event_monitor_loop(proc)

        self.assertEqual(received, ["us", "ru"])

    def test_stop_layout_events_terminates_process(self):
        backend = LayoutBackend(mode="gnome")
        proc = _FakeProc(lines=[], poll_result=None)
        thread = Mock()
        thread.is_alive.return_value = False
        backend._layout_event_proc = proc
        backend._layout_event_thread = thread

        backend.stop_layout_events()

        self.assertTrue(proc.terminated)
        self.assertEqual(proc.wait_calls, 1)
        self.assertIsNone(backend._layout_event_proc)
        self.assertIsNone(backend._layout_event_thread)


if __name__ == "__main__":
    unittest.main()

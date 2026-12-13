from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from razer_layout_indicator.layout_backend import LayoutBackend, LayoutBackendError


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


class KdeLayoutBackendTests(unittest.TestCase):
    def test_auto_selects_kde_on_wayland_and_x11(self):
        for session in ("wayland", "x11"):
            with self.subTest(session=session), patch.dict(
                "os.environ", {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": session},
                clear=True,
            ), patch("razer_layout_indicator.layout_backend.shutil.which", return_value="/usr/bin/xkblayout-state"):
                self.assertEqual(LayoutBackend().resolve(), "kde")

    def test_auto_selects_plasma_session_name(self):
        with patch.dict("os.environ", {"DESKTOP_SESSION": "plasmawayland"}, clear=True):
            self.assertEqual(LayoutBackend().resolve(), "kde")

    def test_auto_uses_dbus_when_desktop_environment_missing(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(
            LayoutBackend, "_kde_has_owner", return_value=True
        ):
            self.assertEqual(LayoutBackend().resolve(), "kde")

    def test_explicit_gnome_overrides_kde(self):
        with patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"}, clear=True):
            self.assertEqual(LayoutBackend(mode="gnome").resolve(), "gnome")

    def test_auto_keeps_gnome_on_wayland(self):
        with patch.dict("os.environ", {
            "XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland"
        }, clear=True):
            self.assertEqual(LayoutBackend().resolve(), "gnome")

    def test_current_layout_uses_short_name_not_display_label(self):
        layouts = [("ru", "My Russian", "Russian"), ("us", "EN", "English (US)")]
        with patch.object(LayoutBackend, "_kde_call", side_effect=[1, layouts]) as call:
            self.assertEqual(LayoutBackend(mode="kde").current_layout(), "us")
            self.assertEqual(call.call_args_list[0].args, ("getLayout", "(u)"))
            self.assertEqual(call.call_args_list[1].args, ("getLayoutsList", "(a(sss))"))

    def test_invalid_layout_index_or_empty_name(self):
        for index, layouts in ((2, [("us", "", "English")]), (0, [("", "EN", "English")])):
            with self.subTest(index=index, layouts=layouts), patch.object(
                LayoutBackend, "_kde_call", side_effect=[index, layouts]
            ):
                with self.assertRaises(LayoutBackendError):
                    LayoutBackend(mode="kde").current_layout()

    def test_dbus_failure_does_not_read_gnome(self):
        with patch.object(LayoutBackend, "_kde_call", side_effect=OSError("no bus")), patch.object(
            LayoutBackend, "_current_layout_gnome"
        ) as gnome:
            with self.assertRaisesRegex(LayoutBackendError, "KDE D-Bus"):
                LayoutBackend(mode="kde").current_layout()
            gnome.assert_not_called()

    def test_kde_monitor_filters_signals_and_deduplicates(self):
        backend = LayoutBackend(mode="kde")
        received = []
        backend._layout_event_callback = received.append
        proc = _FakeProc(lines=[
            "Monitoring signals on object /Layouts owned by org.kde.keyboard\n",
            "The name org.kde.keyboard is owned by :1.2\n",
            "/Layouts: org.kde.KeyboardLayouts.layoutChanged (uint32 1,)\n",
            "/Layouts: org.kde.KeyboardLayouts.layoutListChanged ()\n",
            "/Layouts: org.example.Unrelated ()\n",
        ])
        with patch.object(LayoutBackend, "_current_layout_kde", side_effect=["us", "ru", "ru"]) as read:
            backend._layout_event_monitor_loop(proc, "kde")
        self.assertEqual(received, ["us", "ru"])
        self.assertEqual(read.call_count, 3)

    def test_kde_monitor_command_and_cleanup(self):
        backend = LayoutBackend(mode="kde")
        proc = _FakeProc()
        with patch("razer_layout_indicator.layout_backend.shutil.which", return_value="/usr/bin/gdbus"), patch(
            "razer_layout_indicator.layout_backend.subprocess.Popen", return_value=proc
        ) as popen, patch.object(LayoutBackend, "_layout_event_monitor_loop"), patch.object(
            LayoutBackend, "_prepare_kde_dbus"
        ) as prepare:
            popen.side_effect = lambda *a, **kw: (prepare.assert_called_once(), proc)[1]
            self.assertTrue(backend.start_layout_events(lambda _: None))
            self.assertEqual(popen.call_args.args[0], [
                "gdbus", "monitor", "--session", "--dest", "org.kde.keyboard",
                "--object-path", "/Layouts"
            ])
            backend.stop_layout_events()
        self.assertTrue(proc.terminated)

    def test_kde_initialization_failure_does_not_start_monitor(self):
        backend = LayoutBackend(mode="kde")
        with patch("razer_layout_indicator.layout_backend.shutil.which", return_value="/usr/bin/gdbus"), patch.object(
            LayoutBackend, "_prepare_kde_dbus", side_effect=AttributeError("Idle")
        ), patch("razer_layout_indicator.layout_backend.subprocess.Popen") as popen:
            self.assertFalse(backend.start_layout_events(lambda _: None))
            popen.assert_not_called()

    def test_missing_gdbus_falls_back_to_polling(self):
        with patch("razer_layout_indicator.layout_backend.shutil.which", return_value=None):
            self.assertFalse(LayoutBackend(mode="kde").start_layout_events(lambda _: None))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from unittest.mock import patch

from razer_layout_indicator.layout_backend import LayoutBackend


class LayoutBackendTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()

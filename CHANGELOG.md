# Changelog

## 0.4.0 — 2026-12-13

- Add KDE Plasma 6 layout detection using the native session D-Bus API, with automatic desktop detection and event-driven monitoring.
- Preserve GNOME and existing X11 backends, including polling fallback.
- Initialize PyGObject before launching the KDE layout monitor to avoid concurrent initial imports during OpenRazer watcher startup.
- Allow layout diagnostics without a connected Razer device.
- Add KDE backend regression tests, installation dependencies and troubleshooting instructions.
- Document both required keypress overlay switches and least-privilege evdev access.
- Kubuntu user testing confirmed layout switching, lighting and keypress overlay operation.

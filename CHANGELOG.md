# Changelog

## 0.5.0 — 2026-12-29

- Add Keychron K1 V6 ANSI RGB (K1XH4) support. Stock VIA 12 firmware supports primary colors over USB. The optional Razeru v2 QMK firmware runs two scenes, fixed key colors and keypress effects on the keyboard over USB and Bluetooth.
- Upload lighting profiles and Bluetooth timers independently from **Devices** using **Apply** in Cable mode. Verify writes, skip unchanged settings and keep a local copy if the keyboard is unavailable.
- Restore the selected scene on wake, retain Bluetooth power saving and keep lighting active during idle USB use.
- Protect scene selection from accidental scrolling and ask before applying the same scene to both layout groups.
- Make OpenRazer optional. Add a Keychron-only installation mode, independent controls for the user service, KDE Scroll Lock setup and the `--check-keychron` diagnostic.
- Include the example configuration and GUI artwork in the Python wheel. Add tests for GTK, USB communication, firmware rendering, profile recovery and device switching.

Before upgrading the keyboard firmware, export VIA key assignments and macros. The v2 firmware leaves 1,074 bytes for macros. Existing sleep settings below 60 seconds cannot be restored through the Bluetooth timer command after a change.

## 0.4.0 — 2026-12-13

- Add KDE Plasma 6 layout detection using the native session D-Bus API, with automatic desktop detection and event-driven monitoring.
- Preserve GNOME and existing X11 backends, including polling fallback.
- Initialize PyGObject before launching the KDE layout monitor to avoid concurrent initial imports during OpenRazer watcher startup.
- Allow layout diagnostics without a connected Razer device.
- Add KDE backend regression tests, installation dependencies and troubleshooting instructions.
- Document both required keypress overlay switches and least-privilege evdev access.
- Kubuntu user testing confirmed layout switching, lighting and keypress overlay operation.

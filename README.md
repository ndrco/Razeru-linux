# Razeru Linux

A Linux user-space daemon that tracks the current keyboard layout and controls Razer lighting through OpenRazer.

## Features

- Layout-based scenes (`static`, `gradient_shift`, `breath`, `wave_sweep`)
- Event-driven layout detection on GNOME (`gsettings monitor`) and KDE Plasma (`org.kde.KeyboardLayouts` D-Bus signals) with polling fallback
- Automatic scene restore after USB/KVM disconnects via OpenRazer hotplug events
- Automatic OpenRazer daemon recovery if its hotplug worker stalls
- Fixed keys (persistent custom color per key)
- Keypress overlay effects (`reactive` / `ripple`) via `evdev`
- Automatic config reload on file changes
- GTK4 GUI (`razeru-linux-gui`) with color pickers and a visual fixed-keys editor

## System Requirements

Install with `apt`:

- `python3-openrazer`
- `python3-gi`
- `libglib2.0-bin` (provides `gdbus`)
- `gir1.2-gtk-4.0`
- `python3-venv`
- `python3-evdev`

OpenRazer must already detect your device.

## Installation

```bash
./scripts/install_user.sh
```

## Quick Checks

```bash
~/.venvs/razeru-linux/bin/razeru-linux --list-devices
~/.venvs/razeru-linux/bin/razeru-linux --dump-capabilities
~/.venvs/razeru-linux/bin/razeru-linux --print-layout
~/.venvs/razeru-linux/bin/razeru-linux --once --verbose
~/.venvs/razeru-linux/bin/razeru-linux --validate-config
~/.venvs/razeru-linux/bin/razeru-linux-gui
```

## GUI Overview

- `Layout Scene`: set scene/effect and primary/secondary colors for each layout
- `Key Press`: choose keypress effect color and blend mode (`max` / `replace`)
- `Fixed Keys`: paint specific keys in a 6x22 matrix, erase, or clear all
- `General`:
  - `Disable All Effects` keeps only static layout color
  - `Sync Mouse Lighting With Keyboard` applies layout color to mouse zones

## Configuration

After installation, config is located at:

```bash
~/.config/razeru-linux/config.toml
```

See the example config:

```bash
cat examples/config.toml
```

`poll_interval` is used as a fallback/health-check interval.
When an event watcher is active, polling is reduced to `max(1.0, poll_interval)`.

### Desktop environments

Set `backend = "auto"` (default) to select KDE Plasma automatically in both
Wayland and X11 sessions; GNOME and the existing X11 backend remain available.
Explicit modes are `kde`, `gnome`, `gsettings`, and `x11`.
The KDE backend uses the session D-Bus interface `org.kde.KeyboardLayouts`
at `org.kde.keyboard /Layouts`, with the modern `a(sss)` layout list API
(Plasma 6 target). It uses the layout's short XKB name, such as `us` or `ru`,
not the numeric index or translated/custom label. Variants of the same
short name share one scene on KDE.

On Kubuntu, configure the keyboard layouts in System Settings, then run:

```bash
gdbus call --session --dest org.kde.keyboard --object-path /Layouts --method org.kde.KeyboardLayouts.getLayout
gdbus call --session --dest org.kde.keyboard --object-path /Layouts --method org.kde.KeyboardLayouts.getLayoutsList
razeru-linux --print-layout
systemctl --user status razeru-linux
```

If auto detection is not correct, set `backend = "kde"` in
`~/.config/razeru-linux/config.toml` and restart the user service.
The GTK4 settings application is unchanged and does not require GNOME Shell.
The KDE implementation requires a running Plasma session and its session bus;
legacy Plasma D-Bus APIs with different signatures are not supported.

### Note About `evdev` Keypress Effects

If keypress effects are enabled, the process needs access to `/dev/input/event*`.
Usually this means running as a user in the `input` group.

## systemd --user

```bash
systemctl --user status razeru-linux
journalctl --user -u razeru-linux -f
systemctl --user restart razeru-linux
```

The installer binds `razeru-linux.service` to `graphical-session.target`, so the
daemon is restarted cleanly when the desktop session ends and starts again
(helpful for GNOME Remote Login / RDP session switches).

The GTK GUI also includes a `Restart Service` button that runs the same
`systemctl --user restart razeru-linux.service` command.

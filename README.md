# Razeru Linux

Razeru changes keyboard lighting when you switch layouts on Linux. It supports
Razer devices through OpenRazer and the Keychron K1 V6 ANSI RGB (K1XH4).
The optional K1 firmware runs lighting effects on the keyboard over USB and
Bluetooth, including after waking from sleep.

[Download v0.5.0](https://github.com/ndrco/Razeru-linux/releases/tag/v0.5.0) ·
[Changelog](CHANGELOG.md) · [Инструкция для Keychron на русском](firmware/keychron-k1-v6/README.md)

## Installation

Use Python 3.11 or later. Download `razeru_linux-0.5.0.tar.gz` and
`SHA256SUMS` from the release. Run `sha256sum --check --ignore-missing SHA256SUMS`
in the download directory and check that the archive is listed as OK.
On Ubuntu or Kubuntu, extract the archive, open a terminal in its root
directory and choose one installer command.

| Hardware | Command | What it does |
|---|---|---|
| Razer, with or without a Keychron | `./scripts/install_user.sh` | Installs the OpenRazer client and starts the Razeru user service. OpenRazer must already support your devices. |
| Keychron only | `./scripts/install_user.sh --keychron-only` | Skips the OpenRazer client and leaves the Razeru service disabled on a fresh install. |

The installer uses `apt` for dependencies and creates an editable Python
environment under `~/.venvs/razeru-linux`. Keep the source directory in place.
It preserves an existing `~/.config/razeru-linux/config.toml`. When upgrading,
close the previous GUI, rerun the installer and restart the user service if it
is running. Launch **Razeru Linux GUI** or run `~/.local/bin/razeru-linux-gui`.

The wheel provides the Python application, default configuration and graphics.
It requires the system libraries listed below. Use the source archive for the
desktop launcher, systemd installer and firmware build instructions.

## Keychron K1 V6 (K1XH4)

Razeru **0.5.0** is the Linux application version. **v2** is the optional
firmware for the **87-key ANSI RGB** K1 Version 6 only (`3434:0d10`).
Do not flash this image on ISO, JIS, White, Pro or Max keyboards. Export
your VIA assignments and macros and keep a matching factory image for
recovery. Updating the app does not flash the keyboard. Existing Razeru
v2 users can keep their firmware.

The release includes `keychron_k1_version_6_ansi_rgb_razeru.bin` and a separate
`razeru-k1-v6-ansi-rgb-v2-source.tar.xz` archive. The archive contains the
QMK source for this target and build instructions in `BUILD-RAZERU.md`.
Verify the firmware file with the same checksum command before flashing.

| Connection | Setup | Lighting |
|---|---|---|
| USB, factory VIA 12 firmware | Select Cable, enable **Devices → Keychron K1 V6 · USB VIA**, grant access and click Apply | Static hue and saturation from the layout's Primary Color. Adjust brightness on the keyboard. Black switches lighting off. |
| Bluetooth or USB, existing Razeru v1 | Enable the KDE indicator in **Devices** and leave both Keychron daemon outputs off | Scroll Lock off selects blue and on selects violet. |
| Bluetooth or USB, Razeru v2 | Enable the KDE indicator and the on-board profile checkbox, choose two layouts, click **Apply** in Cable mode and grant temporary USB VIA access if prompted | Both scenes, fixed keys and local keypress effects run on the K1 without a daemon. Until the first upload, colors match v1. |

For stock USB lighting or direct Scroll Lock control, enable the Razeru
service after a Keychron-only installation with
`systemctl --user enable --now razeru-linux.service`. On-board lighting with
KDE's indicator works without this service.

Stock USB control was tested with a K1 V6 ANSI RGB (3434:0d10, bcdDevice 1.00). In that mode the
application checks the Raw HID descriptor and VIA version before changing
lighting. It reads the result back and never sends a save command. Stopping
the daemon normally or disabling USB control restores the previous effect
if it is still under Razeru's control. `--once` leaves the color applied.
The USB access button uses a system authentication dialog to grant the
current user read/write access to the matching VIA node until unplugged.
VIA access also allows other programs running as that user to change the
keymap. The daemon itself runs without administrator privileges.

For Bluetooth, see the [Russian build, test and rollback guide](firmware/keychron-k1-v6/README.md).
The stock Bluetooth interface exposes keyboard LEDs. The custom keymap
is needed to turn that bit into RGB changes. With XKB `grp_led:scroll`,
the first layout clears Scroll Lock and all other layouts set it on **all**
keyboards in the session. On a K1 V6 ANSI RGB (K1XH4) running v2 under KDE
Wayland, US/RU wave scenes, 38 fixed keys and reactive highlights were
confirmed over USB and Bluetooth. The expected scene returned on the first
keypress after Bluetooth sleep.
`razeru-linux --check-keychron` reads the Linux indicator without contacting
OpenRazer or opening input devices.

Outside XKB, the optional `keychron_direct` output sets only the K1 V6
Scroll Lock LED for the layout named in `keychron_layout`. It needs the
custom firmware and write permission for that LED's sysfs brightness file.
Use one source of Scroll Lock signals at a time. Direct and USB VIA daemon
outputs are mutually exclusive. Leave stock USB control off with Razeru v2.

The optional `keychron_profile` checkbox only affects **Apply**. **Save** writes
the local TOML. The v2 firmware stores two copies of a 300-byte profile in EEPROM,
leaving 1,074 bytes for VIA macros. Export macros and key assignments before
upgrading. The app checks the firmware signature before uploading, verifies
the result and skips unchanged data. Set `keychron_primary` and
`keychron_alternate` to the scene names for Scroll Lock off and on (defaults
`us` and `ru`). Firmware restores the scene after sleep, retains Bluetooth
power saving and disables idle dimming during active USB use.

The two scene selectors keep their values when you scroll the Devices page.
If you select the same scene twice, **Apply** asks for confirmation before
saving. If USB is unavailable, the app saves your settings locally and shows
a warning. Connect the K1 in Cable mode and click **Apply** again to upload.

### Bluetooth timers on Razeru v2

Connect the K1 in Cable mode. In **Devices**, read the two Bluetooth timers
over USB. Reading fills the fields without changing the keyboard or enabling
writes. To change the timers, enable their **Apply** checkbox, set the two
intervals in seconds and click **Apply**. Both intervals run from the last
keypress. The backlight must turn off first (minimum 5 seconds). Sleep starts
at 60 seconds or later. A shorter existing sleep time, including 30 seconds,
cannot be restored through this command after a change.

The optional pair `keychron_bt_backlight_s` and `keychron_bt_sleep_s` in
`[devices]` enables timer uploads independently of lighting. Omit both to
preserve the device settings. **Save** only updates the local file. **Apply**
checks for changes and reads the values back after writing them. The firmware
and the active USB lighting timeout stay unchanged.

## Disabling OpenRazer

Clear **Devices → Enable OpenRazer in Razeru** and save. This also stops
mouse sync, evdev overlays, D-Bus hotplug monitoring, device polling and
daemon recovery. Existing configs default to OpenRazer enabled. For stock USB control only, set the following values in the existing
`[devices]` section and omit the two Bluetooth timer entries.

```toml
[devices]
openrazer = false
keychron_usb = true
keychron_profile = false
keychron_direct = false
keychron_layout = "ru"
```

The separate OpenRazer service can also serve a Razer mouse and other
applications. After saving, the stop and block button on **Devices** restarts
the running Razeru service and masks `openrazer-daemon.service` for the
current user. This prevents normal login and systemd D-Bus activation.
The buttons leave kernel HID drivers alone. To undo, use the unblock and
start button, then enable the integration again. Equivalent service commands
are `systemctl --user unmask openrazer-daemon.service` followed by
`systemctl --user start openrazer-daemon.service`.

## Supported desktops

- GNOME: existing gsettings backend.
- KDE Plasma 6: native session D-Bus backend, verified on Kubuntu with Python 3.14 and a Huntsman V2 Tenkeyless.
- X11: existing optional xkblayout-state backend.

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

The installer uses the following system packages on Ubuntu and Kubuntu.

- `python3-openrazer` for Razer devices only
- `acl` and `pkexec` for temporary USB VIA access
- `python3-gi`
- `libglib2.0-bin` (provides `gdbus`)
- `gir1.2-gtk-4.0`
- `python3-venv` and `python3-pip`
- `python3-evdev` for host-side keypress effects

OpenRazer must detect your Razer devices when that integration is enabled.

KDE indicator setup uses `kreadconfig6` and `kwriteconfig6`. The X11 backend
uses `xkblayout-state`.

## Quick Checks

Use `--check-keychron` to see the Linux Scroll Lock state. The `--once` command
requires a daemon output such as OpenRazer, stock USB VIA or direct Scroll Lock.
It does not upload an on-board profile.

```bash
~/.venvs/razeru-linux/bin/razeru-linux --list-devices
~/.venvs/razeru-linux/bin/razeru-linux --check-keychron
~/.venvs/razeru-linux/bin/razeru-linux --dump-capabilities
~/.venvs/razeru-linux/bin/razeru-linux --print-layout
~/.venvs/razeru-linux/bin/razeru-linux --once --verbose
~/.venvs/razeru-linux/bin/razeru-linux --validate-config
~/.venvs/razeru-linux/bin/razeru-linux-gui
```

## GUI overview

- **Layout Scene** selects layout effects, colors, direction and speed.
- **Fixed Keys** assigns or erases individual key colors in the 6 × 22 editor. The K1 firmware uses only the 87 positions present on the ANSI keyboard.
- **Key Press** controls the reactive or ripple overlay, color and blend mode.
- **Devices** controls OpenRazer, Keychron profiles, Bluetooth timers and the KDE indicator.
- **General** includes the static-only setting, mouse sync and host input options.

## Configuration

Settings live in `~/.config/razeru-linux/config.toml`. See the
[example configuration](examples/config.toml) for defaults.

`poll_interval` is used as a fallback/health-check interval.
When an event watcher is active, polling is reduced to `max(1.0, poll_interval)`.

### Desktop environments

Set `backend = "auto"` (default) to select KDE Plasma automatically in both
Wayland and X11 sessions. GNOME and the existing X11 backend remain available.
Explicit modes are `kde`, `gnome`, `gsettings`, and `x11`.
The KDE backend uses the session D-Bus interface `org.kde.KeyboardLayouts`
at `org.kde.keyboard /Layouts`, with the modern `a(sss)` layout list API
(Plasma 6 target). It uses the layout's short XKB name, such as `us` or `ru`. Variants of the same
short name share one scene on KDE.

On Kubuntu, configure the keyboard layouts in System Settings. These commands check the session and service.

```bash
gdbus call --session --dest org.kde.keyboard --object-path /Layouts --method org.kde.KeyboardLayouts.getLayout
gdbus call --session --dest org.kde.keyboard --object-path /Layouts --method org.kde.KeyboardLayouts.getLayoutsList
razeru-linux --print-layout
systemctl --user status razeru-linux
```

If auto detection is not correct, set `backend = "kde"` in
`~/.config/razeru-linux/config.toml` and restart the user service.
The GTK4 application works in Plasma without GNOME Shell. The KDE backend
requires a running Plasma 6 session and its session bus.

### Keypress effects

The K1 v2 firmware detects physical keypresses directly. Enable **Key Press → Enable Keypress Overlay** and upload the profile. The host input backend can stay off.

OpenRazer keypress overlays require both `[input] enabled = true` and
`[keypress] enabled = true`, with `[engine] disable_effects = false`.

This configuration monitors a Razer Huntsman keyboard.

```toml
[input]
enabled = true
backend = "evdev"
grab = false
devices = ["(?i)Huntsman"]

[keypress]
enabled = true
effect = "reactive"
blend_mode = "replace"
color = [255, 255, 255]
duration_ms = 450
radius = 8.0
```

These settings correspond to **General → Enable Input Backend** and
**Key Press → Enable Keypress Overlay**.

The process needs access to the relevant `/dev/input/event*` devices.
Check permissions and group membership first:

```bash
id
ls -l /dev/input/event*
journalctl --user -u razeru-linux -b --no-pager
```

OpenRazer udev rules may already grant access through the `plugdev` group.
This was verified on Kubuntu with a Razer Huntsman V2 Tenkeyless. Do not add
the user to the `input` group unnecessarily. Membership can grant access to raw
input events from other keyboards. Keep `grab = false` for normal desktop use.
A successful start logs `keypress input backend started: evdev devices=N`.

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

## Tests and licenses

Run `python3 -m unittest discover -s tests -v` from the source directory.
GTK tests use a graphical session. Native firmware tests use a C compiler and
a simulated keyboard. The suite does not write to connected keyboards.

The Linux app is distributed under the [MIT license](LICENSE). The Razeru
QMK keymap and native firmware test adapter use
[GPL-2.0-or-later](firmware/keychron-k1-v6/COPYING). The firmware source
bundle includes the pinned Keychron QMK tree and its build dependencies.

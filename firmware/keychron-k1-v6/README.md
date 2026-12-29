# Razeru v2 firmware for Keychron K1 V6

**K1XH4 only** — 87-key ANSI RGB, USB ID `3434:0d10`. Incompatible with ISO,
JIS, White, Pro and Max models. Stock VIA 12 firmware supports
[static USB lighting](../../README.md#keychron-k1-v6-k1xh4) without flashing.

## Installation

1. **Back up VIA key assignments and macros** in [Keychron Launcher](https://launcher.keychron.com/).
   Flashing can reset settings. Razeru v2 leaves 1,074 bytes for VIA macros.
   Keep the [factory image for K1 V6 ANSI RGB](https://www.keychron.com/pages/firmware-and-json-files-of-the-keychron-qmk-k-pro-and-k-max-series-keyboards) for recovery.
2. Download `keychron_k1_version_6_ansi_rgb_razeru.bin` and `SHA256SUMS` from
   [the same release](https://github.com/ndrco/Razeru-linux/releases/tag/v0.5.0).
   Run `sha256sum --check --ignore-missing SHA256SUMS` in the download directory.
   Proceed only if the firmware file is listed as `OK`.
3. Select **Cable**. Hold **Reset** under the space bar while connecting a USB
   data cable. Release when `lsusb` shows `342d:dfa0` (WB32 DFU).
4. Flash the verified binary with a WB32 DFU-compatible tool following the
   [Keychron K1 V6 instructions](https://github.com/Keychron/qmk_firmware/blob/57e682caa0a821e6de1b589e6f983f266151ab02/keyboards/keychron/k1_version_6/readme.md).
   Keep USB connected until flashing completes.

## Onboard lighting

1. In Razeru → **Devices**, enable the KDE layout indicator (`grp_led:scroll`).
   Disable **USB VIA** and direct Scroll Lock control.
2. Enable profile upload on **Apply**. Select one scene for the first layout
   (Scroll Lock off) and another for all remaining layouts (Scroll Lock on).
3. In **Cable** mode, click **Apply**, grant VIA access if prompted and wait
   for verification. **Save** only updates the local configuration.

Lighting runs on the keyboard over USB and Bluetooth without the Razeru service.
Profile changes require another **Apply** over USB. Bluetooth timer uploads
are independent. Changing either timer prevents restoring sleep below 60 seconds.

## Recovery

Flash the matching factory image using the same DFU procedure, then restore
VIA assignments and macros from the backup. A settings reset keeps the installed firmware.

## Optional build from source

The release source archive includes `BUILD-RAZERU.md`. For a Git build, install
[QMK build tools](https://docs.qmk.fm/getting_started_build_tools) with ARM GCC
and run from the Razeru repository root.

```bash
root="$PWD"
mkdir -p build/firmware/v2
git clone --filter=blob:none --no-checkout https://github.com/Keychron/qmk_firmware.git build/keychron-qmk
cd build/keychron-qmk
git checkout --detach 57e682caa0a821e6de1b589e6f983f266151ab02
git submodule update --init --depth 1 -- lib/chibios lib/chibios-contrib lib/lufa lib/printf
cp -R "$root/firmware/keychron-k1-v6/razeru" keyboards/keychron/k1_version_6/ansi/rgb/keymaps/
QMK_HOME="$PWD" make SKIP_GIT=yes keychron/k1_version_6/ansi/rgb:razeru
cp keychron_k1_version_6_ansi_rgb_razeru.bin "$root/build/firmware/v2/"
```

#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${HOME}/.venvs/razeru-linux"
CONFIG_DIR="${HOME}/.config/razeru-linux"
BIN_DIR="${HOME}/.local/bin"
SERVICE_DIR="${HOME}/.config/systemd/user"
ICON_DIR="${HOME}/.local/share/icons/hicolor/64x64/apps"
DESKTOP_DIR="${HOME}/.local/share/applications"
APP_ID="com.razeru.linux.gui"

case "${1:-}" in
  "") RAZER_PACKAGES=(python3-openrazer) ;;
  --keychron-only) RAZER_PACKAGES=() ;;
  *) echo "Usage: $0 [--keychron-only]" >&2; exit 2 ;;
esac

sudo apt update
sudo apt install -y \
  "${RAZER_PACKAGES[@]}" \
  acl \
  pkexec \
  python3-venv \
  python3-pip \
  python3-gi \
  libglib2.0-bin \
  gir1.2-gtk-4.0 \
  python3-evdev

python3 -m venv --system-site-packages "${VENV_DIR}"
"${VENV_DIR}/bin/python" -m pip install --upgrade pip setuptools wheel
"${VENV_DIR}/bin/python" -m pip install -e "${PROJECT_DIR}"

mkdir -p "${CONFIG_DIR}" "${BIN_DIR}" "${SERVICE_DIR}" "${ICON_DIR}" "${DESKTOP_DIR}"
if [[ ! -e "${CONFIG_DIR}/config.toml" ]]; then
  cp "${PROJECT_DIR}/examples/config.toml" "${CONFIG_DIR}/config.toml"
  if [[ "${1:-}" == --keychron-only ]]; then
    sed -i 's/^openrazer = true$/openrazer = false/' "${CONFIG_DIR}/config.toml"
  fi
fi
ln -sf "${VENV_DIR}/bin/razeru-linux" "${BIN_DIR}/razeru-linux"
ln -sf "${VENV_DIR}/bin/razeru-linux-gui" "${BIN_DIR}/razeru-linux-gui"
install -m 0644 "${PROJECT_DIR}/assets/razeru-linux.png" "${ICON_DIR}/razeru-linux.png"

cat > "${DESKTOP_DIR}/razeru-linux-gui.desktop" <<DESKTOP
[Desktop Entry]
Version=1.0
Type=Application
Name=Razeru Linux GUI
Comment=OpenRazer and Keychron layout indicator settings
Exec=${VENV_DIR}/bin/razeru-linux-gui
Icon=${ICON_DIR}/razeru-linux.png
Terminal=false
Categories=Utility;Settings;
StartupWMClass=razeru-linux-gui
DESKTOP

cp "${DESKTOP_DIR}/razeru-linux-gui.desktop" "${DESKTOP_DIR}/${APP_ID}.desktop"
update-desktop-database "${DESKTOP_DIR}" >/dev/null 2>&1 || true

cat > "${SERVICE_DIR}/razeru-linux.service" <<SERVICE
[Unit]
Description=Keyboard layout indicator
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=%h/.venvs/razeru-linux/bin/razeru-linux
Restart=on-failure
RestartSec=1

[Install]
WantedBy=graphical-session.target
SERVICE

systemctl --user daemon-reload
if [[ "${1:-}" == --keychron-only ]]; then
  printf 'Existing settings and services are preserved. KDE Scroll Lock needs no daemon.\n'
  printf 'Check Keychron:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --check-keychron"
  printf 'After enabling USB VIA or direct Scroll Lock in the GUI:\n  systemctl --user enable --now razeru-linux.service\n'
else
  systemctl --user enable --now razeru-linux.service
fi

echo
printf 'Installed.\n\n'
printf 'Check devices:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --list-devices"
printf 'Check current layout:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --print-layout"
printf 'Run once verbosely:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --once --verbose"
printf 'Open settings GUI:\n  %s\n' "${VENV_DIR}/bin/razeru-linux-gui"
printf 'Logs:\n  %s\n' 'journalctl --user -u razeru-linux -f'

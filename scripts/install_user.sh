#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${HOME}/.venvs/razer-layout-indicator"
CONFIG_DIR="${HOME}/.config/razer-layout-indicator"
BIN_DIR="${HOME}/.local/bin"
SERVICE_DIR="${HOME}/.config/systemd/user"

sudo apt update
sudo apt install -y python3-openrazer python3-venv python3-pip python3-gi

python3 -m venv --system-site-packages "${VENV_DIR}"
"${VENV_DIR}/bin/python" -m pip install --upgrade pip setuptools wheel
"${VENV_DIR}/bin/python" -m pip install -e "${PROJECT_DIR}"

mkdir -p "${CONFIG_DIR}" "${BIN_DIR}" "${SERVICE_DIR}"
cp -n "${PROJECT_DIR}/examples/config.toml" "${CONFIG_DIR}/config.toml" || true
ln -sf "${VENV_DIR}/bin/razer-layout-indicator" "${BIN_DIR}/razer-layout-indicator"

cat > "${SERVICE_DIR}/razer-layout-indicator.service" <<SERVICE
[Unit]
Description=Razer layout indicator
After=default.target

[Service]
Type=simple
ExecStart=%h/.venvs/razer-layout-indicator/bin/razer-layout-indicator
Restart=always
RestartSec=1

[Install]
WantedBy=default.target
SERVICE

systemctl --user daemon-reload
systemctl --user enable --now razer-layout-indicator.service

echo
printf 'Installed.\n\n'
printf 'Check devices:\n  %s\n' "${VENV_DIR}/bin/razer-layout-indicator --list-devices"
printf 'Check current layout:\n  %s\n' "${VENV_DIR}/bin/razer-layout-indicator --print-layout"
printf 'Run once verbosely:\n  %s\n' "${VENV_DIR}/bin/razer-layout-indicator --once --verbose"
printf 'Logs:\n  %s\n' 'journalctl --user -u razer-layout-indicator -f'

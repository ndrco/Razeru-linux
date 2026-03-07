#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="${HOME}/.venvs/razeru-linux"
CONFIG_DIR="${HOME}/.config/razeru-linux"
BIN_DIR="${HOME}/.local/bin"
SERVICE_DIR="${HOME}/.config/systemd/user"

sudo apt update
sudo apt install -y python3-openrazer python3-venv python3-pip python3-gi

python3 -m venv --system-site-packages "${VENV_DIR}"
"${VENV_DIR}/bin/python" -m pip install --upgrade pip setuptools wheel
"${VENV_DIR}/bin/python" -m pip install -e "${PROJECT_DIR}"

mkdir -p "${CONFIG_DIR}" "${BIN_DIR}" "${SERVICE_DIR}"
cp -n "${PROJECT_DIR}/examples/config.toml" "${CONFIG_DIR}/config.toml" || true
ln -sf "${VENV_DIR}/bin/razeru-linux" "${BIN_DIR}/razeru-linux"

cat > "${SERVICE_DIR}/razeru-linux.service" <<SERVICE
[Unit]
Description=Razer layout indicator
After=default.target

[Service]
Type=simple
ExecStart=%h/.venvs/razeru-linux/bin/razeru-linux
Restart=always
RestartSec=1

[Install]
WantedBy=default.target
SERVICE

systemctl --user daemon-reload
systemctl --user enable --now razeru-linux.service

echo
printf 'Installed.\n\n'
printf 'Check devices:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --list-devices"
printf 'Check current layout:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --print-layout"
printf 'Run once verbosely:\n  %s\n' "${VENV_DIR}/bin/razeru-linux --once --verbose"
printf 'Logs:\n  %s\n' 'journalctl --user -u razeru-linux -f'

"""Explicit, user-initiated desktop changes. Never run these on daemon startup."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

from .config import DEFAULT_CONFIG_PATH
from .keychron_usb import find_via
from .layout_backend import KDE_INTERFACE, KDE_PATH, KDE_SERVICE, LayoutBackend

GROUP_LED = "grp_led:scroll"
KDE_BACKUP = DEFAULT_CONFIG_PATH.with_name("kde-scroll-lock.json")
RAZER_UNIT = "openrazer-daemon.service"


def request_via_access() -> None:
    """Grant access only to the current USB VIA node, until it disappears."""
    devices = find_via()
    if not devices:
        raise RuntimeError(
            "K1 V6 недоступна по USB. Подключи клавиатуру кабелем с передачей данных "
            "и переведи переключатель в положение Cable."
        )
    if len(devices) != 1:
        raise RuntimeError("Обнаружено несколько K1 V6. Оставь подключённой по USB только одну.")
    node = Path("/dev") / devices[0].name
    if os.access(node, os.R_OK | os.W_OK):
        return
    try:
        subprocess.run(
            ["pkexec", "--disable-internal-agent", "/usr/bin/setfacl",
             "-m", f"u:{os.getuid()}:rw", str(node)],
            check=True, timeout=120,
        )
    except subprocess.SubprocessError as exc:
        raise RuntimeError("Доступ к USB VIA не получен. Проверь подключение и разреши доступ.") from exc
    if not os.access(node, os.R_OK | os.W_OK):
        raise RuntimeError("Нет доступа к USB VIA.")


def _run(*args: str) -> str:
    result = subprocess.run(args, text=True, capture_output=True, timeout=15)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{args[0]} exited {result.returncode}")
    return result.stdout.strip()


def switch_openrazer_service(enabled: bool) -> None:
    # A plain stop/disable still allows D-Bus activation. A user mask keeps
    # existing enablement links intact and never unloads kernel drivers.
    if enabled:
        _run("systemctl", "--user", "unmask", RAZER_UNIT)
        _run("systemctl", "--user", "start", RAZER_UNIT)
    else:
        _run("systemctl", "--user", "mask", "--now", RAZER_UNIT)


def _read_layout(key: str) -> str | None:
    value = _run("kreadconfig6", "--file", "kxkbrc", "--group", "Layout",
                 "--key", key, "--default", "__unset__")
    return None if value == "__unset__" else value


def _write_layout(key: str, value: str | None, *, notify: bool = False) -> None:
    args = ["kwriteconfig6", "--file", "kxkbrc", "--group", "Layout", "--key", key]
    if notify:
        args.append("--notify")
    _run(*args, "--delete" if value is None else value)


def _set_options(options: str | None, reset: str | None, previous: str | None) -> None:
    if reset == _read_layout("ResetOldOptions"):
        _write_layout("Options", options, notify=True)
        return
    _write_layout("Options", options)
    try:
        # Notify on the final write only. KWin reads both entries together.
        _write_layout("ResetOldOptions", reset, notify=True)
    except Exception:
        _write_layout("Options", previous, notify=True)
        raise


def set_kde_scroll_lock(enabled: bool, backup: Path = KDE_BACKUP) -> None:
    # KWin resets to group 0 on reconfiguration. Keep the current group.
    from gi.repository import Gio, GLib

    index = LayoutBackend._kde_call("getLayout", "(u)")
    _update_kde_options(enabled, backup)
    if index and LayoutBackend._kde_call("getLayout", "(u)") == 0:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(KDE_SERVICE, KDE_PATH, KDE_INTERFACE, "setLayout",
                      GLib.Variant("(u)", (index,)), GLib.VariantType.new("(b)"),
                      Gio.DBusCallFlags.NO_AUTO_START, 1500, None)


def _update_kde_options(enabled: bool, backup: Path) -> None:
    """Preserve inherited shortcuts and restore the old settings when possible."""
    reset = _read_layout("ResetOldOptions")
    options = _read_layout("Options")
    explicit = (reset or "").lower() in {"true", "1", "yes", "on"}
    effective = (options or "") if explicit else os.environ.get("XKB_DEFAULT_OPTIONS", "")
    values = [value for value in effective.split(",") if value]
    if enabled == (GROUP_LED in values):
        return

    if enabled:
        updated = ",".join([*values, GROUP_LED])
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(json.dumps({"options": options, "reset": reset, "updated": updated}))
        _set_options(updated, "true", options)
    else:
        saved = json.loads(backup.read_text()) if backup.exists() else {}
        if explicit and options == saved.get("updated"):
            _set_options(saved["options"], saved["reset"], options)
        else:
            # Other settings may have changed since activation.
            updated = ",".join(value for value in values if value != GROUP_LED)
            _set_options(updated, "true", options)
        backup.unlink(missing_ok=True)

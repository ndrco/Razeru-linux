from __future__ import annotations

import argparse
import os
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import threading
from typing import Callable, Dict, Optional, Tuple

import gi

from . import RESOURCE_ROOT, __version__
from .config import (
    AppConfig,
    DEFAULT_CONFIG_PATH,
    KeychronTimers,
    SceneConfig,
    load_config,
    save_config,
)
from .keymap import MATRIX_COLS, MATRIX_ROWS, format_fixed_key_id, matrix_pos_to_label
from .desktop import request_via_access, set_kde_scroll_lock, switch_openrazer_service
from .keychron import find_leds, led_status
from .keychron_profile import EFFECTS, encode_profile, read_timers, upload_profile
from .keychron_usb import find_via

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

Color = Tuple[int, int, int]
APP_ID = "com.razeru.linux.gui"
APP_PRGNAME = "razeru-linux-gui"
APP_DISPLAY_NAME = "Razeru Linux GUI"
APP_ICON_NAME = "razeru-linux"
SYSTEMD_SERVICE_NAME = "razeru-linux.service"
ABOUT_IMAGE_PATH = RESOURCE_ROOT / "assets" / "about.png"


def _register_local_app_icon() -> None:
    display = Gdk.Display.get_default()
    if display is None:
        return
    icon_theme = Gtk.IconTheme.get_for_display(display)
    icon_dir = RESOURCE_ROOT / "assets"
    if icon_dir.exists():
        icon_theme.add_search_path(str(icon_dir))


def _rgb_to_rgba(color: Color) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    rgba.red = float(color[0]) / 255.0
    rgba.green = float(color[1]) / 255.0
    rgba.blue = float(color[2]) / 255.0
    rgba.alpha = 1.0
    return rgba


def _rgba_to_rgb(rgba: Gdk.RGBA) -> Color:
    return (
        max(0, min(255, int(round(rgba.red * 255.0)))),
        max(0, min(255, int(round(rgba.green * 255.0)))),
        max(0, min(255, int(round(rgba.blue * 255.0)))),
    )


def _new_color_picker(initial: Color) -> Gtk.Widget:
    # GTK 4.10+ API
    if hasattr(Gtk, "ColorDialogButton") and hasattr(Gtk, "ColorDialog"):
        dialog = Gtk.ColorDialog()
        button = Gtk.ColorDialogButton(dialog=dialog)
        button.set_rgba(_rgb_to_rgba(initial))
        return button

    # Fallback for older GTK4
    button = Gtk.ColorButton()
    button.set_rgba(_rgb_to_rgba(initial))
    return button


def _set_picker_color(widget: Gtk.Widget, color: Color) -> None:
    rgba = _rgb_to_rgba(color)
    if hasattr(widget, "set_rgba"):
        widget.set_rgba(rgba)
    else:
        widget.set_property("rgba", rgba)


def _get_picker_color(widget: Gtk.Widget) -> Color:
    if hasattr(widget, "get_rgba"):
        rgba = widget.get_rgba()
    else:
        rgba = widget.get_property("rgba")
    if rgba is None:
        return (0, 0, 0)
    return _rgba_to_rgb(rgba)


def _fg_for_bg(color: Color) -> str:
    # Relative luminance heuristic for readable text color.
    luminance = (0.299 * color[0]) + (0.587 * color[1]) + (0.114 * color[2])
    return "#111111" if luminance >= 160 else "#f0f0f0"


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, config_path: Path):
        super().__init__(application=app, title=APP_DISPLAY_NAME)
        self.set_default_size(980, 720)
        _register_local_app_icon()
        self.set_icon_name(APP_ICON_NAME)
        self.config_path = config_path
        self.config = load_config(config_path)

        self._key_labels: Dict[Tuple[int, int], str] = matrix_pos_to_label()
        self._key_buttons: Dict[Tuple[int, int], Gtk.Button] = {}
        self._key_css_provider = Gtk.CssProvider()

        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                self._key_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        self.notebook = Gtk.Notebook()
        self.notebook.set_hexpand(True)
        self.notebook.set_vexpand(True)
        root.append(self.notebook)

        self._build_layout_tab()
        self._build_fixed_keys_tab()
        self._build_keypress_tab()
        self._build_devices_tab()
        self._build_general_tab()

        button_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.button_row = button_row
        root.append(button_row)

        reload_btn = Gtk.Button(label="Reload")
        reload_btn.connect("clicked", self._on_reload_clicked)
        button_row.append(reload_btn)

        save_btn = Gtk.Button(label="Save")
        save_btn.connect("clicked", self._on_save_clicked)
        button_row.append(save_btn)

        apply_btn = Gtk.Button(label="Apply")
        apply_btn.connect("clicked", self._on_apply_clicked)
        button_row.append(apply_btn)

        self.test_btn = Gtk.Button(label="Test")
        self.test_btn.connect("clicked", self._on_test_clicked)
        button_row.append(self.test_btn)

        self.restart_service_btn = Gtk.Button(label="Restart Service")
        self.restart_service_btn.connect("clicked", self._on_restart_service_clicked)
        button_row.append(self.restart_service_btn)

        self.status_label = Gtk.Label(xalign=0.0)
        self.status_label.set_wrap(True)
        root.append(self.status_label)

        self._load_into_widgets(self.config)
        self._set_status(f"Loaded: {self.config_path}")

    def _set_status(self, text: str) -> None:
        self.status_label.set_text(text)

    def _warn(self, title: str, detail: str, *, proceed: Callable[[], None] | None = None) -> None:
        # Gtk.MessageDialog is also available on GTK 4 releases before 4.10.
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, destroy_with_parent=True,
            message_type=Gtk.MessageType.WARNING, text=title, secondary_text=detail,
        )
        if proceed:
            dialog.add_button("Вернуться к настройкам", Gtk.ResponseType.CANCEL)
            dialog.add_button("Всё равно применить", Gtk.ResponseType.ACCEPT)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
        else:
            dialog.add_button("Закрыть", Gtk.ResponseType.CLOSE)
            dialog.set_default_response(Gtk.ResponseType.CLOSE)

        def respond(window, response):
            window.destroy()
            if proceed and response == Gtk.ResponseType.ACCEPT:
                proceed()

        dialog.connect("response", respond)
        dialog.present()

    @staticmethod
    def _new_grid() -> Gtk.Grid:
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        grid.set_margin_top(8)
        grid.set_margin_bottom(8)
        grid.set_margin_start(8)
        grid.set_margin_end(8)
        return grid

    @staticmethod
    def _attach_labeled(grid: Gtk.Grid, row: int, label: str, widget: Gtk.Widget) -> None:
        caption = Gtk.Label(label=label, xalign=0.0)
        grid.attach(caption, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)

    def _build_about_panel(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        box.set_hexpand(True)

        picture = Gtk.Picture()
        if ABOUT_IMAGE_PATH.exists():
            picture.set_filename(str(ABOUT_IMAGE_PATH))
        else:
            picture.set_icon_name(APP_ICON_NAME)
        picture.set_size_request(280, 280)
        picture.set_can_shrink(True)
        if hasattr(Gtk, "ContentFit"):
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.set_opacity(0.68)

        about_text = Gtk.Label(
            xalign=0.0,
            yalign=1.0,
            selectable=True,
        )
        # Keep explicit line breaks only; avoid auto-wrap splitting lines mid-phrase.
        about_text.set_wrap(False)
        about_text.set_markup(
            "<b>About</b>\n"
            f"{APP_DISPLAY_NAME} v{__version__}\n"
            "Layout lighting for OpenRazer and Keychron\n"
            "NDR Co. It's far, far away in the north\n"
            "ndrco@yahoo.com\n"
            "2026"
        )
        about_text.set_halign(Gtk.Align.START)
        about_text.set_valign(Gtk.Align.END)
        box.append(about_text)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        box.append(spacer)

        picture.set_halign(Gtk.Align.END)
        picture.set_valign(Gtk.Align.END)
        box.append(picture)
        return box

    def _build_layout_tab(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        grid = self._new_grid()
        box.append(grid)

        self.layout_combo = Gtk.ComboBoxText()
        self.layout_combo.connect("changed", self._on_layout_changed)
        self._attach_labeled(grid, 0, "Layout", self.layout_combo)

        self.scene_effect_combo = Gtk.ComboBoxText()
        for effect in EFFECTS:
            self.scene_effect_combo.append_text(effect)
        self._attach_labeled(grid, 1, "Scene Effect", self.scene_effect_combo)

        self.scene_primary_picker = _new_color_picker((64, 64, 255))
        self._attach_labeled(grid, 2, "Primary Color", self.scene_primary_picker)

        self.scene_secondary_enabled = Gtk.CheckButton(label="Use Secondary Color")
        grid.attach(self.scene_secondary_enabled, 0, 3, 2, 1)

        self.scene_secondary_picker = _new_color_picker((0, 0, 0))
        self._attach_labeled(grid, 4, "Secondary Color", self.scene_secondary_picker)

        self.scene_speed_spin = Gtk.SpinButton.new_with_range(0.0, 8.0, 0.05)
        self.scene_speed_spin.set_digits(2)
        self._attach_labeled(grid, 5, "Speed", self.scene_speed_spin)

        self.scene_direction_combo = Gtk.ComboBoxText()
        self.scene_direction_combo.append_text("left_to_right")
        self.scene_direction_combo.append_text("right_to_left")
        self._attach_labeled(grid, 6, "Direction", self.scene_direction_combo)

        update_btn = Gtk.Button(label="Update Current Layout Scene")
        update_btn.connect("clicked", self._on_update_layout_scene_clicked)
        box.append(update_btn)

        hint = Gtk.Label(
            label="При выборе другой раскладки правки сохраняются в окне. Для записи нажми Save или Apply.",
            xalign=0.0,
        )
        box.append(hint)

        self.notebook.append_page(box, Gtk.Label(label="Layout Scene"))

    def _build_fixed_keys_tab(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        controls = self._new_grid()
        box.append(controls)

        self.fixed_color_picker = _new_color_picker((255, 255, 255))
        self._attach_labeled(controls, 0, "Paint Color", self.fixed_color_picker)

        self.fixed_erase_mode = Gtk.CheckButton(label="Erase Mode")
        controls.attach(self.fixed_erase_mode, 0, 1, 2, 1)

        clear_btn = Gtk.Button(label="Clear All Fixed Keys")
        clear_btn.connect("clicked", self._on_clear_fixed_keys_clicked)
        controls.attach(clear_btn, 0, 2, 2, 1)

        hint = Gtk.Label(
            label="Клик по клавише: покрасить в выбранный цвет (или стереть в режиме Erase).",
            xalign=0.0,
        )
        box.append(hint)

        keyboard_grid = Gtk.Grid(column_spacing=2, row_spacing=2)
        keyboard_grid.set_halign(Gtk.Align.START)
        for row in range(MATRIX_ROWS):
            for col in range(MATRIX_COLS):
                label = self._key_labels.get((row, col), "")
                button = Gtk.Button(label=label)
                button.set_size_request(44, 30)
                button.set_hexpand(False)

                class_name = f"k-r{row}-c{col}"
                button.add_css_class("fixed-key-cell")
                button.add_css_class(class_name)

                if not label:
                    button.set_sensitive(False)
                    button.add_css_class("flat")
                else:
                    button.connect("clicked", self._on_fixed_key_clicked, row, col)
                    button.set_tooltip_text(format_fixed_key_id(row, col))
                keyboard_grid.attach(button, col, row, 1, 1)
                self._key_buttons[(row, col)] = button

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(keyboard_grid)
        scroller.set_vexpand(True)
        box.append(scroller)

        self.fixed_keys_preview = Gtk.TextView(editable=False, monospace=True)
        self.fixed_keys_preview.set_wrap_mode(Gtk.WrapMode.NONE)

        preview_scroller = Gtk.ScrolledWindow()
        preview_scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        preview_scroller.set_child(self.fixed_keys_preview)
        preview_scroller.set_min_content_height(140)
        preview_scroller.set_max_content_height(140)
        preview_scroller.set_vexpand(False)
        box.append(preview_scroller)

        self.notebook.append_page(box, Gtk.Label(label="Fixed Keys"))

    def _build_keypress_tab(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        grid = self._new_grid()
        box.append(grid)

        self.keypress_enabled_check = Gtk.CheckButton(label="Enable Keypress Overlay")
        grid.attach(self.keypress_enabled_check, 0, 0, 2, 1)

        self.keypress_effect_combo = Gtk.ComboBoxText()
        self.keypress_effect_combo.append_text("reactive")
        self.keypress_effect_combo.append_text("ripple")
        self._attach_labeled(grid, 1, "Effect", self.keypress_effect_combo)

        self.keypress_blend_combo = Gtk.ComboBoxText()
        self.keypress_blend_combo.append_text("max")
        self.keypress_blend_combo.append_text("replace")
        self._attach_labeled(grid, 2, "Blend Mode", self.keypress_blend_combo)

        self.keypress_color_picker = _new_color_picker((255, 255, 255))
        self._attach_labeled(grid, 3, "Color", self.keypress_color_picker)

        self.keypress_duration_spin = Gtk.SpinButton.new_with_range(1, 5000, 10)
        self._attach_labeled(grid, 4, "Duration (ms)", self.keypress_duration_spin)

        self.keypress_radius_spin = Gtk.SpinButton.new_with_range(1.0, 40.0, 0.5)
        self.keypress_radius_spin.set_digits(1)
        self._attach_labeled(grid, 5, "Radius", self.keypress_radius_spin)

        self.notebook.append_page(box, Gtk.Label(label="Key Press"))

    def _build_devices_tab(self) -> None:
        grid = self._new_grid()
        scroller = Gtk.ScrolledWindow()
        scroller.set_child(grid)
        self.notebook.append_page(scroller, Gtk.Label(label="Devices"))

        def note(row: int, text: str) -> None:
            label = Gtk.Label(label=text, xalign=0.0, wrap=True)
            label.set_max_width_chars(96)
            grid.attach(label, 0, row, 2, 1)

        self.openrazer_check = Gtk.CheckButton(label="Enable OpenRazer in Razeru")
        self.openrazer_check.connect("toggled", self._update_device_controls)
        grid.attach(self.openrazer_check, 0, 0, 2, 1)
        note(1, "Save / Apply управляет интеграцией, включая мышь, эффекты нажатий и восстановление службы. "
             "Кнопки ниже сразу меняют службу OpenRazer для всех приложений пользователя.")
        self.mask_btn = Gtk.Button(label="Остановить и заблокировать OpenRazer")
        self.mask_btn.connect("clicked", self._on_service_switch, False)
        self.unmask_btn = Gtk.Button(label="Разблокировать и запустить OpenRazer")
        self.unmask_btn.connect("clicked", self._on_service_switch, True)
        grid.attach(self.mask_btn, 0, 2, 1, 1)
        grid.attach(self.unmask_btn, 1, 2, 1, 1)
        grid.attach(Gtk.Separator(), 0, 3, 2, 1)

        self.usb_check = Gtk.CheckButton(label="Keychron K1 V6 · USB VIA")
        self.usb_check.connect("toggled", self._update_device_controls)
        grid.attach(self.usb_check, 0, 4, 1, 1)
        access = Gtk.Button(label="Разрешить USB VIA до отключения кабеля")
        access.connect("clicked", self._on_usb_access)
        grid.attach(access, 1, 4, 1, 1)
        note(5, "Режим Cable со штатной прошивкой. Для каждой раскладки используется основной "
             "цвет из Layout Scene. Яркость регулируется на клавиатуре. "
             "Кнопка доступа вызывает системный диалог для интерфейса VIA.")
        self.led_label = Gtk.Label(xalign=0.0, selectable=True, wrap=True)
        grid.attach(self.led_label, 0, 6, 2, 1)
        refresh = Gtk.Button(label="Проверить USB VIA и Scroll Lock в Linux")
        refresh.connect("clicked", self._refresh_keychron)
        grid.attach(refresh, 0, 7, 1, 1)
        grid.attach(Gtk.Separator(), 0, 8, 2, 1)
        self.profile_check = Gtk.CheckButton(label="Keychron K1 V6 · записывать профиль в клавиатуру по Apply")
        self.profile_check.connect("toggled", self._update_device_controls)
        grid.attach(self.profile_check, 0, 9, 2, 1)
        # A closed ComboBoxText consumes wheel events as selection changes.
        # DropDown lets the Devices page scroll without changing either scene.
        self.primary_combo = Gtk.DropDown()
        self.alternate_combo = Gtk.DropDown()
        self._attach_labeled(grid, 10, "Первая раскладка · Scroll Lock выключен", self.primary_combo)
        self._attach_labeled(grid, 11, "Остальные · Scroll Lock включён", self.alternate_combo)
        note(12, "Нужна прошивка Razeru v2. Подключи K1 в режиме Cable и нажми Apply. "
             "При необходимости откроется системный диалог доступа к USB VIA до отключения кабеля. "
             "Обе сцены, Fixed Keys и Key Press останутся в памяти K1 и будут работать по Bluetooth. "
             "Save сохраняет настройки только на компьютере.")
        grid.attach(Gtk.Separator(), 0, 13, 2, 1)
        self.timers_check = Gtk.CheckButton(label="Записывать таймауты Bluetooth по Apply")
        self.timers_check.connect("toggled", self._update_device_controls)
        grid.attach(self.timers_check, 0, 14, 1, 1)
        self.read_timers_btn = Gtk.Button(label="Считать таймауты из K1 по USB")
        self.read_timers_btn.connect("clicked", self._on_read_timers)
        grid.attach(self.read_timers_btn, 1, 14, 1, 1)
        self.backlight_spin = Gtk.SpinButton.new_with_range(5, 65534, 1)
        self.sleep_spin = Gtk.SpinButton.new_with_range(30, 65535, 1)
        for spin in (self.backlight_spin, self.sleep_spin):
            spin.set_numeric(True)
        self._attach_labeled(grid, 15, "До гашения подсветки (с)", self.backlight_spin)
        self._attach_labeled(grid, 16, "До перехода в сон (с)", self.sleep_spin)
        note(17, "До чтения из K1 показаны настройки с ПК или пример. Оба интервала считаются "
             "от последнего нажатия. Гашение от 5 с, сон от 60 с и обязательно позже гашения. "
             "Вернуть сон короче минуты через Apply не получится. Без флажка таймауты K1 не изменятся.")
        grid.attach(Gtk.Separator(), 0, 18, 2, 1)
        note(19, "Индикатор KDE для обеих версий прошивки работает без фонового приложения. "
             "Кнопки сразу меняют grp_led:scroll для всех клавиатур в сеансе.")
        self.kde_on = Gtk.Button(label="Включить индикатор в KDE")
        self.kde_off = Gtk.Button(label="Отключить индикатор в KDE")
        self.kde_on.connect("clicked", self._on_kde_switch, True)
        self.kde_off.connect("clicked", self._on_kde_switch, False)
        grid.attach(self.kde_on, 0, 20, 1, 1)
        grid.attach(self.kde_off, 1, 20, 1, 1)
        grid.attach(Gtk.Separator(), 0, 21, 2, 1)
        self.direct_check = Gtk.CheckButton(label="Управлять Scroll Lock напрямую через Razeru")
        self.direct_check.connect("toggled", self._update_device_controls)
        grid.attach(self.direct_check, 0, 22, 2, 1)
        self.alternate_entry = Gtk.Entry()
        self._attach_labeled(grid, 23, "Раскладка для включения Scroll Lock", self.alternate_entry)
        note(24, "Запасной режим без grp_led:scroll. Требуются доступ на запись к индикатору Keychron "
             "и работающий Razeru. Введи код раскладки, например ru, и нажми Apply.")

    def _refresh_keychron(self, _widget=None) -> None:
        lines = [led_status(led) for led in find_leds()]
        for path in find_via():
            node = Path("/dev") / path.name
            access = "доступ есть" if os.access(node, os.R_OK | os.W_OK) else "нужен доступ"
            lines.append(f"USB VIA · {node} · {access}")
        self.led_label.set_text("\n".join(lines) or "Keychron K1 V6 не найдена")

    def _on_usb_access(self, _widget) -> None:
        self._run_desktop_change(request_via_access, "Доступ к USB VIA есть. Выбери режим и нажми Apply.")

    def _show_timers(self, timers: KeychronTimers) -> None:
        self.backlight_spin.set_value(timers.backlight_s)
        self.sleep_spin.set_value(timers.sleep_s)

    def _on_read_timers(self, _widget) -> None:
        def fetch() -> str:
            request_via_access()
            timers = read_timers()
            GLib.idle_add(self._show_timers, timers)
            message = f"Считано из K1. Гашение через {timers.backlight_s} с, сон через {timers.sleep_s} с."
            if timers.sleep_s < 60:
                message += " Чтобы сохранить такой сон, оставь запись таймаутов выключенной."
            return message

        self._set_status("Читаю таймауты Bluetooth из K1 по USB…")
        self._run_desktop_change(fetch)

    def _update_device_controls(self, _widget=None) -> None:
        enabled = self.openrazer_check.get_active()
        self.mask_btn.set_sensitive(not enabled and not self.config.devices.openrazer
                                    and self.config_path == DEFAULT_CONFIG_PATH)
        self.mask_btn.set_tooltip_text("Сначала отключи интеграцию и сохрани основной конфиг.")
        self.sync_mouse_check.set_sensitive(enabled)
        self.device_regex_entry.set_sensitive(enabled)
        self.input_enabled_check.set_sensitive(enabled)
        profile = self.profile_check.get_active()
        timers = self.timers_check.get_active()
        self.usb_check.set_sensitive(not self.direct_check.get_active() and not profile and not timers)
        self.timers_check.set_sensitive(not self.usb_check.get_active())
        self.read_timers_btn.set_sensitive(not self.usb_check.get_active())
        self.backlight_spin.set_sensitive(timers)
        self.sleep_spin.set_sensitive(timers)
        self.profile_check.set_sensitive(not self.usb_check.get_active())
        self.primary_combo.set_sensitive(profile)
        self.alternate_combo.set_sensitive(profile)
        self.direct_check.set_sensitive(not self.usb_check.get_active())
        self.alternate_entry.set_sensitive(self.direct_check.get_active())
        self.kde_on.set_sensitive(not self.direct_check.get_active()
                                  and not self.config.devices.keychron_direct)

    def _run_desktop_change(
        self, action, success: str = "", failure: str = "Ошибка", *, error_title: str = "",
    ) -> None:
        self.notebook.set_sensitive(False)
        self.button_row.set_sensitive(False)

        def done(message: str, failed: bool = False) -> bool:
            self.notebook.set_sensitive(True)
            self.button_row.set_sensitive(True)
            self._refresh_keychron()
            self._set_status(message)
            if failed and error_title:
                self._warn(error_title, f"{message}\n\nПосле устранения проблемы нажми Apply ещё раз.")
            return False

        def run() -> None:
            try:
                result = action()
                GLib.idle_add(done, success or result)
            except Exception as exc:
                GLib.idle_add(done, f"{failure}. {exc}", True)

        threading.Thread(target=run, daemon=True).start()

    def _on_kde_switch(self, _widget, enabled: bool) -> None:
        self._run_desktop_change(
            lambda: set_kde_scroll_lock(enabled),
            "Настройка KDE обновлена. Проверь Scroll Lock при смене раскладки.",
        )

    def _on_service_switch(self, _widget, enabled: bool) -> None:
        def change() -> None:
            if not enabled:
                if load_config(self.config_path).devices.openrazer:
                    raise ValueError("Сначала отключи OpenRazer в конфигурации Razeru")
                # Drop the old client even if config reloading was disabled.
                subprocess.run(["systemctl", "--user", "try-restart", SYSTEMD_SERVICE_NAME],
                               timeout=15, check=True)
            switch_openrazer_service(enabled)

        self._run_desktop_change(
            change, "OpenRazer запущен" if enabled else "OpenRazer остановлен и заблокирован",
        )

    def _build_general_tab(self) -> None:
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        overlay.set_child(box)

        grid = self._new_grid()
        box.append(grid)

        self.poll_spin = Gtk.SpinButton.new_with_range(0.05, 3.0, 0.05)
        self.poll_spin.set_digits(2)
        self._attach_labeled(grid, 0, "Layout Poll Interval", self.poll_spin)

        self.backend_entry = Gtk.Entry()
        self.backend_entry.set_tooltip_text("auto, kde, gnome, gsettings, x11")
        self._attach_labeled(grid, 1, "Layout Backend", self.backend_entry)

        self.device_regex_entry = Gtk.Entry()
        self._attach_labeled(grid, 2, "Device Name Regex", self.device_regex_entry)

        self.tick_spin = Gtk.SpinButton.new_with_range(10, 500, 1)
        self._attach_labeled(grid, 3, "Engine Tick (ms)", self.tick_spin)

        self.reload_check = Gtk.CheckButton(label="Reload Config On Change")
        grid.attach(self.reload_check, 0, 4, 2, 1)

        self.disable_effects_check = Gtk.CheckButton(
            label="Disable All Effects (Static Layout Color Only)"
        )
        grid.attach(self.disable_effects_check, 0, 5, 2, 1)

        self.sync_mouse_check = Gtk.CheckButton(
            label="Sync Mouse Lighting With Keyboard"
        )
        grid.attach(self.sync_mouse_check, 0, 6, 2, 1)

        self.input_enabled_check = Gtk.CheckButton(label="Enable Input Backend")
        grid.attach(self.input_enabled_check, 0, 7, 2, 1)

        self.input_backend_entry = Gtk.Entry()
        self._attach_labeled(grid, 8, "Input Backend", self.input_backend_entry)

        self.input_grab_check = Gtk.CheckButton(label="Grab Input Devices")
        grid.attach(self.input_grab_check, 0, 9, 2, 1)

        self.input_devices_entry = Gtk.Entry()
        self._attach_labeled(
            grid, 10, "Input Device Filters (comma-separated)", self.input_devices_entry
        )

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        box.append(spacer)

        about_panel = self._build_about_panel()
        about_panel.set_halign(Gtk.Align.FILL)
        about_panel.set_valign(Gtk.Align.END)
        about_panel.set_margin_start(4)
        about_panel.set_margin_end(4)
        about_panel.set_margin_bottom(8)
        overlay.add_overlay(about_panel)
        # GTK4 compatibility: avoid intercepting input events from the overlay.
        about_panel.set_can_target(False)

        self.notebook.append_page(overlay, Gtk.Label(label="General"))

    def _load_into_widgets(self, cfg: AppConfig) -> None:
        self._editing_layout = None
        self.layout_combo.remove_all()
        for layout in sorted(cfg.layouts.keys()):
            self.layout_combo.append_text(layout)
        self.layout_combo.set_active(0)

        self._refresh_layout_scene_widgets()
        self._refresh_fixed_keys_preview()
        self._refresh_fixed_key_buttons()

        self.keypress_enabled_check.set_active(cfg.keypress.enabled)
        self.keypress_effect_combo.set_active(
            0 if cfg.keypress.effect == "reactive" else 1
        )
        self.keypress_blend_combo.set_active(
            1 if cfg.keypress.blend_mode == "replace" else 0
        )
        _set_picker_color(self.keypress_color_picker, cfg.keypress.color)
        self.keypress_duration_spin.set_value(cfg.keypress.duration_ms)
        self.keypress_radius_spin.set_value(cfg.keypress.radius)

        self.poll_spin.set_value(cfg.poll_interval)
        self.backend_entry.set_text(cfg.backend)
        self.device_regex_entry.set_text(cfg.device_name_regex or "")
        self.tick_spin.set_value(cfg.engine.tick_ms)
        self.reload_check.set_active(cfg.engine.reload_on_change)
        self.disable_effects_check.set_active(cfg.engine.disable_effects)
        self.sync_mouse_check.set_active(cfg.engine.sync_mouse)

        self.input_enabled_check.set_active(cfg.input.enabled)
        self.input_backend_entry.set_text(cfg.input.backend)
        self.input_grab_check.set_active(cfg.input.grab)
        self.input_devices_entry.set_text(", ".join(cfg.input.devices))
        self.openrazer_check.set_active(cfg.devices.openrazer)
        self.usb_check.set_active(cfg.devices.keychron_usb)
        self.profile_check.set_active(cfg.devices.keychron_profile)
        self.timers_check.set_active(cfg.devices.keychron_timers is not None)
        self._show_timers(cfg.devices.keychron_timers or KeychronTimers(60, 600))
        names = sorted(cfg.layouts)
        scenes = Gtk.StringList.new(names)
        for combo, name in ((self.primary_combo, cfg.devices.keychron_primary),
                            (self.alternate_combo, cfg.devices.keychron_alternate)):
            combo.set_model(scenes)
            combo.set_selected(names.index(name) if name in names else Gtk.INVALID_LIST_POSITION)
        self.direct_check.set_active(cfg.devices.keychron_direct)
        self.alternate_entry.set_text(cfg.devices.keychron_layout)
        self._update_device_controls()
        self._refresh_keychron()

    def _refresh_layout_scene_widgets(self) -> None:
        layout = self.layout_combo.get_active_text()
        if not layout:
            return
        scene = self.config.layouts.get(layout, self.config.layouts["default"])

        if scene.effect in EFFECTS:
            self.scene_effect_combo.set_active(EFFECTS.index(scene.effect))
        else:
            self.scene_effect_combo.set_active(0)

        _set_picker_color(self.scene_primary_picker, scene.primary)
        self.scene_secondary_enabled.set_active(scene.secondary is not None)
        _set_picker_color(self.scene_secondary_picker, scene.secondary or (0, 0, 0))
        self.scene_speed_spin.set_value(scene.speed)
        self.scene_direction_combo.set_active(
            1 if scene.direction == "right_to_left" else 0
        )

    def _refresh_fixed_keys_preview(self) -> None:
        lines = []
        for (row, col), color in sorted(self.config.fixed_keys.items()):
            lines.append(f"{format_fixed_key_id(row, col)} = {color[0]},{color[1]},{color[2]}")
        text = "\n".join(lines) if lines else "(No fixed keys)"
        buf = self.fixed_keys_preview.get_buffer()
        buf.set_text(text)

    def _refresh_fixed_key_buttons(self) -> None:
        css_lines = [
            "button.fixed-key-cell { border-radius: 4px; padding: 0; font-size: 9px; }",
            "button.fixed-key-cell:disabled { opacity: 0.20; }",
        ]
        for (row, col), button in self._key_buttons.items():
            class_name = f"k-r{row}-c{col}"
            color = self.config.fixed_keys.get((row, col))
            if color is None:
                css_lines.append(
                    f"button.{class_name} {{ background-image: none; background-color: #2d2d2d; color: #d8d8d8; }}"
                )
                button.set_tooltip_text(format_fixed_key_id(row, col))
            else:
                fg = _fg_for_bg(color)
                css_lines.append(
                    f"button.{class_name} {{ background-image: none; background-color: rgba({color[0]}, {color[1]}, {color[2]}, 0.95); color: {fg}; }}"
                )
                button.set_tooltip_text(
                    f"{format_fixed_key_id(row, col)} = {color[0]},{color[1]},{color[2]}"
                )
        self._key_css_provider.load_from_data("\n".join(css_lines).encode("utf-8"))

    def _on_layout_changed(self, _widget) -> None:
        if self._editing_layout:
            self._push_current_layout_scene_from_widgets()
        self._editing_layout = self.layout_combo.get_active_text()
        self._refresh_layout_scene_widgets()

    def _on_update_layout_scene_clicked(self, _widget) -> None:
        try:
            self._push_current_layout_scene_from_widgets()
            self._set_status("Layout scene updated in memory")
        except Exception as exc:
            self._set_status(f"Layout scene error: {exc}")

    def _push_current_layout_scene_from_widgets(self) -> None:
        layout = self._editing_layout
        if not layout:
            raise ValueError("Select a layout first")

        effect = self.scene_effect_combo.get_active_text() or "static"
        primary = _get_picker_color(self.scene_primary_picker)
        secondary = (
            _get_picker_color(self.scene_secondary_picker)
            if self.scene_secondary_enabled.get_active()
            else None
        )
        speed = float(self.scene_speed_spin.get_value())
        direction = self.scene_direction_combo.get_active_text() or "left_to_right"

        self.config.layouts[layout] = SceneConfig(
            effect=effect,
            primary=primary,
            secondary=secondary,
            speed=speed,
            direction=direction,
        )

    def _on_fixed_key_clicked(self, _widget, row: int, col: int) -> None:
        if self.fixed_erase_mode.get_active():
            self.config.fixed_keys.pop((row, col), None)
            self._set_status(f"Removed fixed key: {format_fixed_key_id(row, col)}")
        else:
            color = _get_picker_color(self.fixed_color_picker)
            self.config.fixed_keys[(row, col)] = color
            self._set_status(
                f"Set fixed key: {format_fixed_key_id(row, col)} -> {color[0]},{color[1]},{color[2]}"
            )
        self._refresh_fixed_keys_preview()
        self._refresh_fixed_key_buttons()

    def _on_clear_fixed_keys_clicked(self, _widget) -> None:
        self.config.fixed_keys.clear()
        self._refresh_fixed_keys_preview()
        self._refresh_fixed_key_buttons()
        self._set_status("Cleared all fixed keys")

    def _collect_ui_to_config(self) -> AppConfig:
        cfg = deepcopy(self.config)

        # Layout scene tab
        self._push_current_layout_scene_from_widgets()
        cfg.layouts = deepcopy(self.config.layouts)
        cfg.fixed_keys = deepcopy(self.config.fixed_keys)

        # Keypress tab
        cfg.keypress.enabled = self.keypress_enabled_check.get_active()
        cfg.keypress.effect = self.keypress_effect_combo.get_active_text() or "ripple"
        blend_text = self.keypress_blend_combo.get_active_text() or "max"
        cfg.keypress.blend_mode = "replace" if blend_text == "replace" else "max"
        cfg.keypress.color = _get_picker_color(self.keypress_color_picker)
        cfg.keypress.duration_ms = int(self.keypress_duration_spin.get_value())
        cfg.keypress.radius = float(self.keypress_radius_spin.get_value())

        # General tab
        cfg.poll_interval = float(self.poll_spin.get_value())
        cfg.backend = self.backend_entry.get_text().strip() or "auto"
        regex = self.device_regex_entry.get_text().strip()
        cfg.device_name_regex = regex or None
        cfg.engine.tick_ms = int(self.tick_spin.get_value())
        cfg.engine.reload_on_change = self.reload_check.get_active()
        cfg.engine.disable_effects = self.disable_effects_check.get_active()
        cfg.engine.sync_mouse = self.sync_mouse_check.get_active()
        cfg.devices.openrazer = self.openrazer_check.get_active()
        cfg.devices.keychron_usb = self.usb_check.get_active()
        cfg.devices.keychron_profile = self.profile_check.get_active()
        cfg.devices.keychron_timers = None
        if self.timers_check.get_active():
            self.backlight_spin.update()
            self.sleep_spin.update()
            timers = KeychronTimers(self.backlight_spin.get_value_as_int(), self.sleep_spin.get_value_as_int())
            timers.validate_for_write()
            cfg.devices.keychron_timers = timers
        primary = self.primary_combo.get_selected_item()
        alternate = self.alternate_combo.get_selected_item()
        if cfg.devices.keychron_profile and (primary is None or alternate is None):
            raise ValueError("Выбери обе сцены K1 на вкладке Devices")
        if primary is not None:
            cfg.devices.keychron_primary = primary.get_string()
        if alternate is not None:
            cfg.devices.keychron_alternate = alternate.get_string()
        cfg.devices.keychron_direct = self.direct_check.get_active()
        cfg.devices.keychron_layout = self.alternate_entry.get_text().strip() or "ru"

        cfg.input.enabled = self.input_enabled_check.get_active()
        cfg.input.backend = self.input_backend_entry.get_text().strip() or "evdev"
        cfg.input.grab = self.input_grab_check.get_active()
        cfg.input.devices = [
            item.strip()
            for item in self.input_devices_entry.get_text().split(",")
            if item.strip()
        ]
        return cfg

    def _persist_config(self, cfg: AppConfig | None = None) -> None:
        if cfg is None:
            cfg = self._collect_ui_to_config()
        save_config(cfg, self.config_path)
        self.config = cfg
        self._update_device_controls()

    def _on_reload_clicked(self, _widget) -> None:
        try:
            self.config = load_config(self.config_path)
            self._load_into_widgets(self.config)
            self._set_status(f"Reloaded: {self.config_path}")
        except Exception as exc:
            self._set_status(f"Reload failed: {exc}")

    def _on_save_clicked(self, _widget) -> None:
        try:
            self._persist_config()
            self._set_status(f"Saved: {self.config_path}")
        except Exception as exc:
            self._set_status(f"Save failed: {exc}")

    def _on_apply_clicked(self, _widget) -> None:
        try:
            cfg = self._collect_ui_to_config()
        except Exception as exc:
            self._set_status(f"Apply failed: {exc}")
            self._warn("Проверь настройки", str(exc))
            return
        devices = cfg.devices
        if devices.keychron_profile and devices.keychron_primary == devices.keychron_alternate:
            self._warn(
                "При смене раскладки цвет останется прежним",
                f"В обоих списках выбрана сцена «{devices.keychron_primary}». "
                "Чтобы различать раскладки по цвету, выбери разные сцены на вкладке Devices.",
                proceed=lambda: self._apply_config(cfg),
            )
            return
        self._apply_config(cfg)

    def _apply_config(self, cfg: AppConfig) -> None:
        try:
            devices = cfg.devices
            timers = devices.keychron_timers
            profile = encode_profile(cfg) if devices.keychron_profile else None
            self._persist_config(cfg)
            if profile is not None or timers is not None:

                def upload() -> str:
                    request_via_access()
                    changed = upload_profile(profile, timers)
                    if timers is None:
                        if changed:
                            return "Профиль записан в K1 V6 и проверен. Можно переключаться на Bluetooth."
                        return "В K1 V6 уже такой профиль. Повторная запись не потребовалась."
                    what = "Профиль и таймауты" if profile is not None else "Таймауты"
                    status = "Запись проверена." if changed else "Повторная запись не потребовалась."
                    return (f"{what} K1 совпадают с настройками. Гашение через {timers.backlight_s} с, "
                            f"сон через {timers.sleep_s} с. {status}")

                self._set_status("Настройки сохранены. Проверяю K1 V6 по USB…")
                self._run_desktop_change(
                    upload, failure="Настройки сохранены на ПК",
                    error_title="Не удалось применить настройки к Keychron K1 V6",
                )
                return
            problem = ""
            if devices.keychron_usb:
                interfaces = find_via()
                if not interfaces:
                    problem = "Подключи клавиатуру по USB в режиме Cable."
                elif not any(os.access(Path("/dev") / p.name, os.R_OK | os.W_OK) for p in interfaces):
                    problem = "На вкладке Devices разреши доступ к USB VIA."
            elif devices.keychron_direct:
                leds = find_leds()
                if not leds:
                    problem = "Подключи клавиатуру по USB или разбуди её в режиме Bluetooth."
                elif not any(os.access(led.brightness, os.W_OK) for led in leds):
                    problem = "Нет доступа к индикатору Scroll Lock для прямого управления."
            if problem:
                message = f"Настройки сохранены на ПК. {problem} Повтори Apply."
                self._set_status(message)
                self._warn("Keychron K1 V6 недоступна", message)
                return
            self._set_status(
                "Applied: config written (daemon will reload by file change if enabled)"
            )
        except Exception as exc:
            self._set_status(f"Apply failed: {exc}")

    def _on_test_clicked(self, _widget) -> None:
        if not self.test_btn.get_sensitive():
            return
        try:
            self._persist_config()
        except Exception as exc:
            self._set_status(f"Test failed: {exc}")
            return

        self.test_btn.set_sensitive(False)
        self._set_status("Test running...")
        worker = threading.Thread(target=self._run_test_once, daemon=True)
        worker.start()

    def _on_restart_service_clicked(self, _widget) -> None:
        if not self.restart_service_btn.get_sensitive():
            return

        self.restart_service_btn.set_sensitive(False)
        self._set_status(f"Restarting {SYSTEMD_SERVICE_NAME}...")
        worker = threading.Thread(target=self._run_restart_service, daemon=True)
        worker.start()

    def _run_test_once(self) -> None:
        cmd = [
            sys.executable,
            "-m",
            "razer_layout_indicator.cli",
            "--config",
            str(self.config_path),
            "--once",
        ]
        try:
            result = subprocess.run(
                cmd,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            if result.returncode == 0:
                message = "Test OK: one-shot scene applied"
            else:
                detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
                message = f"Test failed: {detail}"
        except Exception as exc:
            message = f"Test failed: {exc}"

        GLib.idle_add(self._on_test_finished, message)

    def _run_restart_service(self) -> None:
        cmd = [
            "systemctl",
            "--user",
            "restart",
            SYSTEMD_SERVICE_NAME,
        ]
        try:
            result = subprocess.run(
                cmd,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if result.returncode == 0:
                message = f"Service restarted: {SYSTEMD_SERVICE_NAME}"
            else:
                detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
                message = f"Restart failed: {detail}"
        except Exception as exc:
            message = f"Restart failed: {exc}"

        GLib.idle_add(self._on_restart_service_finished, message)

    def _on_test_finished(self, message: str) -> bool:
        self.test_btn.set_sensitive(True)
        self._set_status(message)
        return False

    def _on_restart_service_finished(self, message: str) -> bool:
        self.restart_service_btn.set_sensitive(True)
        self._set_status(message)
        return False


class SettingsApp(Gtk.Application):
    def __init__(self, config_path: Path):
        super().__init__(application_id=APP_ID)
        self.config_path = config_path
        self.window: Optional[MainWindow] = None

    def do_activate(self):
        if self.window is None:
            self.window = MainWindow(self, self.config_path)
        self.window.present()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Razeru Linux GTK settings UI")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    GLib.set_prgname(APP_PRGNAME)
    GLib.set_application_name(APP_DISPLAY_NAME)
    Gtk.Window.set_default_icon_name(APP_ICON_NAME)
    app = SettingsApp(args.config)
    return int(app.run([sys.argv[0]]))


if __name__ == "__main__":
    raise SystemExit(main())

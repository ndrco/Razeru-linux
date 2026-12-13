from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import threading
from typing import Dict, Optional, Tuple

import gi

from . import __version__
from .config import (
    AppConfig,
    DEFAULT_CONFIG_PATH,
    SceneConfig,
    load_config,
    save_config,
)
from .keymap import MATRIX_COLS, MATRIX_ROWS, format_fixed_key_id, matrix_pos_to_label

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

Color = Tuple[int, int, int]
APP_ID = "com.razeru.linux.gui"
APP_PRGNAME = "razeru-linux-gui"
APP_DISPLAY_NAME = "Razeru Linux GUI"
APP_ICON_NAME = "razeru-linux"
SYSTEMD_SERVICE_NAME = "razeru-linux.service"
ABOUT_IMAGE_PATH = Path(__file__).resolve().parent.parent / "assets" / "about.png"


def _register_local_app_icon() -> None:
    display = Gdk.Display.get_default()
    if display is None:
        return
    icon_theme = Gtk.IconTheme.get_for_display(display)
    project_root = Path(__file__).resolve().parent.parent
    icon_dir = project_root / "assets"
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
        self._build_general_tab()

        button_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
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
        root.append(self.status_label)

        self._load_into_widgets(self.config)
        self._set_status(f"Loaded: {self.config_path}")

    def _set_status(self, text: str) -> None:
        self.status_label.set_text(text)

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
            "Keyboard layout indicator for Linux/OpenRazer\n"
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
        for effect in [
            "static",
            "gradient_shift",
            "breath",
            "wave_sweep",
            "spectrum",
            "wave",
        ]:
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
            label="Сцена сохраняется для выбранной раскладки после кнопки Update/Save/Apply.",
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

    def _refresh_layout_scene_widgets(self) -> None:
        layout = self.layout_combo.get_active_text()
        if not layout:
            return
        scene = self.config.layouts.get(layout, self.config.layouts["default"])

        effects = [
            "static",
            "gradient_shift",
            "breath",
            "wave_sweep",
            "spectrum",
            "wave",
        ]
        if scene.effect in effects:
            self.scene_effect_combo.set_active(effects.index(scene.effect))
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
        self._refresh_layout_scene_widgets()

    def _on_update_layout_scene_clicked(self, _widget) -> None:
        try:
            self._push_current_layout_scene_from_widgets()
            self._set_status("Layout scene updated in memory")
        except Exception as exc:
            self._set_status(f"Layout scene error: {exc}")

    def _push_current_layout_scene_from_widgets(self) -> None:
        layout = self.layout_combo.get_active_text()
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

        cfg.input.enabled = self.input_enabled_check.get_active()
        cfg.input.backend = self.input_backend_entry.get_text().strip() or "evdev"
        cfg.input.grab = self.input_grab_check.get_active()
        cfg.input.devices = [
            item.strip()
            for item in self.input_devices_entry.get_text().split(",")
            if item.strip()
        ]
        return cfg

    def _persist_config(self) -> None:
        cfg = self._collect_ui_to_config()
        save_config(cfg, self.config_path)
        self.config = cfg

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
            self._persist_config()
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
    run_argv = sys.argv if argv is None else [sys.argv[0], *argv]
    return int(app.run(run_argv))


if __name__ == "__main__":
    raise SystemExit(main())

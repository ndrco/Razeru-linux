from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

MatrixPos = Tuple[int, int]
MATRIX_ROWS = 6
MATRIX_COLS = 22

_FIXED_KEY_RE = re.compile(r"^\s*[Rr](\d+)[Cc](\d+)\s*$")
_FIXED_KEY_RE_ALT = re.compile(r"^\s*(\d+)\s*[,:\s]\s*(\d+)\s*$")
_MACRO_KEY_RE = re.compile(r"^M\d+$")


def parse_fixed_key_id(value: str) -> MatrixPos:
    """
    Parse key identifiers used in config:
    - R{row}C{col}, e.g. R2C7
    - row,col, e.g. 2,7
    - row:col, e.g. 2:7
    """
    match = _FIXED_KEY_RE.match(value)
    if not match:
        match = _FIXED_KEY_RE_ALT.match(value)
    if not match:
        raise ValueError(
            f"Invalid fixed key id: {value!r}. Use R{{row}}C{{col}}, e.g. R2C7."
        )
    return int(match.group(1)), int(match.group(2))


def format_fixed_key_id(row: int, col: int) -> str:
    return f"R{row}C{col}"


def _add(mapping: Dict[str, MatrixPos], row: int, col: int, *key_names: str) -> None:
    for name in key_names:
        mapping[name] = (row, col)


def _short_label(key_name: str) -> str:
    label = key_name.replace("KEY_", "")
    replacements = {
        "LEFTSHIFT": "LSHIFT",
        "RIGHTSHIFT": "RSHIFT",
        "LEFTCTRL": "LCTRL",
        "RIGHTCTRL": "RCTRL",
        "LEFTALT": "LALT",
        "RIGHTALT": "RALT",
        "LEFTMETA": "LMETA",
        "RIGHTMETA": "RMETA",
        "SUPER": "SUPER",
        "CAPSLOCK": "CAPS",
        "CAPSLK": "CAPS",
        "RETURN": "ENTER",
        "ENTER": "KPENT",
        "SEMICOLON": ";",
        "APOSTROPHE": "'",
        "COMMA": ",",
        "PERIOD": ".",
        "DOT": ".",
        "FORWARDSLASH": "/",
        "SLASH": "/",
        "BACKSLASH": "\\",
        "LEFTSQUAREBRACKET": "[",
        "RIGHTSQUAREBRACKET": "]",
        "LEFTBRACE": "[",
        "RIGHTBRACE": "]",
        "BACKTICK": "`",
        "GRAVE": "`",
        "DASH": "-",
        "MINUS": "-",
        "EQUALS": "=",
        "EQUAL": "=",
        "PRTSCR": "PRTSC",
        "SYSRQ": "PRTSC",
        "SCRLK": "SCRLK",
        "SCROLLLOCK": "SCRLK",
        "INSERT": "INS",
        "PAGEUP": "PGUP",
        "PAGEDOWN": "PGDN",
        "NPFORWARDSLASH": "KP/",
        "KPSLASH": "KP/",
        "NPASTERISK": "KP*",
        "KPASTERISK": "KP*",
        "NPDASH": "KP-",
        "KPMINUS": "KP-",
        "NPPLUS": "KP+",
        "KPPLUS": "KP+",
        "NPPERIOD": "KP.",
        "KPDOT": "KP.",
        "NUMLK": "NUMLK",
        "NUMLOCK": "NUMLK",
        "UPARROW": "UP",
        "DOWNARROW": "DOWN",
        "LEFTARROW": "LEFT",
        "RIGHTARROW": "RIGHT",
        "CTXMENU": "MENU",
        "POUNDSIGN": "#",
    }
    label = replacements.get(label, label)
    if len(label) > 6:
        return label[:6]
    return label


def _build_fallback_key_name_map() -> Dict[str, MatrixPos]:
    """
    Fallback map used when openrazer_daemon mappings are unavailable.
    Coordinates follow OpenRazer's 6x22 keyboard matrix convention.
    """
    m: Dict[str, MatrixPos] = {}

    # Row 0
    _add(m, 0, 1, "KEY_ESC")
    _add(m, 0, 3, "KEY_F1")
    _add(m, 0, 4, "KEY_F2")
    _add(m, 0, 5, "KEY_F3")
    _add(m, 0, 6, "KEY_F4")
    _add(m, 0, 7, "KEY_F5")
    _add(m, 0, 8, "KEY_F6")
    _add(m, 0, 9, "KEY_F7")
    _add(m, 0, 10, "KEY_F8")
    _add(m, 0, 11, "KEY_F9")
    _add(m, 0, 12, "KEY_F10")
    _add(m, 0, 13, "KEY_F11")
    _add(m, 0, 14, "KEY_F12")
    _add(m, 0, 15, "KEY_SYSRQ")
    _add(m, 0, 16, "KEY_SCROLLLOCK")
    _add(m, 0, 17, "KEY_PAUSE")

    # Row 1
    _add(m, 1, 1, "KEY_GRAVE")
    _add(m, 1, 2, "KEY_1")
    _add(m, 1, 3, "KEY_2")
    _add(m, 1, 4, "KEY_3")
    _add(m, 1, 5, "KEY_4")
    _add(m, 1, 6, "KEY_5")
    _add(m, 1, 7, "KEY_6")
    _add(m, 1, 8, "KEY_7")
    _add(m, 1, 9, "KEY_8")
    _add(m, 1, 10, "KEY_9")
    _add(m, 1, 11, "KEY_0")
    _add(m, 1, 12, "KEY_MINUS")
    _add(m, 1, 13, "KEY_EQUAL")
    _add(m, 1, 14, "KEY_BACKSPACE")
    _add(m, 1, 15, "KEY_INSERT")
    _add(m, 1, 16, "KEY_HOME")
    _add(m, 1, 17, "KEY_PAGEUP")
    _add(m, 1, 18, "KEY_NUMLOCK")
    _add(m, 1, 19, "KEY_KPSLASH")
    _add(m, 1, 20, "KEY_KPASTERISK")
    _add(m, 1, 21, "KEY_KPMINUS")

    # Row 2
    _add(m, 2, 1, "KEY_TAB")
    _add(m, 2, 2, "KEY_Q")
    _add(m, 2, 3, "KEY_W")
    _add(m, 2, 4, "KEY_E")
    _add(m, 2, 5, "KEY_R")
    _add(m, 2, 6, "KEY_T")
    _add(m, 2, 7, "KEY_Y")
    _add(m, 2, 8, "KEY_U")
    _add(m, 2, 9, "KEY_I")
    _add(m, 2, 10, "KEY_O")
    _add(m, 2, 11, "KEY_P")
    _add(m, 2, 12, "KEY_LEFTBRACE")
    _add(m, 2, 13, "KEY_RIGHTBRACE")
    _add(m, 2, 14, "KEY_BACKSLASH")
    _add(m, 2, 15, "KEY_DELETE")
    _add(m, 2, 16, "KEY_END")
    _add(m, 2, 17, "KEY_PAGEDOWN")
    _add(m, 2, 18, "KEY_KP7")
    _add(m, 2, 19, "KEY_KP8")
    _add(m, 2, 20, "KEY_KP9")
    _add(m, 2, 21, "KEY_KPPLUS")

    # Row 3
    _add(m, 3, 1, "KEY_CAPSLOCK")
    _add(m, 3, 2, "KEY_A")
    _add(m, 3, 3, "KEY_S")
    _add(m, 3, 4, "KEY_D")
    _add(m, 3, 5, "KEY_F")
    _add(m, 3, 6, "KEY_G")
    _add(m, 3, 7, "KEY_H")
    _add(m, 3, 8, "KEY_J")
    _add(m, 3, 9, "KEY_K")
    _add(m, 3, 10, "KEY_L")
    _add(m, 3, 11, "KEY_SEMICOLON")
    _add(m, 3, 12, "KEY_APOSTROPHE")
    _add(m, 3, 14, "KEY_ENTER")
    _add(m, 3, 18, "KEY_KP4")
    _add(m, 3, 19, "KEY_KP5")
    _add(m, 3, 20, "KEY_KP6")

    # Row 4
    _add(m, 4, 1, "KEY_LEFTSHIFT")
    _add(m, 4, 2, "KEY_102ND")
    _add(m, 4, 3, "KEY_Z")
    _add(m, 4, 4, "KEY_X")
    _add(m, 4, 5, "KEY_C")
    _add(m, 4, 6, "KEY_V")
    _add(m, 4, 7, "KEY_B")
    _add(m, 4, 8, "KEY_N")
    _add(m, 4, 9, "KEY_M")
    _add(m, 4, 10, "KEY_COMMA")
    _add(m, 4, 11, "KEY_DOT")
    _add(m, 4, 12, "KEY_SLASH")
    _add(m, 4, 14, "KEY_RIGHTSHIFT")
    _add(m, 4, 16, "KEY_UP")
    _add(m, 4, 18, "KEY_KP1")
    _add(m, 4, 19, "KEY_KP2")
    _add(m, 4, 20, "KEY_KP3")
    _add(m, 4, 21, "KEY_KPENTER")

    # Row 5
    _add(m, 5, 1, "KEY_LEFTCTRL")
    _add(m, 5, 2, "KEY_LEFTMETA")
    _add(m, 5, 3, "KEY_LEFTALT")
    _add(m, 5, 7, "KEY_SPACE")
    _add(m, 5, 11, "KEY_RIGHTALT")
    _add(m, 5, 12, "KEY_RIGHTMETA")
    _add(m, 5, 13, "KEY_MENU")
    _add(m, 5, 14, "KEY_RIGHTCTRL")
    _add(m, 5, 15, "KEY_LEFT")
    _add(m, 5, 16, "KEY_DOWN")
    _add(m, 5, 17, "KEY_RIGHT")
    _add(m, 5, 19, "KEY_KP0")
    _add(m, 5, 20, "KEY_KPDOT")

    return m


def _normalize_fallback_key_name_map(mapping: Dict[str, MatrixPos]) -> Dict[str, MatrixPos]:
    # Keep fallback consistent with normalized OpenRazer coordinates (no macro column).
    if any(col == 0 for (_row, col) in mapping.values()):
        return dict(mapping)
    normalized: Dict[str, MatrixPos] = {}
    for key_name, (row, col) in mapping.items():
        new_col = col - 1
        if 0 <= row < MATRIX_ROWS and 0 <= new_col < MATRIX_COLS:
            normalized[key_name] = (row, new_col)
    return normalized


def _build_openrazer_maps() -> Tuple[Dict[int, MatrixPos], Dict[MatrixPos, str]]:
    try:
        from openrazer_daemon.keyboard import EVENT_MAPPING, KEY_MAPPING
    except Exception:
        return {}, {}

    if not isinstance(KEY_MAPPING, dict) or not isinstance(EVENT_MAPPING, dict):
        return {}, {}

    event_map: Dict[int, MatrixPos] = {}
    label_map: Dict[MatrixPos, str] = {}
    name_to_pos: Dict[str, MatrixPos] = {}

    # OpenRazer global keyboard map includes macro-column keys (M1..M6) at col=0.
    # Most mainstream 6x22 keyboards expose matrix coordinates without that column,
    # so we normalize by dropping macro keys and shifting all columns left by 1.
    has_macro_column = False
    for name, pos in KEY_MAPPING.items():
        if not _MACRO_KEY_RE.match(str(name)):
            continue
        if not isinstance(pos, (tuple, list)) or len(pos) != 2:
            continue
        try:
            col = int(pos[1])
        except Exception:
            continue
        if col == 0:
            has_macro_column = True
            break

    for key_name, raw_pos in KEY_MAPPING.items():
        if not isinstance(raw_pos, (tuple, list)) or len(raw_pos) != 2:
            continue
        try:
            row = int(raw_pos[0])
            col = int(raw_pos[1])
        except Exception:
            continue

        key_name_str = str(key_name)
        if has_macro_column:
            if _MACRO_KEY_RE.match(key_name_str):
                continue
            col -= 1

        if not (0 <= row < MATRIX_ROWS and 0 <= col < MATRIX_COLS):
            continue
        pos = (row, col)
        name_to_pos[key_name_str] = pos
        if pos not in label_map:
            label_map[pos] = _short_label(key_name_str)

    for keycode, key_name in EVENT_MAPPING.items():
        try:
            code = int(keycode)
        except Exception:
            continue
        pos = name_to_pos.get(str(key_name))
        if pos is not None:
            event_map[code] = pos

    # OpenRazer global key map is UK-biased and leaves ANSI backslash (below Backspace)
    # unmapped on 6x22 keyboards. Force an ANSI-compatible slot so the key is editable
    # in GUI and keypress overlay aligns for common US/RU physical layouts.
    ansi_backslash = (2, 13)
    if 0 <= ansi_backslash[0] < MATRIX_ROWS and 0 <= ansi_backslash[1] < MATRIX_COLS:
        label_map.setdefault(ansi_backslash, "\\")
        event_map[43] = ansi_backslash  # evdev KEY_BACKSLASH

    return event_map, label_map


_KEY_NAME_TO_MATRIX_POS = _normalize_fallback_key_name_map(_build_fallback_key_name_map())
_EVENT_CODE_TO_MATRIX_POS, _MATRIX_POS_TO_LABEL = _build_openrazer_maps()

if not _MATRIX_POS_TO_LABEL:
    for key_name, pos in _KEY_NAME_TO_MATRIX_POS.items():
        if pos not in _MATRIX_POS_TO_LABEL:
            _MATRIX_POS_TO_LABEL[pos] = _short_label(key_name)


def keycode_to_matrix_pos(keycode: int) -> Optional[MatrixPos]:
    """
    Convert evdev integer keycode to matrix row/col.
    Returns None when key is not mapped.
    """
    pos = _EVENT_CODE_TO_MATRIX_POS.get(int(keycode))
    if pos is not None:
        return pos

    try:
        from evdev import ecodes
    except Exception:  # pragma: no cover - optional dependency
        return None

    key_name = ecodes.KEY.get(keycode)
    if not key_name:
        return None
    return _KEY_NAME_TO_MATRIX_POS.get(key_name)


def matrix_pos_to_label() -> Dict[MatrixPos, str]:
    return dict(_MATRIX_POS_TO_LABEL)

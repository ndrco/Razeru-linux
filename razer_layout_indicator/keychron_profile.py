"""Razeru v2 lighting and Keychron Bluetooth timers on the USB VIA interface."""

from __future__ import annotations

import struct
from typing import BinaryIO
import zlib

from .config import AppConfig, KeychronTimers
from .keychron_usb import GET, SET, ViaController, _exchange, find_via

# Same order as g_led_config.matrix_co in k1_version_6/ansi/rgb/rgb.c.
_COLUMNS = (
    (0, *range(2, 17)),
    range(17),
    range(17),
    (*range(12), 13),
    (0, *range(2, 12), 13, 15),
    (0, 1, 2, 6, *range(10, 17)),
)
POSITIONS = tuple((row, col) for row, cols in enumerate(_COLUMNS) for col in cols)
EFFECTS = ("static", "gradient_shift", "breath", "wave_sweep", "spectrum", "wave")
PRESS = ("off", "reactive", "ripple")
CHANNEL = 0x52
MAGIC = b"RZU2"
OK = 0xA5
SIZE, CHUNK = 300, 25
MISC, LPM_GET, LPM_SET = 0xA7, 0x0B, 0x0C


def encode_profile(cfg: AppConfig) -> bytes:
    """Encode parameters and an explicit mask so fixed black stays distinct."""
    out = bytearray()
    disabled = cfg.engine.disable_effects
    for name in (cfg.devices.keychron_primary, cfg.devices.keychron_alternate):
        if name not in cfg.layouts:
            raise ValueError(f"Нет сцены для раскладки {name}")
        scene = cfg.layouts[name]
        effect = "static" if disabled else scene.effect
        if effect not in EFFECTS or not 0 <= scene.speed <= 8:
            raise ValueError(f"Проверь эффект и скорость сцены {name} (0–8)")
        out.extend(struct.pack(
            "<HBB3B3B", round(scene.speed * 1000), EFFECTS.index(effect),
            scene.direction == "right_to_left", *scene.primary, *(scene.secondary or (0, 0, 0)),
        ))

    key = cfg.keypress
    press = key.effect if key.enabled and not disabled else "off"
    if press not in PRESS or not 1 <= key.duration_ms <= 5000 or not 1 <= key.radius <= 40:
        raise ValueError("Проверь Key Press, длительность (1–5000 мс) и радиус (1–40)")
    out.extend(struct.pack(
        "<HBBB3B", key.duration_ms, PRESS.index(press), key.blend_mode == "replace",
        round(key.radius * 2), *key.color,
    ))
    fixed = {} if disabled else cfg.fixed_keys
    mask = sum(1 << i for i, pos in enumerate(POSITIONS) if pos in fixed)
    out.extend(mask.to_bytes(11, "little"))
    for pos in POSITIONS:
        out.extend(fixed.get(pos, (0, 0, 0)))
    return bytes(out)


def _request(stream: BinaryIO, command: int, op: int, *args: int) -> bytes:
    reply = _exchange(stream, command, CHANNEL, op, *args)
    if reply[31] == 2:
        raise OSError("Область профиля занята макросами VIA. Сохрани их перед очисткой.")
    if reply[31] != OK or (op == 1 and reply[3] != args[0]):
        raise OSError("Клавиатура не подтвердила профиль. Проверь подключение и повтори Apply.")
    return reply


def _readback(stream: BinaryIO) -> bytes:
    return b"".join(_request(stream, GET, 1, i)[4:4 + CHUNK] for i in range(SIZE // CHUNK))


def _probe(stream: BinaryIO) -> bool:
    """Verify Razeru v2 and return whether the keyboard has a profile."""
    if int.from_bytes(_exchange(stream, 1)[1:3], "big") != 12:
        raise OSError("Для K1 нужна прошивка Razeru v2 с VIA 12")
    try:
        info = _exchange(stream, GET, CHANNEL, 0)
    except OSError as exc:
        raise OSError("Проверь режим Cable и прошивку Razeru v2") from exc
    if info[3:7] != MAGIC or info[31] != OK:
        raise OSError("Клавиатура не подтвердила поддержку профилей Razeru v2")
    return bool(info[7])


def _transfer_lighting(stream: BinaryIO, profile: bytes, stored: bool) -> bool:
    if stored and _readback(stream) == profile:
        return False

    for offset in range(0, SIZE, CHUNK):
        _request(stream, SET, 1, offset // CHUNK, *profile[offset:offset + CHUNK])
    _request(stream, SET, 2, *struct.pack("<I", zlib.crc32(profile)))
    if _readback(stream) != profile:
        raise OSError("Проверка записанного профиля K1 не прошла")
    return True


def _read_timers(stream: BinaryIO) -> KeychronTimers:
    # Keychron wireless.c: byte 2 is the result, followed by two LE uint16s.
    reply = _exchange(stream, MISC, LPM_GET)
    if reply[2]:
        raise OSError("K1 отклонила чтение таймаутов Bluetooth")
    timers = KeychronTimers(*struct.unpack_from("<HH", reply, 3))
    if timers.backlight_s < 5 or timers.sleep_s < 30:
        raise OSError("Некорректный ответ K1 при чтении таймаутов Bluetooth")
    return timers


def _write_timers(stream: BinaryIO, timers: KeychronTimers) -> None:
    # SET starts at byte 2. Firmware replaces that byte with its status.
    payload = struct.pack("<HH", timers.backlight_s, timers.sleep_s)
    reply = _exchange(stream, MISC, LPM_SET, *payload, prefix_len=2)
    if reply[2]:
        raise OSError("K1 отклонила запись таймаутов Bluetooth")
    if _read_timers(stream) != timers:
        raise OSError("Таймауты Bluetooth при проверке не совпали с отправленными")


def transfer_profile(
    stream: BinaryIO, profile: bytes | None, timers: KeychronTimers | None = None,
) -> bool:
    """Apply selected settings to one keyboard. Return whether anything changed."""
    if profile is not None and len(profile) != SIZE:
        raise ValueError("Неверный размер профиля K1")
    if timers is not None:
        timers.validate_for_write()
    stored = _probe(stream)
    update_timers = timers is not None and _read_timers(stream) != timers
    changed = profile is not None and _transfer_lighting(stream, profile, stored)
    if update_timers:
        try:
            _write_timers(stream, timers)
        except OSError as exc:
            if profile is not None:
                raise OSError(f"Профиль света проверен. Таймауты не подтверждены. {exc}") from exc
            raise
    return changed or update_timers


def _open_keyboard() -> BinaryIO:
    devices = find_via()
    if not devices:
        raise OSError("Подключи K1 V6 по USB в режиме Cable")
    if len(devices) != 1:
        raise OSError("Подключи только одну K1 V6 по USB")
    try:
        return ViaController._open(devices[0])
    except PermissionError as exc:
        raise OSError("Нажми «Разрешить USB VIA до отключения кабеля»") from exc


def read_timers() -> KeychronTimers:
    with _open_keyboard() as stream:
        _probe(stream)
        return _read_timers(stream)


def upload_profile(profile: bytes | None, timers: KeychronTimers | None = None) -> bool:
    with _open_keyboard() as stream:
        return transfer_profile(stream, profile, timers)

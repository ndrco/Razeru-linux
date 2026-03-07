# Razeru-linux

Небольшой user-space демон для Ubuntu/Linux: следит за текущей раскладкой и меняет цвет Razer-клавиатуры через OpenRazer.

По умолчанию:
- `us` → зелёный
- `ru` → красный
- всё остальное → синий

## Что нужно в системе

Установлено через `apt`:
- `python3-openrazer`
- `python3-gi` (не обязательно для polling-режима, но полезно)
- `python3-venv`

OpenRazer должен уже видеть клавиатуру.

## Установка

```bash
./scripts/install_user.sh
```

## Проверка

```bash
~/.venvs/razeru-linux/bin/razeru-linux --list-devices
~/.venvs/razeru-linux/bin/razeru-linux --print-layout
~/.venvs/razeru-linux/bin/razeru-linux --once --verbose
```

## Конфиг

После установки файл конфигурации окажется здесь:

```bash
~/.config/razeru-linux/config.toml
```

Пример:

```toml
poll_interval = 0.20
backend = "auto"
device_name_regex = "(?i)Huntsman"

[layouts]
us = [0, 255, 0]
ru = [255, 0, 0]
default = [64, 64, 255]
```

## systemd --user

```bash
systemctl --user status razeru-linux
journalctl --user -u razeru-linux -f
systemctl --user restart razeru-linux
```

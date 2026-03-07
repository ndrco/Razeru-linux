# Razeru-linux

User-space демон для Linux: следит за текущей раскладкой и управляет подсветкой Razer через OpenRazer.

Что есть сейчас:
- сцены подсветки по раскладке (`static`, `gradient_shift`, `breath`, `wave_sweep`);
- fixed keys (фиксированный цвет отдельных клавиш);
- keypress overlay (`reactive`/`ripple`) через `evdev`;
- авто-перезагрузка конфига по изменению файла;
- GTK4 GUI (`razeru-linux-gui`) с палитрой цветов и визуальным редактором fixed keys.

## Что нужно в системе

Установлено через `apt`:
- `python3-openrazer`
- `python3-gi`
- `gir1.2-gtk-4.0`
- `python3-venv`
- `python3-evdev`

OpenRazer должен уже видеть клавиатуру.

## Установка

```bash
./scripts/install_user.sh
```

## Проверка

```bash
~/.venvs/razeru-linux/bin/razeru-linux --list-devices
~/.venvs/razeru-linux/bin/razeru-linux --dump-capabilities
~/.venvs/razeru-linux/bin/razeru-linux --print-layout
~/.venvs/razeru-linux/bin/razeru-linux --once --verbose
~/.venvs/razeru-linux/bin/razeru-linux --validate-config
~/.venvs/razeru-linux/bin/razeru-linux-gui
```

В GUI:
- вкладка `Layout Scene`: выбор цветов через палитру (`Primary`/`Secondary`);
- вкладка `Key Press`: выбор цвета эффекта через палитру + режим наложения (`max`/`replace`);
- вкладка `Fixed Keys`: раскладка-клавиатура 6x22, клик по клавише красит её в выбранный цвет; список назначений снизу имеет фиксированную высоту и прокрутку;
- `Erase Mode` удаляет fixed key по клику, `Clear All Fixed Keys` очищает все.
- вкладка `General`: `Disable All Effects` отключает динамику/keypress/fixed keys и оставляет только статический цвет раскладки.
- вкладка `General`: `Sync Mouse Lighting With Keyboard` меняет цвет подсветки мыши вместе с раскладкой клавиатуры.
- вкладка `General`: `About` с полупрозрачной картинкой в нижнем левом углу (как в оригинале).

## Конфиг

После установки файл конфигурации окажется здесь:

```bash
~/.config/razeru-linux/config.toml
```

Пример конфигурации:

```bash
cat examples/config.toml
```

### Примечание про keypress (`evdev`)

Если `keypress` включён, процессу нужен доступ к `/dev/input/event*`.
Обычно это означает запуск под пользователем в группе `input`.

## systemd --user

```bash
systemctl --user status razeru-linux
journalctl --user -u razeru-linux -f
systemctl --user restart razeru-linux
```

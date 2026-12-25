# Bluetooth protocol / Протокол Bluetooth

Notes on the commands ar_wheel_config sends to the Silverstone V2. They were worked out by studying how the official *Racing Wheel* app talks to the wheel, for interoperability. No code or assets of that app are included. Anything not listed here is unknown; do not guess commands, a wrong one may change the wheel's settings.

Заметки о командах, которые ar_wheel_config отправляет рулю Silverstone V2. Они получены изучением того, как с рулём общается официальное приложение *Racing Wheel*, ради совместимости. Кода и ресурсов приложения здесь нет. Всё, чего нет в списке, неизвестно: не подбирайте команды наугад, неверная может изменить настройки руля.

## Transport / Транспорт

| | |
|---|---|
| Bluetooth | BLE GATT, device name starts with `FFB WHEEL` |
| Service | `0xFFE0` |
| Write characteristic | `0xFFE1` (write with response) |
| Notify characteristic | `0xFFE2` |
| Connections | one at a time (close the phone app) |

Each command is answered by a notification. The first byte of a reply, OR 0x80, tells its type (decimal): `208` (0xD0) state, `209` (0xD1) profile data; other values are acknowledgements of writes. After a write the official app reads the state again.

## Commands / Команды

`mode`: 1 = D-Input, 2 = X-Input.

| Action | Bytes |
|---|---|
| Read state | `50 01` |
| Read profile `num` (0–5) | `51 mode num` |
| Switch mode | `53 01 mode` |
| Remap a button | `53 02 mode target replace` (`replace == target` restores the default) |
| Force feedback | `53 03 mode strength reverse` (strength 0–100, reverse 0/1) |
| Angle | `53 04 01 01 lo hi` (angle in degrees, little-endian) |
| Factory reset | `53 08 mode` |
| Spring, damper, friction, inertia | `53 09 01 spring damper friction inertia` (each 0–100) |
| Write pedal curve | `52 mode num` + 4 × (`x` u16 LE, `y` u16 LE), padded to 20 bytes |

Pedal curve profiles: `num` 3 = throttle, 4 = brake, 5 = clutch; `x` 0–4095 (pedal travel), `y` 0–65535 (response). Default points: x = 819, 1638, 2457, 3276; y = 13107, 26214, 39321, 52428.

## State reply (type 208)

| Byte | Meaning |
|---|---|
| 2 | mode |
| 3 | firmware version (low byte) |
| 5 | pedal code (meaning unknown) |
| 6 | gearbox code (meaning unknown) |
| 7 | angle mode (settable angle only when 1) |

Capabilities used by the program: angle needs angle mode 1; force feedback strength works in modes 1, 2, 5, 8; spring/damper/friction/inertia in modes 1 and 5.

## Profile reply (type 209)

Byte 2 is the profile number.

- **0**: 16 mapping bytes from byte 3, for targets `0 1 2 3 4 5 6 7 8 9 10 11 12 13 17 16`
- **1**: 17 mapping bytes from byte 3, for targets `14 15 47 20 21 22 23 24 25 26 27 28 29 30 31 32 33`
- **2**: bytes 3–4 mapping for targets `34 35`; bytes 5–6 angle (u16 LE); then force feedback strength, spring, damper, friction, inertia, reverse flag (bytes 7–12)
- **3, 4, 5**: pedal curve points from byte 3

A mapping byte equal to its own target means "default".

## Target codes / Коды кнопок

`0` View · `1` L3 · `2` R3 · `3` Menu · `4/5/6/7` D-pad up/right/down/left · `8` Y · `9` B · `10` A · `11` X · `12` L1 · `13` R1 · `14` L2 · `15` R2 · `16` Home (MODE) · `17` Share · `20/21/22` throttle/brake/clutch pedal · `23/24` LO-HI up/down · `25` handbrake · `26` gear switch · `27–32` gears 1–6 · `33` gear R · `34/35` steering left/right as a button.

Replacement codes also include `48–50` mouse buttons and keyboard keys: `64–89` A–Z, `90–99` 1–9 and 0, `100–111` F1–F12, and a few others (see `REPL` in the source).

## Unverified / Не проверено

- Behaviour of keyboard and mouse replacement codes in games
- Meaning of the pedal and gearbox state bytes
- Other wheel models or firmware versions

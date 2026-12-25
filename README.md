# ar_wheel_config

**Version 1.0 (first release)** · [Русская версия](README.ru.md)

A desktop tool for configuring the **ARDOR GAMING Silverstone V2** racing wheel from a Windows PC over Bluetooth, instead of the phone app. It sends the same commands as the official *Racing Wheel* app.

> **Unofficial project.** It is not affiliated with, endorsed by or supported by ARDOR GAMING, DNS, LITE STAR ELECTRONICS or the developers of the Racing Wheel app. All names and trademarks belong to their owners. **Use at your own risk**: settings are written to the wheel, and "Reset" restores factory values.

## Features

- **Wheel:** angle (270–900°), force feedback strength and direction, spring, damper, friction, inertia
- **Apply button with verification:** the program reads the settings back and tells you whether the wheel really accepted them
- **Pedal curves** (throttle, brake, clutch): drag the points with the mouse
- **Button remapping** inside the wheel (gamepad buttons, keyboard keys, mouse buttons)
- **Profiles:** save, load, import and export settings (JSON)
- **D-Input / X-Input** switch and device information
- **Live test:** steering wheel, pedals with min/max, all 24 buttons, gear indicator, D-pad
- **Virtual Xbox 360 gamepad** (via ViGEmBus), optional "buttons only" mode, auto-start
- **Auto-connect**, start minimized
- **Built-in help:** calibration steps from the manual
- **Feedback from the app:** report a bug or suggest an idea (opens a pre-filled GitHub issue)

## Requirements

- Windows 10 or 11 with a Bluetooth LE adapter
- The wheel connected to the PC by USB and powered on
- The phone app **closed** (the wheel accepts one Bluetooth connection at a time)
- Optional, for the virtual gamepad: the [ViGEmBus](https://github.com/nefarius/ViGEmBus) driver (installed together with the `vgamepad` package)

## Quick start

**Option A: ready-made program (recommended).** Download `ar_wheel_config.exe` from the [Releases](https://github.com/Sk1LeT1k/ar_wheel_config/releases) page and run it. Windows SmartScreen or an antivirus may warn about an unsigned single-file program; the full source is in this repository.

**Option B: from source, no editor needed.** Install [Python](https://www.python.org/downloads/) (tick *Add Python to PATH*), then double-click `install_and_run.bat`.

**Option C: manually.**

```
pip install -r requirements.txt
python ar_wheel_config.py
```

## How to use

1. Connect the wheel by USB and close the phone app.
2. Click **Find wheel** (the wheel is named `FFB WHEEL ...`), pick it and click **Connect**. The dot turns green and the current settings are read.
3. Change settings and press **APPLY**. A green message means the wheel confirmed the values; a red one shows what it did not accept.
4. Use the **Test** tab to check the wheel, pedals and buttons in real time.

Settings, profiles and the last wheel address are stored in `%USERPROFILE%\.ar_wheel_config`.

## Notes

- If the 270°/900° switch on the back of the wheel is at 270°, the angle cannot be set above it.
- Spring, damper, friction and inertia work only in D-Input mode.
- Calibration is done with buttons on the wheel itself (see the **Help** tab).
- The virtual gamepad is useful when a game does not see the wheel in D-Input mode. If a game shows both the real wheel and the virtual gamepad, you can hide the real wheel with HidHide.

## Known limitations (v1.0)

- The interface is in **Russian only** (an English interface is planned).
- Developed and tested on a single Silverstone V2. Other firmware versions or models may behave differently.
- The meaning of the pedal and gearbox codes in the "Device" card is not documented.
- The program changes wheel settings only; force feedback effects are produced by the game.
- Button remapping uses the same command as the official app; the behaviour of some replacement codes (keyboard, mouse) is not documented.

## Feedback

- **Bug:** open an [issue](https://github.com/Sk1LeT1k/ar_wheel_config/issues/new?template=bug_report.md), or use **Help → Report a bug** in the app. It adds your system info and the latest log lines without personal data.
- **Idea:** open an [issue](https://github.com/Sk1LeT1k/ar_wheel_config/issues/new?template=feature_request.md), or use **Help → Suggest an idea**.
- Pull requests are welcome.

## Build the exe yourself

Double-click `build_exe.bat` (needs Python). The result is `dist\ar_wheel_config.exe`. The `.github/workflows/build.yml` workflow builds it automatically on GitHub when you push a tag such as `v1.0.0`.

## Documentation

[docs/PROTOCOL.md](docs/PROTOCOL.md): the Bluetooth commands used by the program.

`tools/wheel_tester.html` is a standalone browser page for testing the wheel's axes and buttons.

## License

[MIT](LICENSE)

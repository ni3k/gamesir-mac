# Sources, prior art and attribution

GameSir Mac is an independent interoperability project. No GameSir code, firmware images, graphics or other assets are bundled. Wire formats, product IDs and controller behaviour were studied from the following sources:

## GameSir software analysed

- **GameSir Connect 1.14.5 for Windows** (`GameSir Connect Setup 1.14.5.exe`, downloaded from GameSir's public CDN).
  - Extracted NSIS archive → Electron `resources/app.asar` → `dist/electron/main.js` (model table, proxy classes, DLL bindings), `renderer.js`.
  - `resources/dfu/gs_pc3.h` — plain C header with `SAPJoyUniKey`, `SAPJoyUniLightName`, `SAPJoyUniLightMode`, HSV structs and command enum.
  - `resources/dfu/sapjoyuniapis_*.dll`, `mod_t3xs.dll`, `JL_upgradeUtility_x86.dll` (names and roles only; not shipped).
- **GameSir manuals / support pages** for Super Nova, Nova 2 Lite and Nova Lite button combinations, Bluetooth names and platform modes.

## Public reverse-engineering and interoperability projects

- **PadSquire** — <https://github.com/Magniswerfer/padsquire> (AGPL-3.0-or-later). Hardware-verified Nova 2 Lite notes covering GCM over Bluetooth/USB, macOS hidapi behaviour, `0xF4` live state layout, firmware 8201 quirks, USB/JieLi update details. Our GCM command semantics, macOS transport approach, and hardware quirk handling are based on these notes; the project is therefore AGPL-3.0-or-later.
- **Deadband / gamesir-linux-tools** — <https://github.com/broroeror/deadband>, <https://github.com/broroeror/gamesir-linux-tools> (MIT). Capture-backed Super Nova dongle protocol (0x07/0x06 framing, commands, payload layouts, verified read-modify-write strategy, shared-PID device-type check), Cyclone 2/G7/Nova protocol research, macOS notes, and USB capture fixtures. Our Super Nova protocol module and tests are built from those factual captures/layouts.
- **gamesir-hid** — <https://github.com/pedrosegato/gamesir-reverse-engineering> (MIT). Cyclone 2 0x0F register protocol and Node HID reference.
- **SirClient** — <https://github.com/Asion001/SirClient> (MIT/Apache-2.0). GameSir Connect model/PID registry and G7 Pro 8K/G7 Pro XBox protocol notes.
- **OpenJoystickDriver** — <https://github.com/xsyetopz/OpenJoystickDriver> GameSir family testing notes.
- **gamesir-webui** — <https://github.com/Givemegitpls/gamesir-webui>. Notes on extracting GameSir Connect's ASAR, model-specific proxies and DLL architecture.
- **macOS G7 Pro Bluetooth notes** — <https://github.com/arcataroger/gamesir-g7-pro-bluetooth-for-macos> and r/Gamesir community report of the hidden Xbox Bluetooth mode.
- **GameSir Cyclone 2 RE gist** — <https://gist.github.com/NaokoAF/da4c166ed80e569276beee5a57bdeba9>.
- **InputConfig** — <https://inputconfig.com/questions/gamesir-controller-on-mac> for public mode/Bluetooth-name summaries.

## Libraries

- [hidapi](https://github.com/libusb/hidapi) Python bindings (`hidapi` on PyPI) for USB HID on macOS/Linux/Windows.
- [bleak](https://github.com/hbldh/bleak) for Bluetooth LE (CoreBluetooth on macOS).
- Standard library only for the HTTP server, JSON API, UI assets and tests.

## Attribution notes

- GameSir and GameSir Connect are trademarks of their respective owner. This project is unofficial and not endorsed by GameSir.
- Capture values reproduced in tests are factual wire observations from Deadband/PadSquire public fixtures; no source code from those projects is included verbatim. Where our implementation follows their documented algorithms (for example the Super Nova dead-zone rescale formula), it is credited here and the project is distributed under AGPL-3.0-or-later to remain compatible with the AGPL notes it builds on.

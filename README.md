# GameSir Mac

[![Latest release](https://img.shields.io/github/v/release/ni3k/gamesir-mac?label=release)](https://github.com/ni3k/gamesir-mac/releases/latest)
[![Tests](https://github.com/ni3k/gamesir-mac/actions/workflows/tests.yml/badge.svg)](https://github.com/ni3k/gamesir-mac/actions/workflows/tests.yml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](LICENSE)
[![macOS 12+](https://img.shields.io/badge/macOS-12%2B-lightgrey.svg)](#install-on-a-macbook)

An unofficial, macOS-first companion for GameSir controllers: connection/pairing guidance for every family, a full settings editor for the **Super Nova** and **Nova 2 Lite**, and **experimental support** for all other GameSir models — without Windows, a VM, or GameSir Connect.

The app runs a tiny local web server on `127.0.0.1`, opens a control panel in your browser, and talks to the controller through `hidapi` (USB HID) and `bleak` (Bluetooth LE). Everything stays on your Mac; there is no telemetry and no network access required at runtime.

![GameSir Mac settings panel](docs/screenshot.png)

## What you get

| Controller | Connection | Status |
|---|---|---|
| **Super Nova** (T4NPro / “NovaPro”) | 2.4 GHz dongle (`3537:103E`) | **Full settings** — stick & trigger dead zones, button remapping, vibration + test pulse, lighting brightness/speed/effects and per-zone HSV colours, battery, verified writes, backup/restore |
| Super Nova | USB-C (`100E` / DS4 `054C:09CC`) | Play + charging on macOS. GameSir Connect on Windows also lists a wired config mode (`0x100E`, usage page `0xFFFF`); macOS hasn't exposed that vendor channel in our tests yet. Settings stored on-board still apply |
| Super Nova | Bluetooth | **DS4/Switch modes** are native macOS gamepads (input + test only). **Android mode** (`GameSir-Nova Pro`, hold Home + A) exposes the GCM settings channel via **Pair over Bluetooth** (dead zones, features, vibration, remaps, strip lighting, auto-sleep, battery). **Test** reads both Android-mode and DS4 gamepads through the browser Gamepad API |
| **Nova 2 Lite** (T4N2) | USB-C (`3537:100F`) or 2.4 GHz dongle (`3537:1098`) | **Full settings** — 10 dead zones, feature toggles, 19-button multi-target remap, vibration, Home light, quick triggers, live input view, backup/restore/factory reset |
| Nova 2 Lite | Bluetooth LE config channel (`GameSir-Nova 2 Lite_xxxx`, GCM 0x8650) | **Full wireless config** — dead zones, features, L4/R4 remap, vibration, lighting, quick triggers, profile slot, auto-sleep, battery, backup/restore |
| Nova 2 Lite | USB/dongle green (Xbox) mode | Configuration works; for native macOS games switch to blue (DualShock 4) or red (Switch) mode, or run through Steam |
| **All other GameSir families** (Cyclone 2, G7 Pro 8K/XBox, Tarantula Pro/CE, T3XS, Nova Vision, Nova Lite, K2 8K, Tegenaria Lite, G7 SE/HE) | USB / dongle / Bluetooth | **Experimental** — detected as real controller entries and marked **Experimental** in the app. The 0x0F register family (Cyclone 2, G7 Pro 8K, K2 8K, Tegenaria Lite, Tarantula CE) gets firmware info, live Test and a vibration test; other models get Test + connection guide. Settings editing is not enabled yet. Please [open a GitHub issue](https://github.com/ni3k/gamesir-mac/issues/new?template=experimental-controller.yml) with your debug log |

**Demo mode** is opt-in: run `gamesir-mac --demo` to load simulated Super Nova and Nova 2 Lite controllers. When started normally, the app has no demo button or demo prompt and only touches real hardware.

## Download & install

**Download from [GitHub Releases](https://github.com/ni3k/gamesir-mac/releases/latest)** — grab the source archive, extract it, then run `sh scripts/install-macos.sh` from the extracted folder. Release pages also include the built Python wheel/sdist and full release notes ([CHANGELOG.md](CHANGELOG.md)).

Or install directly with Git:

```sh
git clone https://github.com/ni3k/gamesir-mac.git
cd gamesir-mac
sh scripts/install-macos.sh
```

Requirements: Python 3.10+ (Homebrew `brew install python`, or python.org) and macOS 12+.

The installer creates a private venv in `~/.local/share/gamesir-mac/venv`, installs `hidapi` and `bleak`, adds `~/.local/bin/gamesir-mac`, and makes **GameSir Mac.app** in `~/Applications`. After that, open **GameSir Mac** from Spotlight/Launchpad, or run `gamesir-mac` in Terminal. To update later: `cd gamesir-mac && git pull && sh scripts/install-macos.sh` (or download the newer release).

The first time macOS asks whether Terminal/Python may access Bluetooth, allow it (needed only for Nova 2 Lite Bluetooth LE configuration). USB HID needs no permission prompt and no kext.

Try it with simulated controllers: `gamesir-mac --demo`.

Diagnostics: `gamesir-mac --doctor` prints every GameSir USB HID collection and whether it is controllable. For troubleshooting, run `gamesir-mac --debug` (see [Debug logs](#debug-logs)). Uninstall with `sh scripts/install-macos.sh --uninstall`.

## Connect your controller

### Super Nova (Nova / Super Nova)

- **Configure + play over the 2.4 GHz dongle:** set the rear switch to **2.4 GHz**, plug the receiver directly into the Mac, press **Home** to power on, wait for the link light, then open GameSir Mac. It appears automatically and every setting is editable.
- **Play wirelessly with native macOS support:** set the switch to **Bluetooth**, press Home, then hold **Home + B** until channels 2–4 flash quickly for PC/Apple (DualShock 4) mode — or **Home + Y** for Switch mode. Connect “Wireless Controller” or “Pro Controller” in **System Settings → Bluetooth**. macOS reconnects it automatically later.
- **USB-C cable:** a cold plug-in normally enumerates as a DualShock 4 (`054C:09CC`), which macOS reads natively. If it enumerates as XInput (`3537:100E`), macOS has no system driver; use Steam or Bluetooth. GameSir Connect's Windows table also lists a wired T4NPro config mode (PID `0x100E`, usage page `0xFFFF`), but macOS hasn't shown a configurable vendor HID collection for it in our captures yet — plug in USB-C and run `--debug` to check what your Mac enumerates.
- Note: settings are stored on the controller, so changes made over the dongle carry over to Bluetooth and cable play.

### Nova 2 Lite

- **Configure + play over USB-C:** plug a data cable in, then hold **View + Menu** for 2 seconds until the Home light is **green** (PC/Xbox mode). GameSir Mac finds `3537:100F`. For games outside Steam, hold **View + Menu** again until the light is **blue** (DualShock 4, native macOS gamepad) or **red** (Switch mode, Pro Controller). Settings stay on-board.
- **Configure + play over the 2.4 GHz dongle:** plug in the receiver, turn the pad on, make sure the light is green. It appears as `3537:1098` with the same settings as the cable.
- **Wireless configuration over Bluetooth LE:** with the pad off, hold **Home + A** for 2 seconds until the light flashes yellow (Android mode). Click **Pair over Bluetooth** in GameSir Mac and connect the `GameSir-Nova 2 Lite_xxxx` (or Super Nova `GameSir-Nova Pro`) entry. Do this from the app, not System Settings — a BLE entry already connected to macOS stops advertising.
- **Live input** is shown in the app over USB/dongle. Over Bluetooth LE the config channel on firmware 8201 doesn't stream live input.

### “I paired it as DualShock/Switch and don't see settings”

A controller paired in Bluetooth **DualShock 4 / Switch Pro / Xbox** mode is a normal macOS gamepad, so macOS shows it in System Settings → Bluetooth and games can use it. Those standard identities do **not** include GameSir's configuration channel:

- GameSir Mac now lists Bluetooth-connected gamepads under **Controllers** with **Connected · Input only** and the relevant instructions. Click it to read how to configure that model.
- **Nova 2 Lite:** configure over USB-C / 2.4 GHz dongle (green mode), or pair the separate BLE channel `GameSir-Nova 2 Lite_xxxx` in Android mode (`Home + A`, yellow flash) using **Pair over Bluetooth**.
- **Super Nova:** configure over the 2.4 GHz dongle or Bluetooth Android mode (`GameSir-Nova Pro`, hold Home + A, connect via **Pair over Bluetooth** — don't pair it in System Settings first). DS4/Switch modes are input-only for settings; **Test** reads them (and Android mode) through the browser Gamepad API. USB-C configuration depends on the wired vendor channel that macOS may or may not expose.
- If a USB-connected controller still doesn't appear, run `gamesir-mac --debug` and share the log file.

### Experimental support for all other controllers

Every other known GameSir model is now listed under **Controllers** with an **Experimental** badge instead of being guide-only:

- **0x0F register family** (Cyclone 2, G7 Pro 8K, K2 8K, Tegenaria Lite, Tarantula CE): opens the `0xFFF0` vendor HID collection, reads the firmware version, streams live input (Test tab), and supports a vibration test. Settings editing is intentionally read-only until each model's profile map is verified on hardware.
- **Other models** (Nova Vision, Tarantula Pro, T3XS, Nova Lite, G7 Pro XBox, G7 SE/HE, unknown GameSir PIDs, Bluetooth gamepads): listed as experimental with the Test tab and per-model pairing/connection guide.
- **Experimental banner**: every experimental device shows a warning banner with a **Report issue on GitHub** button. If something doesn't work, run `gamesir-mac --debug --new`, reproduce it, click **Debug log** to download the log, and attach it to the GitHub issue. The issue template asks for the model, PID, connection, what works and what fails.

Use the **Pairing guides** list in the sidebar for per-model button combinations (G7 Pro XBox hidden Bluetooth Xbox mode, Cyclone 2, Tarantula, Nova Lite, G7 SE, etc.) and macOS compatibility notes.

## Using the app

- **Settings** — changes stay local in the editor until you press **Apply to controller**. Every write is read back and verified; on a mismatch or failure the original value is restored and nothing is saved (Super Nova blocks are only committed with GameSir's `save_config_page` after all writes verify).
- **Test controller** — real-time stick/button/trigger check for configurable controllers and Bluetooth gamepads, including Android mode. Uses the browser Gamepad API as a fallback when the built-in HID monitor can't open the input collection. One-click **Send test pulse** previews vibration.
- **Connect & modes** — step-by-step instructions for every connection type, tailored to your model, with a shortcut to macOS Bluetooth settings.
- **Profiles & backup** — download/copy a full controller backup, restore from a file with rollback, restore factory defaults (Nova 2 Lite), save unlimited named local profiles, load them into the editor, apply with one click, export/import JSON.
- **Hot-plug friendly** — the sidebar polls USB every few seconds and connects automatically when a supported controller appears. Bluetooth-connected DualShock/Switch/Xbox gamepads also appear in the sidebar, marked **Connected · Input only**, with model-specific guidance. Launching the app while it is already running just re-opens the existing panel.
- **Experimental controllers** — marked with an **Experimental** badge and a GitHub issue banner. Register-family controllers expose firmware, live Test and vibration test; other models expose Test and connection help while their settings protocols are still being mapped.

### Safety rails

- The Super Nova dongle's USB ID `0x103E` is shared with the Tarantula Pro. GameSir Mac always asks the pad for its device type and **refuses to write unless it reports type 3 (Super Nova)**.
- Choices known to be dangerous on this firmware are blocked: outer stick dead zone above 25% on Nova 2 Lite (firmware 8201 overflows), toggles the firmware ignores over USB, remapping buttons the connection doesn't expose, and dead zones past a curve's end point.
- **No firmware flashing.** This app deliberately does not enter update mode or write flash. Use GameSir's official Windows app or PadSquire for firmware updates.
- Only loopback HTTP is exposed; API calls need a random launch token and the `Host` header must be loopback.

## CLI

```sh
gamesir-mac                 # start UI and open the browser
gamesir-mac --demo          # start with simulated controllers (demo is hidden otherwise)
gamesir-mac --debug         # record a detailed, token-redacted troubleshooting log
gamesir-mac --debug-log /tmp/gs.log   # choose the debug log path
gamesir-mac --no-open       # start UI without opening a browser
gamesir-mac --doctor        # print USB HID diagnostics
gamesir-mac --scan-bt       # scan for BLE config channels and exit
gamesir-mac --port 8765     # fixed port
gamesir-mac --new           # force a second instance (needed for a separate --debug run)
```

## Debug logs

When something fails to connect or a setting errors, run:

```sh
gamesir-mac --debug --new
```

This writes a timestamped log file (default `~/Library/Logs/GameSirMac/debug-YYYYMMDD-HHMMSS.log` on macOS, `~/.local/state/gamesir-mac/` on Linux) and prints its path. The log records:

- environment info (macOS version, Python, hidapi/bleak versions), every GameSir USB HID collection with its usage page/interface/path
- macOS Bluetooth state (`system_profiler SPBluetoothDataType -json`) at startup and around BLE scans
- every Bluetooth LE scan result, connect attempt, exception and GATT write/read, including raw hex frames
- every USB GCM/Super Nova request and reply frame, timeouts and errors
- every local HTTP API request/response error and full tracebacks
- `--debug` also enables the **Debug log** button in the app header and a **Debug log** card under **Profiles & backup** to download the current file.

Launch tokens and auth cookies are automatically redacted. The log may still contain your controller's MAC/Bluetooth address and local username in file paths, so review it before posting publicly.

Reproduce the failure (e.g. pair the controller, open Pair over Bluetooth, click Connect, apply a setting), stop the app with `Ctrl+C`, then share the printed `.log` file. `gamesir-mac --debug --doctor` also saves a diagnostic snapshot useful for USB detection problems.

Share the printed `.log` file directly, or use the private upload link provided separately (not included in this repository).

## Development and tests

```sh
cd gamesir-mac
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The suite has ~73 tests covering GCM framing, Super Nova capture-backed byte layouts (including GameSir Connect capture cases), read-back verification and rollback, backups, both simulators, the registry, experimental 0x0F register framing/state parsing and the HTTP server/UI assets. No hardware is needed. The JavaScript is dependency-free; run `node --check src/gamesir_mac/web/app.js` for a syntax check.

To work on the UI without installing: `PYTHONPATH=src python3 -m gamesir_mac.cli --demo`.

Project layout:

```
src/gamesir_mac/
  protocols/gcm.py         GCM framing + commands (Nova 2 Lite) and Super Nova framing helpers
  protocols/supernova.py   Super Nova (T4NPro) request/reply protocol + layouts
  protocols/register.py    experimental 0x0F register protocol (Cyclone 2 family)
  transports/hid_usb.py    hidapi transports for both USB config channels
  transports/register_hid.py experimental 0xFFF0 register transport
  transports/ble.py        bleak transport for Nova 2 Lite BLE GCM
  devices/supernova.py     verified read-modify-write session
  devices/nova2lite.py     GCM session (USB + BLE)
  devices/experimental.py  experimental register session (info, live Test, vibration)
  simulator.py             in-memory controllers used by demo mode and tests
  registry.py              model/PID table and pairing guides
  manager.py               discovery, hot-plug, active session, Bluetooth
  server.py, cli.py        loopback HTTP server + command line
  web/                     single-page UI (vanilla JS/CSS, offline)
docs/PROTOCOL.md           reverse-engineering report and protocol reference
docs/MODELS.md             model/PID/status table
docs/SOURCES.md            prior art and attribution
```

## Known limitations

- Full settings are implemented for **Super Nova** and **Nova 2 Lite**. Other families have **experimental** support: register-family controllers expose firmware, live Test and vibration test; other models expose Test and connection help. Settings editing for them is not implemented yet — please file a GitHub issue with a debug log to help prioritise models.
- No firmware updates (intentional).
- Super Nova live input isn't exposed on the dongle's config channel; the Live tab explains this. Nova 2 Lite live input works over USB/dongle, not over the BLE config channel.
- Super Nova Bluetooth lighting uses the single centre strip colour (the firmware ignores left/right colours and cycles colours itself in Flow/Rainbow effects, so the colour picker is hidden for those). Radar requires firmware 1.15+ and is disabled on older firmware. Vibration/remap/dead zone writes use the verified layouts.
- macOS Bluetooth permissions are granted per host app (Terminal, iTerm, the .app launcher). If scanning fails, check **System Settings → Privacy & Security → Bluetooth**.
- `hidapi` opens a HID collection exclusively on macOS. Close GameSir Connect (in a VM) or other tools while using the app.

## Community & support

- **Questions / setups / general chat:** [GitHub Discussions](https://github.com/ni3k/gamesir-mac/discussions)
- **Bugs / connection problems:** [open an issue](https://github.com/ni3k/gamesir-mac/issues/new/choose) with a debug log (`gamesir-mac --debug --new` → reproduce → click **Debug log**).
- **Experimental controllers:** try your controller, then share the debug log in the [experimental controller issue template](https://github.com/ni3k/gamesir-mac/issues/new?template=experimental-controller.yml). Reports for Cyclone 2, G7 Pro 8K, Tarantula, T3XS, Nova Vision, Nova Lite, G7 SE and other models directly help prioritise full support.
- **Contributing:** see [CONTRIBUTING.md](CONTRIBUTING.md). Protocol captures, tests, UI fixes and documentation improvements are welcome.
- **Support the project:** star the repo ⭐, share it with other GameSir/macOS users, report issues with logs, or contribute code and hardware findings.

## Credits and license

Built by studying GameSir Connect 1.14.5 and public interoperability reverse-engineering notes; see [docs/SOURCES.md](docs/SOURCES.md) and [docs/PROTOCOL.md](docs/PROTOCOL.md). No GameSir code, firmware, or assets are included. This project is not affiliated with or endorsed by GameSir.

Licensed under **AGPL-3.0-or-later** (see `LICENSE`). The protocol work builds on AGPL-licensed PadSquire notes and MIT-licensed Deadband/gamesir-hid research; attribution is in docs/SOURCES.md.

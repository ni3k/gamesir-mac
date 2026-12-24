# GameSir models, USB IDs and support status

GameSir's USB vendor ID is `0x3537` (except Bluetooth/cable identities that emulate other vendors' controllers). Product IDs below come from GameSir Connect 1.14.5's internal device table (`app.asar/dist/electron/main.js`), the GameSir manuals and public compatibility notes.

| Model | Family / Connect name | USB PIDs | Config channel | This app |
|---|---|---|---|---|
| **Super Nova** | T4NPro / “NovaPro” | Wired `0x100E`; 2.4 GHz dongle `0x103E` (shared with Tarantula Pro); cold cable / DS4 mode `054C:09CC` | Dongle vendor page `0xFFA0`, reports `0x07`/`0x06`; BLE `GameSir-Nova Pro` scanned via GCM 0x8650 | **Full settings** over dongle (verified); Bluetooth native DS4/Switch; USB-C wired config exists in GameSir's Windows table (usage page `0xFFFF`) but not exposed on macOS in our captures yet |
| **Nova 2 Lite** | T4N2 | Wired `0x100F`; dongle `0x1098`; idle dongle `0x2106` | USB/dongle vendor page `0xFF7A`; BLE GCM `0x8650` (`GameSir-Nova 2 Lite_xxxx`) | **Full settings** over USB/dongle, plus BLE config; live input over USB/dongle |
| Nova Lite (original) | T4N lite | — | unknown | **Experimental** — Test + connection guide (do not cross-flash with Nova 2 Lite) |
| Nova Vision | N2S | `0x1141` wired, `0x10BD` dongle | vendor DLL (N2S_Execute) | **Experimental** — Test + connection guide |
| Cyclone 2 | C2 | `0x101D`, `0x1053` wired; `0x100B`, `0x102A` dongle; `0x0575` extras mode | 0x0F register protocol on `0xFFF0` | **Experimental** — firmware, live Test, vibration test |
| G7 Pro 8K | G7Pro / G7ProCE | Wired `0x1032`, `0x1034`, `0x10B7`, `0x10C5`, `0x10C7`, `0x10C9`, `0x10CB`, `0x10CD`, `0x10FB`, `0x10FD` (+1 for dongles) | 0x0F register protocol on `0xFFF0` | **Experimental** — firmware, live Test, vibration test |
| G7 Pro XBox | G7ProXBox (Nexus) | `0x10BA` wired, `0x10BB` dongle, `0x1022` HID fallback; BT `045E:02FD` | Xbox GIP | **Experimental** — Test + connection guide (incl. hidden Xbox BT mode) |
| Tarantula Pro | T3Pro | `0x1050` wired, `0x103E` dongle (shared with Super Nova) | vendor DLL | **Experimental** — Test + connection guide; shared dongle is detected and refused unless type 3 |
| Tarantula CE | T3CE | `0x090D`, `0x103D` | 0x0F register protocol | **Experimental** — firmware, live Test, vibration test |
| T3XS | T3XS | `0x105A` wired, `0x10BE` dongle | vendor DLL | **Experimental** — Test + connection guide |
| K2 8K / Cyclone 3 reports | K2 | `0x108E` wired, `0x109F` dongle | 0x0F register protocol | **Experimental** — firmware, live Test, vibration test |
| Tegenaria Lite | T3Lite | `0x1093` wired | 0x0F register protocol | **Experimental** — firmware, live Test, vibration test |
| G7 SE / HE | G7SE | `0x1010`, `0x1069`, `0x1082`, `0x10A0` | Xbox GIP / Nexus | **Experimental** — Test + connection guide |

## Mode cheatsheet

### Super Nova

| Mode | How | macOS sees |
|---|---|---|
| 2.4 GHz receiver | Rear switch to 2.4 GHz, plug receiver, turn pad on | XInput `3537:103E` (config channel `0xFFA0`; games need Steam unless Bluetooth) |
| Bluetooth DS4 / PC / Apple | Switch to Bluetooth, hold Home + B for 2 s | “Wireless Controller” (DualShock 4) — native |
| Bluetooth Switch | Hold Home + Y | “Pro Controller” — native |
| Bluetooth Android | Hold Home + A | “GameSir-Nova Pro” |
| USB-C cold plug | Plug in | Usually DualShock 4 `054C:09CC` — native |
| USB-C when already on in Xbox mode | Plug in while linked | `3537:100E` XInput on Linux/macOS (Windows GameSir Connect lists a wired config mode here) |

### Nova 2 Lite

| Mode | How | macOS sees |
|---|---|---|
| Green (PC/Xbox) | Hold **View + Menu** 2 s until green | USB/dongle XInput + vendor config `0xFF7A`; games need Steam |
| Red (Switch) | Press again until red | Switch Pro Controller — native |
| Blue (PlayStation) | Press again until blue | DualShock 4 (`054C:09CC`) — native |
| Bluetooth Android | Off + hold **Home + A** 2 s until yellow | Classic “GameSir-Nova 2 Lite” + BLE config “GameSir-Nova 2 Lite_xxxx” |
| Bluetooth pairing reset | Hold **Home + Screenshot** 2 s | Re-enters pairing |

## Experimental support

All models not marked **Full settings** are marked **Experimental** in the app. Register-family controllers that expose the `0xFFF0` collection are opened read-only over the `0x0F` protocol (firmware version, live input state, vibration test). Other models get the Test tab (browser Gamepad API fallback) plus connection guidance. Every experimental device shows a GitHub issue banner. Please capture a debug log with `gamesir-mac --debug --new`, reproduce the problem, and attach the downloaded log to a [GitHub issue](https://github.com/ni3k/gamesir-mac/issues/new?template=experimental-controller.yml).

## Adding full support for another family

1. Add its protocol module under `src/gamesir_mac/protocols/` and a session under `devices/` implementing `Session` (read settings, `apply` with read-back verification, backup/restore).
2. Add the transport if it differs (e.g. 0x0F over `0xFFF0`, GIP over raw USB, vendor DLL protocol reimplemented from captures).
3. Register the model and session creation in `manager.py`, mark `config="full"` in `registry.py`, and add schema/tests with capture-backed byte fixtures.
4. Never write to a shared identity until the device has been positively identified.

# Changelog

## v0.1.0 — first public release (2026-12-26)

First public build of **GameSir Mac**, an unofficial macOS companion for GameSir controllers.

### Full settings support

- **Super Nova** over the 2.4 GHz dongle and Bluetooth Android mode: dead zones, remapping, vibration, lighting (presets, effects, colour picker, speed), battery, backup/restore, verified writes and rollback.
- **Nova 2 Lite** over USB-C, 2.4 GHz dongle and Bluetooth LE config channel: dead zones, feature toggles, remapping, vibration, lighting, quick triggers, profile slots, auto-sleep, battery, live input, backup/restore/factory reset.
- Live **Test controller** tab with DS4 HID and browser Gamepad API fallback.
- **Demo mode** (`--demo`) with simulated controllers for trying the UI without hardware.
- **Debug log** capture (`--debug`) with token redaction and in-app download.

### Experimental support for all other controllers

- All other known GameSir models are now detected and marked **Experimental**.
- **0x0F register family** (Cyclone 2, G7 Pro 8K, K2 8K, Tegenaria Lite, Tarantula CE): firmware info, battery/live input state and vibration test over the `0xFFF0` HID collection.
- Other models (Nova Vision, Tarantula Pro, T3XS, Nova Lite, G7 Pro XBox, G7 SE/HE, Bluetooth gamepads, unknown GameSir PIDs) get an experimental entry with Test and connection guidance.
- Experimental devices show a **Report issue on GitHub** banner. The issue template asks for a debug log so protocol support can be improved.

### UI and reliability

- Redesigned lighting editor with live preview and presets: Solid red, Ice, Sunset, Forest, Flow, Rainbow, Off.
- Flow/Rainbow hide the colour picker because the firmware cycles colours itself; Radar is disabled on Super Nova firmware older than 1.15.
- App-wide loading feedback: boot scan screen, top progress bar, busy status chip, button spinners and blocking overlays for Apply, Bluetooth connect, restore, factory reset and profile apply.
- Settings lock while applying so edits cannot be lost mid-write.
- BLE disconnect detection and dead-session cleanup; Android-mode HID input monitor with browser Gamepad API fallback.

### Documentation and community

- GitHub issue templates for bugs and experimental controller reports.
- Automated test and release workflows.
- Model/PID table, protocol reference, sources and licensing in `docs/`.

### Known limitations

- Full settings are limited to Super Nova and Nova 2 Lite; other models are experimental/read-only for now.
- No firmware flashing or update mode.
- Super Nova USB-C direct configuration is not exposed on macOS in our captures; use the dongle or Bluetooth Android mode.

Licensed under **AGPL-3.0-or-later**.

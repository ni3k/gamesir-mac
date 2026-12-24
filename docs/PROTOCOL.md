# Reverse-engineering notes and protocol reference

This document records how GameSir Mac talks to GameSir controllers, what was taken from GameSir's own Windows software, and which parts are verified against real hardware captures versus statically decoded.

**Confidence labels**

- **[capture]** — byte-for-byte observed in USB captures of GameSir Connect driving a real controller (from the public Deadband research, re-checked against our parsers/tests).
- **[header]** — read from GameSir's plain C header `resources/dfu/gs_pc3.h` shipped inside GameSir Connect 1.14.5.
- **[js]** — read from GameSir Connect's `resources/app.asar` main process bundle.
- **[macOS]** — confirmed on macOS hardware in PadSquire's interoperability notes (hidapi on the vendor channel).
- **[static]** — decoded from Android/DLL/code but not exercised on hardware in this build.

No GameSir source code, firmware or assets are redistributed. The app re-implements the wire protocols in clean Python for interoperability.

---

## 1. What is inside GameSir Connect 1.14.5 (Windows)

`GameSir Connect Setup 1.14.5.exe` is an NSIS installer. Extracting `$PLUGINSDIR/app-32.7z` yields an Electron app:

- `resources/app.asar` (108 MB) — extract with the ASAR header format (uint32 at offset 4 = header size, base = 8 + header size). Key files:
  - `dist/electron/main.js` (~842 KB minified) — all HID/SAPJoy/model logic and the device/model table.
  - `dist/electron/renderer.js` (~5 MB) — Vue UI and default profiles.
- `resources/dfu/` — plain TypeScript sources (`fwDownloader.ts`, `uDiskDfuUtil.ts`, `udiskDllWarpper.ts`), **`gs_pc3.h`** (vendor command enum, key enums, light/axis structs), and Windows x86 DLLs:
  - `sapjoyuniapis_t4n2_x86_v2606151.dll` — Nova 2 Lite (T4N2), GCM/SAPJoy channel
  - `sapjoyuniapis_x86_v1.0.16.dll` — newer vendor-DLL models (T3XS/N2S/T3Pro)
  - `mod_t3xs.dll`, `JL_upgradeUtility_x86.dll`, `jl_firmware_upgrade_x86.dll`, `sapjoyuniapis_run.exe`, `XInput1_4.dll`, `XInputUtil_x86.dll`
  - `JL_upgradeUtility.dylib` — even GameSir ships a macOS JieLi updater library
- Runtime model objects in `main.js` use `ProductType` / `Model` names. Important names:
  - `T4NPro` / **“NovaPro”** is the retail **Super Nova** (PIDs `0x100E` wired, `0x103E` wireless).
  - `T4N2` / “Nova 2 Lite” (PIDs `0x100F` wired, `0x1098` wireless).
  - `N2S` / **“NOVA VISION”** (PIDs `0x1141` wired, `0x10BD` wireless) — not the Super Nova, despite the “N2S” firmware identifier shared by the Super Nova family in JieLi firmware names.
  - `T3Pro` Tarantula Pro (`0x1050`, wireless `0x103E`), `T3CE` Tarantula CE, `G7ProCE` G7 Pro 8K, `C2` Cyclone 2, `K2`, `T3Lite`, `T3XS`.
- Two transport styles in the app:
  1. Pure JS packet building over HID report `0x0F` for some families (Cyclone 2, T3 Lite, etc.).
  2. Closed Windows DLLs via `ffi-napi` (`sapjoyuniapis_*`, `mod_t3xs`) for Nova 2 Lite, Super Nova, Nova Vision, T3 Pro, T3XS. The Super Nova protocol is not visible in JS; it was recovered from USB captures (Deadband) and corroborated by our extraction of the command/layout enums in `gs_pc3.h`.
- `gs_pc3.h` gives authoritative names used by the UI:
  - Light names: `HomeLight = 0`, `PedestalLight = 1`, `LeftLight = 2`, `RightLight = 3`, `PanelLight = 4`, `ABXYLight = 5`, `BAYXLight = 6`.
  - Light modes: `LightOff = 0`, `LightAlwaysOn = 1`, `LightBreathing = 2`, `LightPhantomColor = 3`, `LightStreamer = 4`, `LightRadar = 5`.
  - Key enum `SAPJoyUniKey`: B=0, A=1, Y=2, X=3, L1=4, L2=5, L3=6, R1=7, R2=8, R3=9, Minus=10, Plus=11, D-pad L/R/U/D=12–15; stick-direction keys `0xEF–0xFE`; outer directions 24–31; gyro 32–35; M1–M10 36–45; NC=255.
  - HSV colour struct: 16-bit hue, 8-bit saturation, 8-bit value (on the wire in the Super Nova block format hue is compressed to one byte 0–255).

---

## 2. Super Nova (T4NPro) dongle protocol

**Identities**

| Setup | VID:PID | Notes |
|---|---|---|
| Wired (Xbox/XInput mode) | `3537:100E` | GameSir Connect's Windows table lists this as a config mode (usage page `0xFFFF`), but Linux/macOS captures so far show only XInput, no vendor HID collection |
| Cold wired plug / DS4 emulation | `054C:09CC` | Standard DualShock 4 HID; native on macOS |
| 2.4 GHz dongle (PC mode) | `3537:103E` | **Shared with Tarantula Pro**; dongle names itself “GameSir-Dongle” |

Because `0x103E` is shared, every session first sends `get_device_info` and requires **device type 3** (`03`) before any write. A Tarantula Pro answers a different type and is refused.

**Transport [capture]**

The dongle exposes interface 1 with several HID collections; the vendor collection on usage page `0xFFA0` (usage 1) carries:

```
request    07 <len> <group> <op> <payload...>      32-byte interrupt OUT, zero padded
get reply  06 <len> <group> <op> <data...>         64-byte interrupt IN
set reply  06 04    <group> <op> <status>          status 00 = success
```

`len` counts every byte after the report ID, itself included. On macOS hidapi reports the collection with `PrimaryUsagePage 0xFFA0`; the same packet layout applies (numbered report ID included).

The dongle also sends unsolicited reports in the same framing:

- `06 1a 0a 03 ...` — live pad state (sticks, buttons, RGB triplets)
- `06 05 0a 0d <flags>` — a setting changed on the pad

**Command table [capture]**

| Group/op | Name | Payload |
|---|---|---|
| `02/01` `02/02` | set/get stick curve | `[stick, page]` (0=left, page 0) |
| `02/03` `02/04` | set/get stick mapping | `[stick]` |
| `03/01` `03/02` | set/get trigger param | `[trigger]` (0=LT, 1=RT) |
| `04/02` `04/04` | get motion curve/mapping | read-only |
| `05/01` `05/02` | set/get key mapping | get: `[page, key]`, set: 16-byte block |
| `06/01` `06/02` | set/get vibration | 6 bytes |
| `07/01` `07/02` | set/get light param | 3 bytes: brightness, speed, mode |
| `07/03` `07/04` | set/get light colour | 13 bytes: zone + 4 HSV triplets |
| `08/03` | save config page | none; commits staged block writes |
| `09/02` | get D-pad param | 4 bytes |
| `0A/01` | get device info | body: `03 01 06 <6-byte addr> <battery> 00` |
| `0A/04` | vibration test | `[left, right, 0, 0]`; one short pulse, stores nothing |
| `84/01` | get version | payload `[02]` |

**Block layouts [capture]**

Factory values from capture 01:

```
get_device_info   03 01 06 000000000000 64 00      battery byte 9 = 0..100, 0xFF = charging
get_vibrate_param 4b 4b 00 00 4b 4b                 bytes 0/1 = left/right grip %, factory 75/75
get_light_param   2a 32 01                          brightness 42, speed 50, mode 1 (always on)
get_stick_curve   00 00 00 00 00 00 00 01 32 | 05 00 14 10 35 32 55 54 64 64 | 00 32
get_trigger_param 00 00 0a 14 | 05 00 13 10 32 32 51 54 5f 64 | 00 32
```

- **Stick curve (21 bytes)**: `stick, page, key, trigger, h,s,v colour, type, axis ratio`, then a 10-point list at offset 9: `dz_begin, anti_dz_begin, x0,y0, x1,y1, x2,y2, dz_end, anti_dz_end`, then `curve_type, curvature`.
- **Trigger param (16 bytes)**: `trigger, hair_type, hair_begin, hair_end`, 10-point list at offset 4, then `curve_type, curvature`.
- **Key mapping (16 bytes)**: `page, key, trigger, h,s,v, source_code, toggle, turbo_mode, turbo_times, mapping_type, count, code0..3`. Factory buttons map to themselves (`type=1, count=1, code=source`).
- **Light colour (13 bytes)**: `zone + 4 × (h8, s, v)`. Zones captured: `0x00` Home (1 slot), `0x04` Panel (1 slot), `0x05` ABXY (4 slots: hues 0x55, 0x00, 0xAA, 0x2A at s=100, v=6), `0x06` BAYX alternate layout (4 slots). Struct/name mapping from `gs_pc3.h`.
- **Vibration test** frame: `07 07 0a 04 <left> <right> 00 00`; values act as a strength preview and drive both motors on a real pad (side selection is not possible with this test command).
- **Save**: every set is followed by `07 03 08 03` (`save_config_page`) in GameSir's app. GameSir's app rewrites bytes 4–5 of `vibrate_param` as zero on writes although the pad reads back 75; our read-modify-write sends back the read bytes, which hardware tests confirm works.

**Dead-zone rescaling [capture]**

GameSir's app does not store a single dead-zone number alone: when changing the begin dead zone it rescales the three curve X points as

```
x' = round_half_up(dz_new + (x - dz_old) * (end - dz_new) / (end - dz_old))
```

and keeps Y, anti-dead zones and end dead zone unchanged. For a curve still shaped like the factory curve (normalised X within 5% tolerance, all other values exact), the rescale is always computed from the factory reference points (20,53,85 for sticks; 19,50,81 for triggers) so repeated edits do not accumulate rounding drift and returning to 5 restores the exact factory bytes. Our tests reproduce GameSir Connect captures 04 (stick dead zone 5→3→10) and 05 (trigger 5→4→7→10) byte-for-byte.

**Write safety**

`devices/supernova.py` implements: identify (type 3) → read current block → build new block with only the intended field changed → set → read back → compare. On mismatch/failure the old block is written back, earlier blocks in the same Apply are rolled back, and `save_config_page` is **never** sent unless every write verified. Backups contain all blocks (including read-only D-pad/motion blocks for comparison); restore only writes blocks whose set layout is confirmed and reports any remaining diff.

**Read-only blocks (not written)**

`dpad_param` (set writes 6 bytes vs 4 read), `motion_curve`, `motion_mapping`; `stick_mapping` is written unchanged by GameSir's app around stick-curve edits but not exposed here.

**What was verified in this build**

Framing, layouts, rescale maths, write verification, rollback, backup/restore and capture byte expectations are covered by unit tests against GameSir Connect capture data. On hardware, Deadband verified remaps, vibration, stick/trigger dead zones over the dongle; we additionally expose lighting parameter and colour blocks with the same read-modify-write verification, and recommend downloading a backup first.

---

## 3. Nova 2 Lite (T4N2) GCM protocol

**Identities [capture/macOS]**

| Mode | Identity | Interfaces |
|---|---|---|
| Wired green (PC/Xbox) | `3537:100F` | if0 Xbox 360 XInput; if1 HID keyboard/consumer; if2 vendor HID page `0xFF7A`, 64-byte unnumbered reports |
| 2.4 GHz dongle green | `3537:1098` | Same three interfaces |
| Dongle idle (no pad) | `3537:2106` | Vendor page present, no pad protocol |
| Blue (PlayStation) wired/dongle | `054C:09CC` | Stock DualShock 4 HID, no vendor channel |
| Red (Switch) | Switch Pro identity | Native macOS support, no config channel |
| Bluetooth Android | classic “GameSir-Nova 2 Lite” + BLE “GameSir-Nova 2 Lite_xxxx” | BLE service `0x8650`, characteristics `0x8655` / `0x865F` |
| Bluetooth DFU | “GameSir-Nova 2 Lite_DFU” | Firmware update only |

On macOS, `AppleUserUSBHostHIDDevice` binds the vendor interface and hidapi/IOHIDManager opens it without root or kext. hidapi opens it exclusively; close other apps using it.

**Framing**

```
[cmd, subtype, length, body..., checksum]
length   = total frame length including checksum
checksum = sum of all preceding bytes & 0xFF
```

Two commands lack a length byte: `0x01` basic info (`01 01`) and `0x1F` key mapping. Over USB the 64-byte report is preceded by report ID `0x00` on writes; reads return 64 bytes starting at the command byte. Replies appear in three shapes:

1. A normal frame with its own length and checksum (e.g. host info `24 01 05 52 7c …`).
2. The request echoed with the value filled in and a checksum over all 64 bytes (dead zones, features).
3. No-length-byte commands (`0x1F`) zero-padded, checksum at the end of the meaningful frame.

Our `trim_report()` handles all three.

**Commands used by the app**

| Cmd | Shape | Meaning |
|---|---|---|
| `01 01` | raw 2 bytes | basic info: MAC, hw, radio, firmware (e.g. 7701/8201), date, GCM version, battery (`0xFF` = charging) |
| `24 01 04` | GCM | host info; byte 3 = battery (bit 7 charging, low 7 bits %) |
| `07 <zone> 06` | small query/set | 10 dead zones: 1/2 stick inner, 3/4 outer, 5/6 trigger front, 7/8 trigger full-press, 9/10 stick anti-dead zone |
| `23 <feature> 06` | small query/set | feature toggles: 0x01 D-pad diagonal lock, 0x02 low battery warning, 0x03 swap sticks, 0x04 swap left stick/D-pad, 0x05 swap stick axes, 0x06–0x09 invert axes, 0x10/0x11 raw stick output, 0x12 play while charging, 0x13 auto power on dock, 0x15 swap LB/LT, 0x16 swap RB/RT |
| `26 01 06` | small query/set | auto-sleep minutes (BLE) |
| `25 01 0D` | special | vibration: 8 body bytes `L grip, L trigger, L trigger pressed, L sync, R grip, R trigger, R pressed, R sync` |
| `04 <l> 08 <r> 08 00 08 00 08` | raw report | vibration test drives grip motors (percent) |
| `05 08` | GCM | Home button light: query `[05,08,6,0,key,0]`; set `[05,08,10,1,key,R,G,B,effect,0]`; reset action 2 |
| `F1` | GCM | USB/dongle key mapping: query `[F1,0,9,key,0,0,0,0,0]`; set `[F1,1,9,key,n,t1,t2,t3,0]` (1–3 targets); reset action 2 |
| `1F` | no-length | Bluetooth mapping for L4/R4: `[1F,action,map_id,target,flag,sum]`; flag `FF` disabled, `FE` macro, `01` keyboard, else second gamepad key |
| `21` | GCM | quick trigger: `[21,action,L,R,sum]`; 1 = on, 2 = off |
| `29` | GCM | profiles: query `[29,1,5,0,0]` → total,current; switch `[29,1,6,1,slot,0]` (BLE) |
| `15` | GCM | restore factory defaults |
| `F3 01 05 <mode>` | GCM | enable live state stream: 0 off, 1 original, 2 mapped |
| `F4` | input stream | live state report (below) |

**Live state report `0xF4` [capture]**

```
byte 0  F4
byte 1  00
byte 2  length (0x17 = 23)
byte 3  00
byte 4  A=01 B=02 X=08 Y=10 LB=40 RB=80
byte 5  LT=01 RT=02 View=04 Menu=08 Home=10 L3=20 R3=40 Capture=80
byte 6  D-pad up=01 down=02 left=04 right=08
byte 7  M=40
8..15   left stick X,Y and right stick X,Y: int16 LE, up/right positive, ±32767
16,17   LT, RT analog 0..255
18 00, 19 FF, 20-21 firmware hex digits (e.g. 82 01), 22 = sum(bytes 0..21)
```

**Connection-specific quirks (hardware-verified by PadSquire on firmware 7701/8201)**

- Green mode is required for USB/dongle configuration. Blue mode is a stock DualShock 4 with no vendor channel.
- **Outer dead zone > 25% overflows firmware 8201** (stick at full tilt wraps to the opposite extreme). The app caps the UI at 25% and backend refuses larger values.
- Anti-dead zone (9/10) is stored but not applied by cable/receiver on 8201; untested over Bluetooth.
- Six toggles read back unchanged over USB/dongle on 8201: low battery warning, swap sticks, invert sticks XY, play while charging, swap LT/LB, swap RT/RB. The UI disables them on USB and the backend refuses to pretend they applied; change them over Bluetooth.
- Vibration strength is floored by firmware to multiples of 25 in some paths; Nova 2 Lite has no trigger motors.
- USB `F1` remap accepts only gamepad targets (refuses stick directions and "none"). Bluetooth `1F` exposes only L4/R4, one target each (stick directions require firmware ≥ 6900 and are not offered here).
- Auto-sleep and profile slots have no reply over USB on this firmware; they are exposed over BLE only.
- **BLE GCM roles (hardware logs + Android app research):** service `0x8650` has two vendor characteristics. Write commands to `0x865F` using **write without response** (`WRITE_TYPE_NO_RESPONSE`); writing with response returns `GATT Protocol Error: Write Not Permitted` (observed in a macOS debug log on GameSir-Nova Pro). Replies arrive as notifications on `0x8655` (some firmware also notifies on `0x865F`). Our transport enumerates the GATT table, logs properties, selects a writable characteristic/mode, retries the alternative mode on failure, subscribes to notifications on both, and falls back to reading whatever characteristic is readable.
- **Android mode vs DS4 mode:** the controller only exposes the GCM settings service in Android mode (`GameSir-Nova Pro` on Super Nova, `GameSir-Nova 2 Lite_xxxx` on Nova 2 Lite). In DS4 mode it emulates a Sony DualShock 4 (`054C:05C4`/`09CC`), which carries input/rumble only. On macOS, pairing a GameSir BLE entry in System Settings connects it as a BLE HID device and it stops advertising, so the app's BLE scan finds nothing until that entry is disconnected/forgotten — use **Pair over Bluetooth** in the app for settings instead.
- **Super Nova (T4nPro) GCM details (from GameSir Android app + hardware log):**
  - Firmware version is decimal: bytes 11–12 of the basic-info reply (`0d 01`) display as `1.13` (`r[12].r[11:02d]`), hardware `1.0`, BT `5.0`, GCM `2.0`. The connect-time host-info reply may report battery `0x00` while the mode query `08 02 05 00 0F` and periodic host-info polls (`24 01 04`) settle; later host-info replies report the real percentage (e.g. `24 01 05 64` = 100%).
  - Lighting uses **LightingCfgV2 strip** (not the single Home-button V3 light): query `05 04 13 00…<sum>` (19 bytes); set `05 04 10 01 <left HSB 3> <center HSB 3> <right HSB 3> <effect> <speed> <sum>` (16 bytes). HSB bytes are hue 0–255, saturation/value 0–100; effects 1 solid, 2 breathe, 3 flow, 4 rainbow, 5 radar, 255 off. On this firmware only the centre colour is stored; left/right read back as `00 00 00`. Flow and Rainbow cycle colours themselves and ignore the custom colour. The older `05 08 …` button-light command was ignored by the Super Nova hardware.
  - Once Bluetooth GCM is connected, macOS exposes GameSir Android-mode HID gamepad collections (`3537:100F`, usage page 1, classic HID). The app reads them when possible and also falls back to the browser Gamepad API for the Test tab.
  - Profile-slot queries (`29`) are not answered over BLE on this firmware and are skipped for the Super Nova BLE session.

**Write safety**

GCM settings apply immediately (no separate save command) except profile switching. The app writes only changed values, validates each reply frame/checksum, reads the full state back after the transaction, and rolls back already-written values with reverse commands if any write fails. Backup/restore uses the same `apply()` path. Factory reset requires explicit `confirm: true` and a browser confirmation dialog.

---

## 4. Other GameSir families (experimental)

All other known GameSir models are marked **experimental** in the app. Models using the shared **0x0F register protocol** are opened read-only over the `0xFFF0` vendor HID collection: firmware version (`0F 09` → `10 0A` UTF-16LE text), heartbeat (`0F F2 00`), live `0x12` state reports (sticks, buttons, D-pad, triggers, battery), and vibration test (`0F 20 66 55 L R`). Settings profile editing is deliberately not enabled until each model's profile map is verified on hardware. Other models (vendor-DLL / GIP / unknown) are listed with Test + connection help and a GitHub issue banner; users are asked to file an issue with a `--debug` log. Implementation: `protocols/register.py`, `transports/register_hid.py`, `devices/experimental.py`.

Public interoperability research already documents the pieces needed to extend this app:

- **0x0F register protocol** on usage page `0xFFF0` for Cyclone 2, G7 Pro 8K, K2, Tarantula CE, Tegenaria Lite: 64-byte report `0x0F` with read/write register commands; Cyclone 2 input report `0x12`; heartbeat `0F F2`; see `gamesir-hid` / `gamesir-linux-tools` research.
- **G7 Pro XBox**: GameSir Nexus tunnels the G7 Pro command set through Xbox GIP (`0x0F`/`0x10` messages); on macOS the pad drops to plain HID without an Xbox driver; Bluetooth pairing has a hidden real-Xbox mode (hold B + Xbox for ~5 s).
- **Vendor DLL models** (Nova Vision N2S, Tarantula Pro T3Pro, T3XS): command builders live in `sapjoyuniapis_*.dll`, reachable with Ghidra; request/reply headers in `gs_pc3.h` enumerate the generic SAPJoyUni command IDs (device info, key mapping HSV, stick curves, trigger params, vibration, lighting, macros, config pages).
- **Firmware update**: JieLi UBOOT1.00 mass-storage/SCSI path is decoded by PadSquire; this app deliberately omits it.

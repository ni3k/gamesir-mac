"""GameSir Nova 2 Lite session (GCM protocol over USB HID or Bluetooth LE)."""

from __future__ import annotations

import time
from typing import Any

from .. import registry
from ..protocols import gcm
from .base import DeviceError, Session

BACKUP_FORMAT = "gamesir-mac/nova2lite-backup/1"

KEY_LABELS: list[tuple[str, gcm.Key]] = [
    ("A", gcm.Key.A),
    ("B", gcm.Key.B),
    ("X", gcm.Key.X),
    ("Y", gcm.Key.Y),
    ("LB", gcm.Key.LB),
    ("RB", gcm.Key.RB),
    ("LT", gcm.Key.LT),
    ("RT", gcm.Key.RT),
    ("Dpad Up", gcm.Key.UP),
    ("Dpad Down", gcm.Key.DOWN),
    ("Dpad Left", gcm.Key.LEFT),
    ("Dpad Right", gcm.Key.RIGHT),
    ("L4", gcm.Key.L4),
    ("R4", gcm.Key.R4),
    ("L3", gcm.Key.L3),
    ("R3", gcm.Key.R3),
    ("View", gcm.Key.SELECT),
    ("Menu", gcm.Key.START),
    ("Capture", gcm.Key.CAPTURE),
]
KEY_BY_NAME = dict(KEY_LABELS)
NAME_BY_KEY = {int(k): n for n, k in KEY_LABELS}
USB_SOURCES = [gcm.Key.A, gcm.Key.B, gcm.Key.X, gcm.Key.Y, gcm.Key.LB, gcm.Key.RB,
               gcm.Key.LT, gcm.Key.RT, gcm.Key.UP, gcm.Key.DOWN, gcm.Key.LEFT,
               gcm.Key.RIGHT, gcm.Key.L4, gcm.Key.R4, gcm.Key.L3, gcm.Key.R3,
               gcm.Key.SELECT, gcm.Key.START, gcm.Key.CAPTURE]
USB_TARGETS = [gcm.Key.A, gcm.Key.B, gcm.Key.X, gcm.Key.Y, gcm.Key.UP, gcm.Key.DOWN,
               gcm.Key.LEFT, gcm.Key.RIGHT, gcm.Key.LB, gcm.Key.RB, gcm.Key.LT,
               gcm.Key.RT, gcm.Key.L3, gcm.Key.R3, gcm.Key.SELECT, gcm.Key.START,
               gcm.Key.CAPTURE]
BLE_SOURCES = [gcm.Key.L4, gcm.Key.R4]
BLE_TARGETS = [gcm.Key.A, gcm.Key.B, gcm.Key.X, gcm.Key.Y, gcm.Key.UP, gcm.Key.DOWN,
               gcm.Key.LEFT, gcm.Key.RIGHT, gcm.Key.LB, gcm.Key.RB, gcm.Key.LT,
               gcm.Key.RT, gcm.Key.L3, gcm.Key.R3, gcm.Key.SELECT, gcm.Key.START]

# Display names returned by the USB remap parser include "Home"? Not exposed.
def _key_name(key: int) -> str | None:
    return NAME_BY_KEY.get(int(key))


DEADZONE_FIELDS: list[tuple[str, str, gcm.DeadZone, str]] = [
    ("deadzones.ls_inner", "Left stick · inner", gcm.DeadZone.LEFT_STICK_INNER, "%"),
    ("deadzones.rs_inner", "Right stick · inner", gcm.DeadZone.RIGHT_STICK_INNER, "%"),
    ("deadzones.ls_outer", "Left stick · outer", gcm.DeadZone.LEFT_STICK_OUTER, "%"),
    ("deadzones.rs_outer", "Right stick · outer", gcm.DeadZone.RIGHT_STICK_OUTER, "%"),
    ("deadzones.lt_front", "Left trigger · front", gcm.DeadZone.LEFT_TRIGGER_FRONT, "%"),
    ("deadzones.rt_front", "Right trigger · front", gcm.DeadZone.RIGHT_TRIGGER_FRONT, "%"),
    ("deadzones.lt_back", "Left trigger · full press", gcm.DeadZone.LEFT_TRIGGER_BACK, "%"),
    ("deadzones.rt_back", "Right trigger · full press", gcm.DeadZone.RIGHT_TRIGGER_BACK, "%"),
    ("deadzones.ls_anti", "Left stick · anti-dead zone", gcm.DeadZone.LEFT_STICK_ANTI, "%"),
    ("deadzones.rs_anti", "Right stick · anti-dead zone", gcm.DeadZone.RIGHT_STICK_ANTI, "%"),
]

FEATURE_LABELS: list[tuple[str, str, gcm.Feature]] = [
    ("DPAD_DIAGONAL_LOCK", "Lock D-pad diagonals", gcm.Feature.DPAD_DIAGONAL_LOCK),
    ("LOW_BATTERY_WARNING", "Low battery warning", gcm.Feature.LOW_BATTERY_WARNING),
    ("SWAP_STICKS", "Swap left and right sticks", gcm.Feature.SWAP_STICKS),
    ("SWAP_LEFT_STICK_DPAD", "Swap left stick and D-pad", gcm.Feature.SWAP_LEFT_STICK_DPAD),
    ("INVERT_STICKS_XY", "Swap stick axes", gcm.Feature.INVERT_STICKS_XY),
    ("INVERT_LEFT_X", "Invert left stick horizontal", gcm.Feature.INVERT_LEFT_X),
    ("INVERT_LEFT_Y", "Invert left stick vertical", gcm.Feature.INVERT_LEFT_Y),
    ("INVERT_RIGHT_X", "Invert right stick horizontal", gcm.Feature.INVERT_RIGHT_X),
    ("INVERT_RIGHT_Y", "Invert right stick vertical", gcm.Feature.INVERT_RIGHT_Y),
    ("LEFT_STICK_RAW", "Left stick raw output", gcm.Feature.LEFT_STICK_RAW),
    ("RIGHT_STICK_RAW", "Right stick raw output", gcm.Feature.RIGHT_STICK_RAW),
    ("PLAY_WHILE_CHARGING", "Play while charging", gcm.Feature.PLAY_WHILE_CHARGING),
    ("AUTO_POWER_ON_DOCK", "Turn on when lifted from the dock", gcm.Feature.AUTO_POWER_ON_DOCK),
    ("SWAP_LT_LB", "Swap LB and LT", gcm.Feature.SWAP_LT_LB),
    ("SWAP_RT_RB", "Swap RB and RT", gcm.Feature.SWAP_RT_RB),
]
FEATURE_BY_ID = {k: f for k, _label, f in FEATURE_LABELS}

USB_READONLY_FEATURES = {
    gcm.Feature.LOW_BATTERY_WARNING,
    gcm.Feature.SWAP_STICKS,
    gcm.Feature.INVERT_STICKS_XY,
    gcm.Feature.PLAY_WHILE_CHARGING,
    gcm.Feature.SWAP_LT_LB,
    gcm.Feature.SWAP_RT_RB,
}


def _get_path(d: dict[str, Any], path: str) -> Any:
    cur: Any = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_path(d: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cur = d
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


class Nova2LiteSession(Session):
    model_id = "nova2lite"

    def __init__(self, transport: Any, *, kind: str = "usb", connection: str = "wired", identity: str = "3537:100F"):
        self.transport = transport
        self.kind = kind  # "usb" | "ble"
        self.ble = kind == "ble"
        self.connection = connection
        self.transport_name = "Bluetooth LE (GCM 0x8650)" if self.ble else "USB HID (0xFF7A)"
        self.identity = identity
        self._basic: gcm.BasicInfo | None = None
        self._battery: gcm.Battery | None = None
        self._slave_battery: int | None = None
        self._profiles: dict[str, int] | None = None
        self._stream_enabled = False
        self._stream_attempted = False
        self._battery_at = 0.0
        self._last_live: dict[str, Any] | None = None
        self.display_name: str | None = None

    @property
    def supernova_ble(self) -> bool:
        return bool(self.ble and self.display_name and "Nova Pro" in self.display_name)

    # -- low level ---------------------------------------------------------

    def _request(self, frame: bytes) -> bytes:
        try:
            reply = bytes(self.transport.exchange(frame))
        except Exception as exc:
            raise DeviceError(str(exc) or type(exc).__name__) from exc
        return reply

    def _open_info(self) -> None:
        if self._basic is not None:
            return
        try:
            raw = bytes(self.transport.basic_info())
            self._basic = gcm.basic_info_parse(raw)
        except Exception as exc:
            raise DeviceError(f"Could not read basic info: {exc}") from exc
        try:
            req = gcm.host_info_query()
            reply = self._request(req)
            self._battery = gcm.host_info_parse(req, reply)
            self._battery_at = time.monotonic()
        except Exception:
            self._battery = None
        if self.ble:
            # Same connect-time mode query the Android app sends.  Harmless if
            # unsupported; some firmware updates battery state after it.
            import logging

            log = logging.getLogger("gamesir_mac.gcm")
            try:
                frame = gcm.seal(bytes([0x08, 0x02, 0x05, 0x00, 0x00]))
                reply = self._request(frame)
                log.debug("mode query reply: %s", bytes(reply).hex(" "))
            except Exception:
                pass
            for sub in (2,):
                try:
                    frame = gcm.seal(bytes([0x24, sub, 4, 0]))
                    reply = self._request(frame)
                    log.debug("host info subtype %d reply: %s", sub, bytes(reply).hex(" "))
                    if len(reply) >= 7 and reply[3] == 1 and 0 < reply[6] <= 100:
                        self._slave_battery = int(reply[6])
                except Exception:
                    pass
            try:
                req = gcm.host_info_query()
                reply = self._request(req)
                self._battery = gcm.host_info_parse(req, reply)
                log.debug("host info refresh reply: %s", bytes(reply).hex(" "))
            except Exception:
                pass

    def close(self) -> None:
        if not self.ble:
            try:
                if self._stream_enabled:
                    self.transport.write_raw(gcm.state_report_set(gcm.StateReportMode.OFF))
            except Exception:
                pass
        try:
            self.transport.close()
        except Exception:
            pass

    def _refresh_battery(self) -> None:
        now = time.monotonic()
        if now - self._battery_at < 5.0:
            return
        self._battery_at = now
        try:
            import logging

            req = gcm.host_info_query()
            reply = self._request(req)
            self._battery = gcm.host_info_parse(req, reply)
            logging.getLogger("gamesir_mac.gcm").debug("host info poll reply: %s -> %s", bytes(reply).hex(" "), self._battery.raw)
        except Exception:
            pass

    def info(self) -> dict[str, Any]:
        self._open_info()
        if self.ble:
            self._refresh_battery()
        b = self._basic
        model = registry.MODEL_BY_ID["nova2lite"]
        battery = None
        charging = False
        if self._battery is not None:
            battery = self._battery.level
            charging = self._battery.charging
        if battery is None and b is not None:
            battery = b.battery
            if b.charging:
                charging = True
        caps = ["deadzones", "features", "remap", "vibration", "lighting", "quick_trigger",
                "battery", "backup", "factory_reset", "live_input"]
        if self.ble:
            caps += ["auto_sleep", "bluetooth_config"]
            if not self.supernova_ble:
                caps += ["profiles"]
        if self.ble and battery == 0:
            battery = self._slave_battery
            if battery is None:
                battery = None
        fw = b.firmware_version if b else None
        hw = b.hardware_version if b else None
        radio = b.radio_version if b else None
        gcmv = b.gcm_version if b else None
        if self.supernova_ble and b is not None and len(b.raw) >= 20:
            r = b.raw
            hw = f"{r[8]}.{r[7]}"
            radio = f"{r[10]}.{r[9]}"
            fw = f"{r[12]}.{r[11]:02d}"
            gcmv = f"{r[18]}.{r[17]}"
        devinfo = getattr(self.transport, "device_info", None) or {}
        if devinfo.get("firmware"):
            fw = devinfo["firmware"]
        model_label = model.name
        if self.supernova_ble:
            model_label = "Super Nova"
        elif self.display_name and self.display_name != model.name:
            model_label = f"{self.display_name} (GCM)"
        return {
            "id": f"nova2lite:{self.kind}:{self.identity}",
            "model_id": "nova2lite",
            "model": model_label,
            "family": model.family,
            "connection": self.connection,
            "transport": self.transport_name,
            "identity": self.identity,
            "mac": b.mac if b else None,
            "hardware_version": hw,
            "radio_version": radio,
            "firmware": fw,
            "firmware_raw": b.firmware_version if b else None,
            "production_date": b.production_date if b else None,
            "gcm_version": gcmv,
            "battery": battery,
            "charging": charging,
            "config": model.config,
            "protocol": model.protocol,
            "capabilities": caps,
            "notes": list(model.notes),
            "guide": model.guide,
        }

    # -- reading settings --------------------------------------------------

    def _read_deadzones(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for path, _label, zone, _suffix in DEADZONE_FIELDS:
            req = gcm.dead_zone_query(zone)
            val = gcm.dead_zone_parse(req, self._request(req))
            _set_path(out, path, val)
        return out["deadzones"]

    def _read_features(self) -> dict[str, bool]:
        out: dict[str, bool] = {}
        for fid, _label, feature in FEATURE_LABELS:
            try:
                req = gcm.feature_query(feature)
                out[fid] = gcm.feature_parse(req, self._request(req))
            except DeviceError:
                out[fid] = False
        return out

    def _read_vibration(self) -> tuple[dict[str, Any], gcm.Vibration]:
        req = gcm.vibration_query()
        vib = gcm.vibration_parse(req, self._request(req))
        data = {
            "left_grip": vib.left_grip,
            "left_trigger": vib.left_trigger,
            "right_grip": vib.right_grip,
            "right_trigger": vib.right_trigger,
        }
        return data, vib

    def _read_light(self) -> dict[str, Any]:
        if self.supernova_ble:
            req = gcm.light_v2_strip_query()
            reply = self._request(req)
            parsed = gcm.light_v2_strip_parse(reply)
            t = parsed["center"]
            return {
                "color": {"h": t[0], "s": t[1], "v": t[2]},
                "effect": parsed["effect"],
                "speed": parsed["speed"],
            }
        req = gcm.light_query(gcm.Key.HOME)
        light = gcm.light_parse(req, self._request(req))
        return {
            "home_rgb": list(light.rgb),
            "effect": light.effect,
        }

    def _read_remap(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.ble:
            for source in BLE_SOURCES:
                name = _key_name(source)
                req = gcm.mapping_query(source)
                m = gcm.mapping_parse(req, self._request(req))
                if m.kind == "disabled":
                    out[name] = ["Disabled"]
                elif m.kind == "key":
                    names = [_key_name(t) for t in m.targets]
                    valid = {_key_name(k) for k in BLE_TARGETS}
                    names = [n for n in names if n]
                    # A back button mapped to its own function reads back as
                    # itself (or as empty); present both as "Default".
                    out[name] = names if names and all(n in valid for n in names) else []
                else:
                    out[name] = ["Custom"]
        else:
            for source in USB_SOURCES:
                name = _key_name(source)
                req = gcm.remap_query(source)
                targets = gcm.remap_parse(req, self._request(req))
                names = [_key_name(t) for t in targets]
                out[name] = [n for n in names if n]
        return out

    def _read_quick(self) -> dict[str, bool]:
        req = gcm.trigger_quick_query()
        left, right = gcm.trigger_quick_parse(req, self._request(req))
        return {"left": left, "right": right}

    def _read_profiles(self) -> dict[str, int] | None:
        if not self.ble or self.supernova_ble:
            return None
        try:
            req = gcm.slot_query()
            total, current = gcm.slot_query_parse(req, self._request(req))
            if 0 < total <= 16:
                return {"total": total, "current": current}
        except Exception:
            pass
        return None

    def _read_auto_sleep(self) -> int | None:
        if not self.ble:
            return None
        try:
            req = gcm.auto_sleep_query()
            return gcm.auto_sleep_parse(req, self._request(req))
        except Exception:
            return None

    def _read_settings(self) -> dict[str, Any]:
        self._open_info()
        settings: dict[str, Any] = {
            "deadzones": self._read_deadzones(),
            "features": self._read_features(),
            "vibration": self._read_vibration()[0],
            "light": self._read_light(),
            "remap": self._read_remap(),
            "quick_trigger": self._read_quick(),
        }
        self._profiles = self._read_profiles()
        if self._profiles:
            settings["profiles"] = dict(self._profiles)
        if self.ble:
            sleep = self._read_auto_sleep()
            if sleep is not None:
                settings["general"] = {"auto_sleep": sleep}
        return settings

    def _supernova_supports_radar(self) -> bool:
        """T4nPro firmware < 1.15 only lists effects 1, 2, 3, 4, 255."""
        fw = None
        devinfo = getattr(self.transport, "device_info", None) or {}
        fw = devinfo.get("firmware")
        if not fw and self._basic is not None and len(self._basic.raw) >= 13:
            r = self._basic.raw
            fw = f"{r[12]}.{r[11]}"
        parts = str(fw or "").split(".")
        if len(parts) >= 2:
            try:
                return (int(parts[0]), int(parts[1])) >= (1, 15)
            except ValueError:
                pass
        return True

    def schema(self) -> dict[str, Any]:
        groups: list[dict[str, Any]] = []
        groups.append({
            "id": "deadzones",
            "title": "Dead zones",
            "type": "fields",
            "note": "Outer max 25% on firmware 8201.",
            "fields": [
                {
                    "path": path,
                    "label": label,
                    "type": "range",
                    "min": 0,
                    "max": 25 if zone in (gcm.DeadZone.LEFT_STICK_OUTER, gcm.DeadZone.RIGHT_STICK_OUTER) else 100,
                    "suffix": suffix,
                }
                for path, label, zone, suffix in DEADZONE_FIELDS
            ],
        })
        feature_fields = []
        for fid, label, feature in FEATURE_LABELS:
            field: dict[str, Any] = {
                "path": f"features.{fid}",
                "label": label,
                "type": "toggle",
            }
            if not self.ble and feature in USB_READONLY_FEATURES:
                field["disabled"] = True
                field["hint"] = "USB: read-only — change over Bluetooth"
            feature_fields.append(field)
        groups.append({
            "id": "features",
            "title": "Stick & D-pad behaviour",
            "type": "fields",
            "fields": feature_fields,
        })
        groups.append({
            "id": "vibration",
            "title": "Vibration",
            "type": "vibration",
            "note": "Percent strength.",
            "fields": [
                {"path": "vibration.left_grip", "label": "Left grip", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                {"path": "vibration.right_grip", "label": "Right grip", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                {"path": "vibration.left_trigger", "label": "Left trigger", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                {"path": "vibration.right_trigger", "label": "Right trigger", "type": "range", "min": 0, "max": 100, "suffix": "%"},
            ],
        })
        if self.supernova_ble:
            radar_ok = self._supernova_supports_radar()
            effect_choices = [
                {"id": 1, "label": "Solid"},
                {"id": 2, "label": "Breathe"},
                {"id": 3, "label": "Flow"},
                {"id": 4, "label": "Rainbow"},
            ]
            if radar_ok:
                effect_choices.append({"id": 5, "label": "Radar"})
            else:
                effect_choices.append({
                    "id": 5, "label": "Radar", "disabled": True,
                    "note": "Radar requires firmware 1.15 or newer",
                })
            effect_choices.append({"id": 255, "label": "Off"})
            groups.append({
                "id": "light",
                "title": "Lighting",
                "type": "lighting",
                "fields": [
                    {"path": "light.color", "label": "Colour", "type": "hsv"},
                    {"path": "light.effect", "label": "Effect", "type": "select", "choices": effect_choices},
                    {"path": "light.speed", "label": "Speed", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                ],
            })
        else:
            groups.append({
                "id": "light",
                "title": "Home button light",
                "type": "fields",
                "fields": [
                    {"path": "light.home_rgb", "label": "Colour", "type": "color"},
                    {"path": "light.effect", "label": "Effect", "type": "select", "choices": [
                        {"id": 0, "label": "Off"},
                        {"id": 1, "label": "Solid"},
                        {"id": 2, "label": "Breathing"},
                    ]},
                ],
            })
        if self.ble:
            remap_sources = [{"id": _key_name(k), "label": _key_name(k)} for k in BLE_SOURCES]
            remap_targets = [{"id": _key_name(k), "label": _key_name(k)} for k in BLE_TARGETS]
            remap_targets += [{"id": "Disabled", "label": "Disabled"}, {"id": "Custom", "label": "Custom (made in another app)"}]
            note = "Bluetooth: L4/R4 only, one target."
        else:
            remap_sources = [{"id": _key_name(k), "label": _key_name(k)} for k in USB_SOURCES]
            remap_targets = [{"id": _key_name(k), "label": _key_name(k)} for k in USB_TARGETS]
            note = "Up to 3 targets per button."
        groups.append({
            "id": "remap",
            "title": "Button remapping",
            "type": "remap",
            "multi": not self.ble,
            "max_targets": 1 if self.ble else 3,
            "note": note,
            "sources": remap_sources,
            "targets": remap_targets,
        })
        groups.append({
            "id": "quick_trigger",
            "title": "Quick triggers",
            "type": "fields",
            "note": "Trigger reads full-press early.",
            "fields": [
                {"path": "quick_trigger.left", "label": "Left trigger quick mode", "type": "toggle"},
                {"path": "quick_trigger.right", "label": "Right trigger quick mode", "type": "toggle"},
            ],
        })
        if self._profiles:
            groups.append({
                "id": "profiles",
                "title": "On-board profile slot",
                "type": "profile",
                "note": "Bluetooth only.",
                "total": self._profiles.get("total", 1),
                "current": self._profiles.get("current", 0),
            })
        if self.ble:
            groups.append({
                "id": "general",
                "title": "Power saving",
                "type": "fields",
                "fields": [
                    {"path": "general.auto_sleep", "label": "Auto-sleep (minutes)", "type": "range", "min": 0, "max": 60, "suffix": " min"},
                ],
            })
        return {"groups": groups}

    def state(self) -> dict[str, Any]:
        settings = self._read_settings()
        return {
            "info": self.info(),
            "settings": settings,
            "schema": self.schema(),
            "capabilities": self.info()["capabilities"],
        }

    # -- apply -------------------------------------------------------------

    def apply(self, patch: dict[str, Any]) -> dict[str, Any]:
        self._open_info()
        current = self._read_settings()
        writes: list[tuple[str, bytes]] = []  # (label, frame)
        rollback: list[tuple[str, bytes]] = []

        # dead zones
        if isinstance(patch.get("deadzones"), dict):
            for path, _label, zone, _suffix in DEADZONE_FIELDS:
                key = path.split(".")[1]
                if key not in patch["deadzones"]:
                    continue
                val = int(patch["deadzones"][key])
                old = current["deadzones"][key]
                if val == old:
                    continue
                if not 0 <= val <= 100:
                    raise DeviceError(f"{path}: dead zone must be 0-100")
                if zone in (gcm.DeadZone.LEFT_STICK_OUTER, gcm.DeadZone.RIGHT_STICK_OUTER) and val > gcm.OUTER_DEAD_ZONE_MAX:
                    raise DeviceError(f"{path}: outer dead zone above {gcm.OUTER_DEAD_ZONE_MAX}% overflows firmware 8201")
                writes.append((path, gcm.dead_zone_set(zone, val)))
                rollback.append((path, gcm.dead_zone_set(zone, old)))

        # features
        if isinstance(patch.get("features"), dict):
            for fid, label, feature in FEATURE_LABELS:
                if fid not in patch["features"]:
                    continue
                val = bool(patch["features"][fid])
                old = bool(current["features"].get(fid, False))
                if val == old:
                    continue
                if not self.ble and feature in USB_READONLY_FEATURES:
                    raise DeviceError(
                        f"“{label}” is ignored over USB/dongle on firmware 8201; change it over Bluetooth."
                    )
                writes.append((f"features.{fid}", gcm.feature_set(feature, val)))
                rollback.append((f"features.{fid}", gcm.feature_set(feature, old)))

        # vibration
        if isinstance(patch.get("vibration"), dict):
            old_vib: gcm.Vibration = self._read_vibration()[1]
            pv = patch["vibration"]
            new_vals = {
                "left_grip": int(pv.get("left_grip", old_vib.left_grip)),
                "left_trigger": int(pv.get("left_trigger", old_vib.left_trigger)),
                "right_grip": int(pv.get("right_grip", old_vib.right_grip)),
                "right_trigger": int(pv.get("right_trigger", old_vib.right_trigger)),
            }
            cur_vals = {
                "left_grip": old_vib.left_grip,
                "left_trigger": old_vib.left_trigger,
                "right_grip": old_vib.right_grip,
                "right_trigger": old_vib.right_trigger,
            }
            if new_vals != cur_vals:
                for k, v in new_vals.items():
                    if not 0 <= v <= 100:
                        raise DeviceError(f"vibration.{k}: must be 0-100")
                new_vib = gcm.Vibration(
                    new_vals["left_grip"], new_vals["left_trigger"],
                    old_vib.left_trigger_pressed, old_vib.left_trigger_sync,
                    new_vals["right_grip"], new_vals["right_trigger"],
                    old_vib.right_trigger_pressed, old_vib.right_trigger_sync,
                )
                writes.append(("vibration", gcm.vibration_set(new_vib)))
                rollback.append(("vibration", gcm.vibration_set(old_vib)))

        # lighting
        if isinstance(patch.get("light"), dict):
            pl = patch["light"]
            cur_light = current["light"]
            if self.supernova_ble:
                def hsv_tuple(val, fallback):
                    if not isinstance(val, dict):
                        return (int(fallback["h"]), int(fallback["s"]), int(fallback["v"]))
                    try:
                        h, s, v = int(val["h"]), int(val["s"]), int(val["v"])
                    except Exception as exc:
                        raise DeviceError("light colour must have h, s, v") from exc
                    if not (0 <= h <= 255 and 0 <= s <= 100 and 0 <= v <= 100):
                        raise DeviceError("light colour out of range")
                    return (h, s, v)
                color = hsv_tuple(pl.get("color"), cur_light["color"])
                effect = int(pl.get("effect", cur_light["effect"]))
                speed = int(pl.get("speed", cur_light["speed"]))
                old_color = (cur_light["color"]["h"], cur_light["color"]["s"], cur_light["color"]["v"])
                cur_t = (old_color, int(cur_light["effect"]), int(cur_light["speed"]))
                new_t = (color, effect, speed)
                if new_t != cur_t:
                    zero = (0, 0, 0)
                    try:
                        writes.append(("light", gcm.light_v2_strip_set(zero, color, zero, effect, speed)))
                        rollback.append(("light", gcm.light_v2_strip_set(zero, old_color, zero, int(cur_light["effect"]), int(cur_light["speed"]))))
                    except ValueError as exc:
                        raise DeviceError(str(exc)) from exc
            else:
                rgb = pl.get("home_rgb")
                effect = int(pl.get("effect", cur_light["effect"]))
                if rgb is not None:
                    try:
                        rgb_t = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
                    except Exception as exc:
                        raise DeviceError("light.home_rgb must be three numbers 0-255") from exc
                    if any(not 0 <= c <= 255 for c in rgb_t):
                        raise DeviceError("light.home_rgb components must be 0-255")
                else:
                    rgb_t = tuple(cur_light["home_rgb"])
                if list(rgb_t) != cur_light["home_rgb"] or effect != cur_light["effect"]:
                    writes.append(("light", gcm.light_set(rgb_t, gcm.Key.HOME, effect)))
                    rollback.append((
                        "light",
                        gcm.light_set(tuple(cur_light["home_rgb"]), gcm.Key.HOME, int(cur_light["effect"])),
                    ))

        # remapping
        if isinstance(patch.get("remap"), dict):
            for source, targets in patch["remap"].items():
                if source not in KEY_BY_NAME:
                    raise DeviceError(f"Unknown remap source {source!r}")
                if targets is None:
                    targets = []
                if isinstance(targets, str):
                    targets = [targets]
                targets = list(targets)
                cur = current["remap"].get(source, [])
                if targets == cur:
                    continue
                if self.ble:
                    if source not in ("L4", "R4"):
                        if targets == cur:
                            continue
                        raise DeviceError("Over Bluetooth only L4 and R4 can be remapped")
                    src_key = KEY_BY_NAME[source]
                    if targets in ([], ["Default"]):
                        writes.append((f"remap.{source}", gcm.mapping_reset(src_key)))
                        if cur and cur[0] in KEY_BY_NAME:
                            rollback.append((f"remap.{source}", gcm.mapping_set(src_key, KEY_BY_NAME[cur[0]])))
                        else:
                            rollback.append((f"remap.{source}", gcm.mapping_reset(src_key)))
                    elif targets == ["Disabled"]:
                        writes.append((f"remap.{source}", gcm.mapping_set(src_key, None)))
                        rollback.append((f"remap.{source}", gcm.mapping_reset(src_key)))
                    elif targets == ["Custom"]:
                        continue
                    else:
                        if len(targets) != 1 or targets[0] not in KEY_BY_NAME:
                            raise DeviceError(f"Invalid Bluetooth target for {source}: {targets!r}")
                        tgt_name = targets[0]
                        if tgt_name not in {_key_name(k) for k in BLE_TARGETS}:
                            raise DeviceError(f"{tgt_name!r} is not a valid Bluetooth remap target")
                        tgt_key = KEY_BY_NAME[tgt_name]
                        writes.append((f"remap.{source}", gcm.mapping_set(src_key, tgt_key)))
                        if cur and cur[0] in KEY_BY_NAME:
                            rollback.append((f"remap.{source}", gcm.mapping_set(src_key, KEY_BY_NAME[cur[0]])))
                        else:
                            rollback.append((f"remap.{source}", gcm.mapping_reset(src_key)))
                else:
                    src_key = KEY_BY_NAME[source]
                    if source not in {_key_name(k) for k in USB_SOURCES}:
                        raise DeviceError(f"{source} is not remappable over USB")
                    if targets in ([], ["Default"]):
                        writes.append((f"remap.{source}", gcm.remap_reset(src_key)))
                        old_targets = [KEY_BY_NAME[n] for n in cur if n in KEY_BY_NAME]
                        if old_targets:
                            rollback.append((f"remap.{source}", gcm.remap_set(src_key, old_targets)))
                        else:
                            rollback.append((f"remap.{source}", gcm.remap_reset(src_key)))
                    else:
                        if len(targets) > gcm.REMAP_MAX_TARGETS:
                            raise DeviceError(f"{source}: at most {gcm.REMAP_MAX_TARGETS} targets")
                        valid_targets = {_key_name(k) for k in USB_TARGETS}
                        bad = [t for t in targets if t not in valid_targets]
                        if bad:
                            raise DeviceError(f"{source}: invalid target(s) {bad}")
                        codes = [KEY_BY_NAME[t] for t in targets]
                        writes.append((f"remap.{source}", gcm.remap_set(src_key, codes)))
                        old_targets = [KEY_BY_NAME[n] for n in cur if n in KEY_BY_NAME]
                        if old_targets:
                            rollback.append((f"remap.{source}", gcm.remap_set(src_key, old_targets)))
                        else:
                            rollback.append((f"remap.{source}", gcm.remap_reset(src_key)))

        # quick trigger
        if isinstance(patch.get("quick_trigger"), dict):
            pq = patch["quick_trigger"]
            cur_q = current["quick_trigger"]
            left = bool(pq.get("left", cur_q["left"]))
            right = bool(pq.get("right", cur_q["right"]))
            if left != cur_q["left"] or right != cur_q["right"]:
                writes.append(("quick_trigger", gcm.trigger_quick_set(left, right)))
                rollback.append(("quick_trigger", gcm.trigger_quick_set(cur_q["left"], cur_q["right"])))

        # auto sleep (BLE)
        if self.ble and isinstance(patch.get("general"), dict) and "auto_sleep" in patch["general"]:
            new_sleep = int(patch["general"]["auto_sleep"])
            cur_sleep = current.get("general", {}).get("auto_sleep")
            if not 0 <= new_sleep <= 255:
                raise DeviceError("auto-sleep must be 0-255 minutes")
            if cur_sleep is None or new_sleep != cur_sleep:
                writes.append(("general.auto_sleep", gcm.auto_sleep_set(new_sleep)))
                if cur_sleep is not None:
                    rollback.append(("general.auto_sleep", gcm.auto_sleep_set(cur_sleep)))

        if not writes:
            return self.state()

        applied: list[tuple[str, bytes]] = []
        try:
            for label, frame in writes:
                reply = self._request(frame)
                # Validate the reply's checksum/first byte when a frame came back.
                if reply:
                    gcm.verify(frame, reply, min_len=2)
                applied.append((label, frame))
        except Exception as exc:
            # Best-effort rollback of everything we touched.
            rb = {label: frame for label, frame in rollback}
            for label, _frame in reversed(applied):
                rframe = rb.get(label)
                if rframe is None:
                    continue
                try:
                    self._request(rframe)
                except Exception:
                    pass
            if isinstance(exc, DeviceError):
                raise
            raise DeviceError(f"Write failed: {exc}") from exc
        return self.state()

    def test_vibration(self, left: int, right: int) -> dict[str, Any]:
        for name, val in (("left", left), ("right", right)):
            if not 0 <= int(val) <= 100:
                raise DeviceError(f"vibration {name} must be 0-100")
        try:
            self.transport.write_raw(gcm.rumble(int(left), int(right)))
        except Exception as exc:
            raise DeviceError(f"Vibration test failed: {exc}") from exc
        return {"ok": True, "left": int(left), "right": int(right)}

    # -- live input --------------------------------------------------------

    def live(self) -> dict[str, Any] | None:
        try:
            now = time.monotonic()
            if not self._stream_attempted:
                self._stream_attempted = True
                self._stream_started = now
                try:
                    self.transport.write_raw(gcm.state_report_set(gcm.StateReportMode.MAPPED))
                    self._stream_enabled = True
                except Exception:
                    self._stream_enabled = False
            elif (
                self.ble
                and self._last_live is None
                and getattr(self, "_stream_started", now) + 1.5 < now
                and getattr(self, "_stream_mode_retry", 0) < 2
            ):
                self._stream_mode_retry = getattr(self, "_stream_mode_retry", 0) + 1
                try:
                    mode = (
                        gcm.StateReportMode.ORIGINAL
                        if self._stream_mode_retry == 1
                        else gcm.StateReportMode.MAPPED
                    )
                    self.transport.write_raw(gcm.state_report_set(mode))
                except Exception:
                    pass
            raw = self.transport.poll_state()
            if raw:
                self._last_live = gcm.state_report_parse(raw)
        except Exception:
            pass
        return self._last_live

    # -- backup / restore --------------------------------------------------

    def backup(self) -> dict[str, Any]:
        settings = self._read_settings()
        return {
            "format": BACKUP_FORMAT,
            "model": "nova2lite",
            "transport": self.kind,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "settings": settings,
        }

    def restore(self, backup: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(backup, dict) or backup.get("format") != BACKUP_FORMAT:
            raise DeviceError("Not a Nova 2 Lite backup created by GameSir Mac")
        wanted = backup.get("settings") or {}
        patch: dict[str, Any] = {}
        for key in ("deadzones", "features", "vibration", "light", "remap", "quick_trigger", "general"):
            if key in wanted:
                patch[key] = wanted[key]
        state = self.apply(patch)
        return {
            "ok": True,
            "written": sorted(k for k in patch if k != "profiles"),
            "skipped": [],
            "remaining_diff": {},
            "state": state,
        }

    def reset_defaults(self) -> dict[str, Any]:
        req = gcm.restore_all()
        reply = self._request(req)
        gcm.verify(req, reply, min_len=2)
        return self.state()

    def switch_profile(self, slot: int) -> dict[str, Any]:
        if not self.ble:
            raise DeviceError("Profile slots are only available over Bluetooth on this firmware")
        req = gcm.slot_switch(int(slot))
        reply = self._request(req)
        gcm.slot_switch_parse(req, reply)
        return self.state()

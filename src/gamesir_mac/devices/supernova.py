"""Super Nova session: verified read-modify-write settings over the dongle."""

from __future__ import annotations

import time
from typing import Any

from .. import registry
from ..protocols import supernova as sn
from .base import DeviceError, Session

BACKUP_FORMAT = "gamesir-mac/supernova-backup/1"

LIGHT_ZONE_META = {
    0x00: ("Home light", ["Home"]),
    0x04: ("Panel light", ["Panel"]),
    0x05: ("ABXY lights", ["A", "B", "X", "Y"]),
    0x06: ("BAYX lights", ["B", "A", "Y", "X"]),
}

LIGHT_MODES = [
    {"id": 0, "label": "Off"},
    {"id": 1, "label": "Always on"},
    {"id": 2, "label": "Breathing"},
    {"id": 3, "label": "Phantom colour"},
    {"id": 4, "label": "Streamer"},
    {"id": 5, "label": "Radar"},
]


class SuperNovaSession(Session):
    model_id = "supernova"

    def __init__(self, link: Any, *, connection: str = "dongle", identity: str = "3537:103E", transport_name: str = "USB HID (0xFFA0)"):
        self.link = link
        self.connection = connection
        self.identity = identity
        self.transport_name = transport_name
        self._info_raw: bytes | None = None
        self._version: bytes | None = None
        self._verified = False

    # -- low level ---------------------------------------------------------

    def _request(self, name: str, payload: bytes = b"") -> bytes:
        try:
            return bytes(self.link.request(name, payload))
        except TimeoutError as exc:
            raise DeviceError(f"Controller did not answer {name}: {exc}") from exc
        except Exception as exc:  # transport-specific errors
            raise DeviceError(str(exc)) from exc

    def _ensure_verified(self) -> bytes:
        body = self._request("get_device_info")
        kind = sn.device_type_from_info(body)
        if kind != sn.DEVICE_TYPE_ID:
            raise DeviceError(
                f"Device behind the shared dongle reports type {kind!r}, not a Super Nova "
                f"({sn.DEVICE_TYPE_ID}); refusing to configure it."
            )
        self._verified = True
        self._info_raw = body
        return body

    def _read_block(self, block: sn.Block) -> bytes:
        data = self._request(block.get_name, bytes(block.args))
        for off, val in block.id_at:
            if off >= len(data) or data[off] != val:
                raise DeviceError(
                    f"{block.key}: reply does not describe this block "
                    f"(byte {off}={data[off] if off < len(data) else None}, expected {val})"
                )
        return data

    def _set_block(self, block: sn.Block, data: bytes) -> None:
        body = self._request(block.set_name, data)
        if not sn.set_succeeded(body):
            raise DeviceError(f"{block.key}: pad rejected write (status {body.hex()})")

    def _write_block(self, block: sn.Block, old: bytes, new: bytes) -> None:
        if not block.restorable:
            raise DeviceError(f"{block.key}: write layout unconfirmed; not writing")
        new = bytes(new)
        if len(new) != len(old):
            raise DeviceError(f"{block.key}: {len(new)} bytes for a {len(old)}-byte block")
        for off, val in block.id_at:
            if new[off] != val:
                raise DeviceError(f"{block.key}: edit would retarget byte {off}")
        if new == old:
            return
        try:
            self._set_block(block, new)
            back = self._read_block(block)
        except Exception:
            self._put_back(block, old)
            raise
        if back != new:
            try:
                self._set_block(block, old)
            except Exception:
                pass
            raise DeviceError(
                f"{block.key}: read back {back.hex()} after writing {new.hex()}; "
                "original restored, nothing saved"
            )

    def _put_back(self, block: sn.Block, old: bytes) -> None:
        try:
            if self._read_block(block) != old:
                self._set_block(block, old)
        except Exception:
            pass

    def _save(self) -> None:
        body = self._request("save_config_page")
        if not sn.set_succeeded(body):
            raise DeviceError(f"save rejected (status {body.hex()})")

    # -- info --------------------------------------------------------------

    def _read_identity(self) -> None:
        if self._info_raw is None:
            self._ensure_verified()
        if self._version is None:
            try:
                self._version = self._request("get_version", bytes((0x02,)))
            except DeviceError:
                self._version = None

    def info(self) -> dict[str, Any]:
        self._read_identity()
        body = self._info_raw or b""
        pct, charging = sn.battery_from_info(body)
        mac = ":".join(f"{b:02X}" for b in body[3:9]) if len(body) >= 9 else None
        model = registry.MODEL_BY_ID["supernova"]
        version = self._version.hex() if self._version else None
        return {
            "id": f"supernova:{self.connection}:{self.identity}",
            "model_id": "supernova",
            "model": model.name,
            "family": model.family,
            "connection": self.connection,
            "transport": self.transport_name,
            "identity": self.identity,
            "device_type": sn.device_type_from_info(body),
            "mac": mac,
            "battery": pct,
            "charging": charging,
            "firmware": None,
            "version_raw": version,
            "config": model.config,
            "protocol": model.protocol,
            "capabilities": list(model.capabilities),
            "notes": list(model.notes),
            "guide": model.guide,
        }

    # -- settings read -----------------------------------------------------

    def _read_settings(self) -> tuple[dict[str, Any], dict[str, bytes]]:
        self._ensure_verified()
        blocks: dict[str, bytes] = {}

        vib = self._read_block(sn.BLOCKS["vibrate_param"])
        blocks["vibrate_param"] = vib

        dz = {}
        dz_max = {}
        for side, stick in (("left_stick", 0), ("right_stick", 1)):
            block = sn.BLOCKS[f"stick_curve/{stick:02x}/00"]
            data = self._read_block(block)
            blocks[block.key] = data
            dz[side] = data[sn.STICK_POINTS + sn.P_DZ_BEGIN]
            dz_max[side] = data[sn.STICK_POINTS + sn.P_DZ_END]
        for side, trig in (("left_trigger", 0), ("right_trigger", 1)):
            block = sn.BLOCKS[f"trigger_param/{trig:02x}"]
            data = self._read_block(block)
            blocks[block.key] = data
            dz[side] = data[sn.TRIG_POINTS + sn.P_DZ_BEGIN]
            dz_max[side] = data[sn.TRIG_POINTS + sn.P_DZ_END]

        remap: dict[str, str] = {}
        target_by_code = {code: name for name, code in sn.REMAP_TARGETS}
        source_code = dict(sn.REMAP_SOURCES)
        for name, code in sn.REMAP_SOURCES:
            block = sn.BLOCKS[f"key_mapping/00/{code:02x}"]
            data = self._read_block(block)
            blocks[block.key] = data
            decoded = sn.decode_remap(data)
            if decoded == -1:
                remap[name] = "Default"
            elif decoded in target_by_code:
                remap[name] = target_by_code[decoded]
            elif decoded == sn.REMAP_FOREIGN:
                remap[name] = "Custom"
            else:
                remap[name] = "Default"

        light_param = self._read_block(sn.BLOCKS["light_param"])
        blocks["light_param"] = light_param
        colors: dict[str, list[dict[str, int]]] = {}
        for zone in sn.LIGHT_ZONES:
            block = sn.BLOCKS[f"light_color/{zone:02x}"]
            data = self._read_block(block)
            blocks[block.key] = data
            colors[str(zone)] = [
                {"h": c.h, "s": c.s, "v": c.v} for c in sn.parse_light_color(data)
            ]

        settings = {
            "vibration": {"left": vib[sn.VIB_LEFT], "right": vib[sn.VIB_RIGHT]},
            "deadzones": dz,
            "deadzones_max": dz_max,
            "remap": remap,
            "light": {
                "brightness": light_param[sn.LIGHT_BRIGHTNESS],
                "speed": light_param[sn.LIGHT_SPEED],
                "mode": light_param[sn.LIGHT_MODE],
                "colors": colors,
            },
        }
        # Keep only the listed source codes in metadata for readers.
        _ = source_code
        return settings, blocks

    def schema(self) -> dict[str, Any]:
        targets = [{"id": "Default", "label": "Default (itself)"}] + [
            {"id": name, "label": name} for name, _c in sn.REMAP_TARGETS
        ]
        zones = []
        for zone in sn.LIGHT_ZONES:
            label, slots = LIGHT_ZONE_META[zone]
            zones.append(
                {
                    "id": str(zone),
                    "label": label,
                    "slots": [{"index": i, "label": s} for i, s in enumerate(slots)],
                }
            )
        return {
            "groups": [
                {
                    "id": "deadzones",
                    "title": "Stick & trigger dead zones",
                    "type": "fields",
                    "note": (
                        "Inner dead zones rescale the response curve exactly like GameSir Connect. "
                        "End points are shown for reference and are read-only here."
                    ),
                    "fields": [
                        {"path": "deadzones.left_stick", "label": "Left stick · inner", "type": "range", "min": 0, "max": 50, "suffix": "%"},
                        {"path": "deadzones.right_stick", "label": "Right stick · inner", "type": "range", "min": 0, "max": 50, "suffix": "%"},
                        {"path": "deadzones.left_trigger", "label": "Left trigger · begin", "type": "range", "min": 0, "max": 50, "suffix": "%"},
                        {"path": "deadzones.right_trigger", "label": "Right trigger · begin", "type": "range", "min": 0, "max": 50, "suffix": "%"},
                    ],
                    "readonly": [
                        {"path": "deadzones_max.left_stick", "label": "Left stick end"},
                        {"path": "deadzones_max.right_stick", "label": "Right stick end"},
                        {"path": "deadzones_max.left_trigger", "label": "Left trigger end"},
                        {"path": "deadzones_max.right_trigger", "label": "Right trigger end"},
                    ],
                },
                {
                    "id": "vibration",
                    "title": "Vibration",
                    "type": "vibration",
                    "note": "Strength is a percentage. The test pulse previews one strength on the pad's motors.",
                    "fields": [
                        {"path": "vibration.left", "label": "Left grip", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                        {"path": "vibration.right", "label": "Right grip", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                    ],
                },
                {
                    "id": "remap",
                    "title": "Button remapping",
                    "type": "remap",
                    "note": "Maps a button to a single other gamepad button. Anything complex made in GameSir Connect is left untouched as “Custom”.",
                    "sources": [{"id": name, "label": name} for name, _c in sn.REMAP_SOURCES],
                    "targets": targets,
                },
                {
                    "id": "light",
                    "title": "Lighting",
                    "type": "fields",
                    "fields": [
                        {"path": "light.brightness", "label": "Brightness", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                        {"path": "light.speed", "label": "Speed", "type": "range", "min": 0, "max": 100, "suffix": "%"},
                        {"path": "light.mode", "label": "Effect", "type": "select", "choices": LIGHT_MODES},
                    ],
                },
                {
                    "id": "light_colors",
                    "title": "Lighting colours",
                    "type": "colors",
                    "note": "Colours are stored as HSV (hue 0–255, saturation and value 0–100).",
                    "zones": zones,
                },
            ]
        }

    def state(self) -> dict[str, Any]:
        settings, _blocks = self._read_settings()
        return {
            "info": self.info(),
            "settings": settings,
            "schema": self.schema(),
            "capabilities": ["deadzones", "remap", "vibration", "lighting", "battery", "backup"],
        }

    # -- apply -------------------------------------------------------------

    def apply(self, patch: dict[str, Any]) -> dict[str, Any]:
        self._ensure_verified()
        current, blocks = self._read_settings()
        planned: list[tuple[sn.Block, bytes, bytes]] = []  # (block, old, new)

        # vibration
        if isinstance(patch.get("vibration"), dict):
            pv = patch["vibration"]
            block = sn.BLOCKS["vibrate_param"]
            old = blocks[block.key]
            left = pv.get("left", current["vibration"]["left"])
            right = pv.get("right", current["vibration"]["right"])
            try:
                new = sn.with_vibration(old, left=int(left), right=int(right))
            except Exception as exc:
                raise DeviceError(str(exc)) from exc
            if new != old:
                planned.append((block, old, new))

        # deadzones
        if isinstance(patch.get("deadzones"), dict):
            pdz = patch["deadzones"]
            for side, index, kind, points_at in (
                ("left_stick", 0, "stick_curve", sn.STICK_POINTS),
                ("right_stick", 1, "stick_curve", sn.STICK_POINTS),
                ("left_trigger", 0, "trigger_param", sn.TRIG_POINTS),
                ("right_trigger", 1, "trigger_param", sn.TRIG_POINTS),
            ):
                if side not in pdz:
                    continue
                key = (
                    f"stick_curve/{index:02x}/00"
                    if kind == "stick_curve"
                    else f"trigger_param/{index:02x}"
                )
                block = sn.BLOCKS[key]
                old = blocks[block.key]
                try:
                    new = sn.with_begin_deadzone(old, points_at, int(pdz[side]))
                except Exception as exc:
                    raise DeviceError(f"{side}: {exc}") from exc
                if new != old:
                    planned.append((block, old, new))

        # remap
        if isinstance(patch.get("remap"), dict):
            source_by_name = dict(sn.REMAP_SOURCES)
            target_by_name = dict(sn.REMAP_TARGETS)
            for name, target in patch["remap"].items():
                if name not in source_by_name:
                    raise DeviceError(f"Unknown remap source {name!r}")
                block = sn.BLOCKS[f"key_mapping/00/{source_by_name[name]:02x}"]
                old = blocks[block.key]
                if target in ("Default", None, name):
                    code = source_by_name[name]
                elif target in ("Custom", "Foreign"):
                    continue
                elif target in target_by_name:
                    code = target_by_name[target]
                else:
                    raise DeviceError(f"Cannot map {name} to {target!r}")
                try:
                    new = sn.with_key_target(old, code)
                except Exception as exc:
                    raise DeviceError(str(exc)) from exc
                if new != old:
                    planned.append((block, old, new))

        # lighting
        if isinstance(patch.get("light"), dict):
            pl = patch["light"]
            block = sn.BLOCKS["light_param"]
            old = blocks[block.key]
            try:
                new = sn.with_light_param(
                    old,
                    brightness=_opt_int(pl.get("brightness")),
                    speed=_opt_int(pl.get("speed")),
                    mode=_opt_int(pl.get("mode")),
                )
            except Exception as exc:
                raise DeviceError(str(exc)) from exc
            if new != old:
                planned.append((block, old, new))

            colors = pl.get("colors")
            if isinstance(colors, dict):
                for zone_str, slots in colors.items():
                    try:
                        zone = int(zone_str)
                    except ValueError:
                        raise DeviceError(f"Bad light zone {zone_str!r}")
                    if zone not in sn.LIGHT_ZONES:
                        raise DeviceError(f"Unknown light zone {zone_str!r}")
                    block = sn.BLOCKS[f"light_color/{zone:02x}"]
                    old = blocks[block.key]
                    new = old
                    for slot_index, hsv in enumerate(slots):
                        if not isinstance(hsv, dict):
                            continue
                        try:
                            new = sn.with_light_color(
                                new,
                                slot_index,
                                sn.HSV(int(hsv["h"]), int(hsv["s"]), int(hsv["v"])),
                            )
                        except Exception as exc:
                            raise DeviceError(f"zone {zone} slot {slot_index}: {exc}") from exc
                    if new != old:
                        planned.append((block, old, new))

        if not planned:
            return self.state()

        done: list[tuple[sn.Block, bytes]] = []
        try:
            for block, old, new in planned:
                done.append((block, old))
                self._write_block(block, old, new)
        except Exception:
            for block, old in reversed(done):
                try:
                    cur = self._read_block(block)
                    if cur != old:
                        self._set_block(block, old)
                except Exception:
                    pass
            raise
        self._save()
        return self.state()

    def test_vibration(self, left: int, right: int) -> dict[str, Any]:
        if not (0 <= int(left) <= 100 and 0 <= int(right) <= 100):
            raise DeviceError("Vibration strength must be 0-100")
        body = self._request(
            "set_vibrate_test", bytes((int(left), int(right), 0, 0))
        )
        if not sn.set_succeeded(body):
            raise DeviceError(f"Vibration test rejected (status {body.hex()})")
        return {"ok": True, "left": int(left), "right": int(right)}

    # -- backup / restore --------------------------------------------------

    def backup(self) -> dict[str, Any]:
        self._ensure_verified()
        blocks: dict[str, str] = {}
        for block in sn.BLOCKS.values():
            blocks[block.key] = self._read_block(block).hex()
        return {
            "format": BACKUP_FORMAT,
            "model": "supernova",
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "device_type": sn.DEVICE_TYPE_ID,
            "blocks": blocks,
        }

    def restore(self, backup: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(backup, dict) or backup.get("format") != BACKUP_FORMAT:
            raise DeviceError("Not a Super Nova backup created by GameSir Mac")
        self._ensure_verified()
        want_blocks = backup.get("blocks") or {}
        current, current_blocks = self._read_settings()
        _ = current
        writes: list[tuple[sn.Block, bytes, bytes, bytes]] = []
        skipped: list[str] = []
        for key, want_hex in want_blocks.items():
            block = sn.BLOCKS.get(key)
            if block is None or not block.restorable:
                skipped.append(key)
                continue
            try:
                want = bytes.fromhex(want_hex)
            except ValueError:
                raise DeviceError(f"Bad block data for {key}")
            have = current_blocks.get(key)
            if have is None:
                have = self._read_block(block)
                current_blocks[key] = have
            if len(want) != len(have):
                raise DeviceError(f"{key}: backup has {len(want)} bytes, pad has {len(have)}")
            if want != have:
                writes.append((block, have, want, want))
        done: list[tuple[sn.Block, bytes]] = []
        try:
            for block, old, new, _ in writes:
                done.append((block, old))
                self._write_block(block, old, new)
        except Exception:
            for block, old in reversed(done):
                try:
                    cur = self._read_block(block)
                    if cur != old:
                        self._set_block(block, old)
                except Exception:
                    pass
            raise
        if writes:
            self._save()
        after = self.backup()
        remaining = {
            k: (want_blocks.get(k), after["blocks"].get(k))
            for k in set(want_blocks) | set(after["blocks"])
            if want_blocks.get(k) != after["blocks"].get(k)
        }
        return {
            "ok": True,
            "written": [b.key for b, _o, _n, _w in writes],
            "skipped": skipped,
            "remaining_diff": remaining,
            "state": self.state(),
        }


def _opt_int(value: Any) -> int | None:
    return None if value is None else int(value)

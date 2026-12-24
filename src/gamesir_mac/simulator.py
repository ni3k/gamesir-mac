"""In-memory GameSir controllers for demo mode and hardware-free tests.

Both simulators answer real wire frames built/parsed by the same protocol
modules as the hardware sessions, so the entire stack (session, schema,
verified writes, backups) is exercised without a controller.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from .devices.nova2lite import Nova2LiteSession
from .devices.supernova import SuperNovaSession
from .protocols import gcm, supernova as sn


# ---------------------------------------------------------------------------
# Super Nova simulator, seeded with the factory/capture-01 values
# ---------------------------------------------------------------------------


def default_supernova_store() -> dict[str, bytes]:
    store: dict[str, bytes] = {}
    store["get_device_info/"] = bytes.fromhex("0301060000000000006400")
    store["get_version/02"] = bytes.fromhex("027604020300000250317a01000000")
    store["get_vibrate_param/"] = bytes.fromhex("4b4b00004b4b")
    store["get_light_param/"] = bytes.fromhex("2a3201")
    store["get_light_color/00"] = bytes.fromhex("00000064000000000000000000")
    store["get_light_color/04"] = bytes.fromhex("0492642a000000000000000000")
    store["get_light_color/05"] = bytes.fromhex("05556406006406aa64062a6406")
    store["get_light_color/06"] = bytes.fromhex("06000006000006000006000006")
    store["get_stick_curve/0000"] = bytes.fromhex("000000000000000132050014103532555464640032")
    store["get_stick_curve/0100"] = bytes.fromhex("010001000000000132050014103532555464640032")
    store["get_stick_mapping/00"] = bytes.fromhex("002828500000000132320000")
    store["get_stick_mapping/01"] = bytes.fromhex("012828500000000132320000")
    store["get_trigger_param/00"] = bytes.fromhex("00000a1405001310323251545f640032")
    store["get_trigger_param/01"] = bytes.fromhex("01000a1405001310323251545f640032")
    store["get_motion_curve/00"] = bytes.fromhex("0000000000003200001e1e3232464664640032")
    store["get_motion_mapping/"] = bytes.fromhex("2828000000000032320000")
    store["get_dpad_param/"] = bytes.fromhex("00000100")
    expressive = {0x14, 0x15, 0x16, 0x17, 0x1C, 0x1D, 0x1E, 0x1F}
    for k in sn.KEY_IDS:
        b = bytearray(16)
        b[6] = k
        if k in expressive:
            b[9] = 1
        else:
            b[9] = 0
            b[10] = 1
            b[11] = 1
            b[12] = k
        store[f"get_key_mapping/00{k:02x}"] = bytes(b)
    return store


class SimSuperNovaLink:
    def __init__(self, *, device_type: int | None = None, ignore_writes: bool = False):
        self.store = default_supernova_store()
        if device_type is not None:
            info = bytearray(self.store["get_device_info/"])
            info[0] = device_type
            self.store["get_device_info/"] = bytes(info)
        self.ignore_writes = ignore_writes
        self.writes: list[str] = []
        self.saves = 0
        self.sent: list[tuple[str, bytes]] = []

    def _key_for_set(self, kind: str, payload: bytes) -> str:
        for block in sn.BLOCKS.values():
            if block.kind == kind and all(
                off < len(payload) and payload[off] == val for off, val in block.id_at
            ):
                return f"get_{kind}/{bytes(block.args).hex()}"
        raise KeyError(kind)

    def request(self, name: str, payload: bytes = b"") -> bytes:
        if name not in sn.COMMANDS:
            raise ValueError(name)
        group, op = sn.COMMANDS[name]
        sn.encode_request(group, op, payload)
        payload = bytes(payload)
        self.sent.append((name, payload))
        if name.startswith("get_"):
            key = f"{name}/{payload.hex()}"
            if key not in self.store:
                raise TimeoutError(f"no block {key}")
            return self.store[key]
        if name == "save_config_page":
            self.saves += 1
            return b"\x00"
        if name == "set_vibrate_test":
            return b"\x00"
        self.writes.append(name)
        kind = name[4:]
        key = self._key_for_set(kind, payload)
        if len(payload) != len(self.store[key]):
            return b"\x01"
        if not self.ignore_writes:
            self.store[key] = payload
        return b"\x00"


# ---------------------------------------------------------------------------
# Nova 2 Lite simulator over a fake GCM transport
# ---------------------------------------------------------------------------


class SimGcmTransport:
    def __init__(self, kind: str = "usb", supernova: bool = False):
        self.kind = kind
        self.ble = kind == "ble"
        self.supernova = supernova
        self.device_info: dict[str, str] = {}
        self.strip = {
            "left": (0, 0, 0),
            "center": (170, 100, 50),
            "right": (0, 0, 0),
            "effect": 3,
            "speed": 50,
        }
        self.battery_raw = 0x52  # 82%, not charging
        self.deadzones = {
            int(z): v
            for z, v in {
                gcm.DeadZone.LEFT_STICK_INNER: 5,
                gcm.DeadZone.RIGHT_STICK_INNER: 5,
                gcm.DeadZone.LEFT_STICK_OUTER: 0,
                gcm.DeadZone.RIGHT_STICK_OUTER: 0,
                gcm.DeadZone.LEFT_TRIGGER_FRONT: 5,
                gcm.DeadZone.RIGHT_TRIGGER_FRONT: 5,
                gcm.DeadZone.LEFT_TRIGGER_BACK: 95,
                gcm.DeadZone.RIGHT_TRIGGER_BACK: 95,
                gcm.DeadZone.LEFT_STICK_ANTI: 0,
                gcm.DeadZone.RIGHT_STICK_ANTI: 0,
            }.items()
        }
        self.features = {int(f): False for f in gcm.Feature}
        self.features[int(gcm.Feature.AUTO_POWER_ON_DOCK)] = True
        self.vib = [75, 0, 0, 0, 75, 0, 0, 0]
        self.light_rgb = [255, 255, 255]
        self.light_effect = 1
        self.remap: dict[int, list[int]] = {int(k): [] for k in gcm.NOVA_REMAP_SOURCES}
        self.mapping: dict[int, tuple[int, int]] = {1: (0, 0), 2: (0, 0)}  # mapid -> target, flag
        self.quick = [False, False]
        self.profiles = [4, 1]  # total, current
        self.auto_sleep = 10
        self.state_stream = 0
        self._state_written = 0
        self._closed = False
        self.raw_writes: list[bytes] = []

    def close(self) -> None:
        self._closed = True

    def _reply(self, prefix: list[int] | bytes) -> bytes:
        body = bytes(prefix)
        return body + bytes([gcm.checksum(body)])

    def basic_info(self) -> bytes:
        if self.supernova:
            # Exact 19-byte reply captured from GameSir-Nova Pro (Super Nova)
            return bytes.fromhex("a05a59be4a92000100050d01e907040b000200")
        # 19-byte layout (without the optional leading 0xC9):
        # MAC(6) hw(2) radio(1) 00 fw(2) date(4) gcm(2) battery(1)
        payload = (
            bytes.fromhex("001122334455")
            + bytes([0x01, 0x00, 0x00, 0x00, 0x82, 0x01])
            + bytes([0xE9, 0x07, 0x18, 0x0A])  # 2025/07/24
            + bytes([0x04, 0x02])  # GCM 2.4
            + bytes([0x52])  # 82 %
        )
        if self.ble:
            return b"\xC9" + payload
        return payload

    def _small(self, frame: bytes, table: dict[int, int]) -> bytes:
        cmd, sub = frame[0], frame[1]
        flag, val = frame[3], frame[4]
        if flag == 1:
            table[int(sub)] = int(val)
        cur = table[int(sub)]
        return self._reply([cmd, sub, 6, flag, cur])

    def exchange(self, frame: bytes) -> bytes:
        frame = bytes(frame)
        cmd = frame[0]
        if cmd == gcm.CMD_GET_INFO:
            return self._reply([0x24, 0x01, 0x05, 0x00 if self.supernova else self.battery_raw])
        if cmd == gcm.CMD_DEAD_ZONE:
            return self._small(frame, self.deadzones)
        if cmd == gcm.CMD_FEATURE:
            ftable = {k: (1 if v else 0) for k, v in self.features.items()}
            reply = self._small(frame, ftable)
            for k, v in ftable.items():
                self.features[k] = bool(v)
            return reply
        if cmd == gcm.CMD_GENERAL:
            if not self.ble:
                raise TimeoutError("auto-sleep has no reply over USB")
            if frame[3] == 1:
                self.auto_sleep = int(frame[4])
            return self._reply([cmd, frame[1], 6, frame[3], self.auto_sleep])
        if cmd == gcm.CMD_VIBRATION:
            if frame[3] == 1:
                self.vib = list(frame[4:12])
            body = [0x25, 1, 13, frame[3]] + self.vib
            return self._reply(body)
        if cmd == gcm.CMD_LIGHTING and len(frame) > 1 and frame[1] == gcm.LIGHT_V2_STRIP_SUBTYPE:
            if frame[3] == 1 and len(frame) >= 15:
                self.strip = {
                    "left": (frame[4], frame[5], frame[6]),
                    "center": (frame[7], frame[8], frame[9]),
                    "right": (frame[10], frame[11], frame[12]),
                    "effect": frame[13],
                    "speed": frame[14],
                }
            st = self.strip
            body = [0x05, 0x04, 16, frame[3], *st["left"], *st["center"], *st["right"], st["effect"], st["speed"]]
            return self._reply(body)
        if cmd == gcm.CMD_LIGHTING and len(frame) > 1 and frame[1] == gcm.CMD_LIGHTING_BUTTON:
            action = frame[3]
            if action == 1 and len(frame) >= 10:
                self.light_rgb = [frame[5], frame[6], frame[7]]
                self.light_effect = frame[8]
            elif action == 2:
                self.light_rgb = [255, 255, 255]
                self.light_effect = 1
            key = frame[4] if len(frame) > 4 else 0xC2
            return self._reply([0x05, 0x08, 10, action, key, *self.light_rgb, self.light_effect])
        if cmd == gcm.CMD_REMAP:
            action = frame[1]
            key = frame[3]
            if action == 1:
                n = frame[4]
                targets = [b for b in frame[5 : 5 + n] if b]
                self.remap[int(key)] = targets[:3]
            elif action == 2:
                self.remap[int(key)] = []
            targets = self.remap.get(int(key), [])
            return self._reply([0xF1, action, 0x09, key, len(targets), *(targets + [0, 0, 0])[:3]])
        if cmd == gcm.CMD_KEY_MAPPING:
            action = frame[1]
            map_id = frame[2]
            if action == 1:
                target, flag = frame[3], frame[4]
                self.mapping[int(map_id)] = (target, flag)
            elif action == 2:
                self.mapping[int(map_id)] = (0, 0)
            target, flag = self.mapping.get(int(map_id), (0, 0))
            return self._reply([0x1F, action, map_id, target, flag])
        if cmd == gcm.CMD_TRIGGER_QUICK:
            if frame[1] == 1:
                self.quick = [frame[2] == 1, frame[3] == 1]
            vals = [1 if q else 2 for q in self.quick]
            return self._reply([0x21, frame[1], *vals])
        if cmd == gcm.CMD_SLOT:
            if not self.ble or self.supernova:
                raise TimeoutError("profile slots have no reply on this connection")
            if frame[3] == 1 and frame[2] != 5:
                # switch: [29,1,6,1,slot,...]
                self.profiles[1] = frame[4]
            return self._reply([0x29, 1, 7, 0, self.profiles[0], self.profiles[1]])
        if cmd == gcm.CMD_RESTORE:
            self._reset_defaults()
            return self._reply([0x15, 0x01, 4])
        raise TimeoutError(f"simulator does not handle command {cmd:#04x}")

    def _reset_defaults(self) -> None:
        self.deadzones.update({
            int(gcm.DeadZone.LEFT_STICK_INNER): 5,
            int(gcm.DeadZone.RIGHT_STICK_INNER): 5,
            int(gcm.DeadZone.LEFT_STICK_OUTER): 0,
            int(gcm.DeadZone.RIGHT_STICK_OUTER): 0,
            int(gcm.DeadZone.LEFT_TRIGGER_FRONT): 5,
            int(gcm.DeadZone.RIGHT_TRIGGER_FRONT): 5,
            int(gcm.DeadZone.LEFT_TRIGGER_BACK): 95,
            int(gcm.DeadZone.RIGHT_TRIGGER_BACK): 95,
            int(gcm.DeadZone.LEFT_STICK_ANTI): 0,
            int(gcm.DeadZone.RIGHT_STICK_ANTI): 0,
        })
        self.vib = [75, 0, 0, 0, 75, 0, 0, 0]
        self.light_rgb = [255, 255, 255]
        self.light_effect = 1
        self.remap = {int(k): [] for k in gcm.NOVA_REMAP_SOURCES}
        self.mapping = {1: (0, 0), 2: (0, 0)}
        self.quick = [False, False]
        self.auto_sleep = 10

    def write_raw(self, payload: bytes) -> None:
        payload = bytes(payload)
        self.raw_writes.append(payload)
        if payload and payload[0] == gcm.STATE_REPORT:
            self._state_written += 1
            return
        if payload and payload[0] == 0xF3 and len(payload) >= 4:
            self.state_stream = payload[3]

    def poll_state(self) -> bytes | None:
        if not self.state_stream:
            return None
        # Smooth demo motion so the live view visibly works.
        t = time.monotonic()
        lx = int(16000 * (0.5 + 0.5 * __import__("math").sin(t * 1.2)))
        ly = int(16000 * (0.5 + 0.5 * __import__("math").cos(t * 1.2)))
        rx = int(12000 * __import__("math").sin(t * 0.9))
        ry = int(12000 * __import__("math").cos(t * 0.9))
        lt = int((__import__("math").sin(t * 0.7) * 0.5 + 0.5) * 255)
        rt = int((__import__("math").cos(t * 0.6) * 0.5 + 0.5) * 255)
        b4 = 0x01 if int(t) % 6 in (0, 1) else 0x00
        b5 = 0x10 if int(t) % 4 == 0 else 0x00
        body = bytearray(23)
        body[0] = 0xF4
        body[1] = 0x00
        body[2] = 0x17
        body[3] = 0x00
        body[4] = b4
        body[5] = b5
        body[6] = 0
        body[7] = 0
        body[8:10] = lx.to_bytes(2, "little", signed=True)
        body[10:12] = ly.to_bytes(2, "little", signed=True)
        body[12:14] = rx.to_bytes(2, "little", signed=True)
        body[14:16] = ry.to_bytes(2, "little", signed=True)
        body[16] = lt
        body[17] = rt
        body[18] = 0
        body[19] = 0xFF
        body[20] = 0x82
        body[21] = 0x01
        body[22] = sum(body[:22]) & 0xFF
        return bytes(body)


def make_demo_sessions() -> list[Any]:
    supernova = SuperNovaSession(
        SimSuperNovaLink(),
        connection="dongle (demo)",
        identity="demo:supernova",
        transport_name="Simulated dongle (0xFFA0)",
    )
    nova_usb = Nova2LiteSession(
        SimGcmTransport("usb"),
        kind="usb",
        connection="wired (demo)",
        identity="demo:nova2lite",
    )
    return [supernova, nova_usb]

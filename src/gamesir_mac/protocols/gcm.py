"""GameSir GCM protocol: framing, commands and state parsing.

Used by the Nova 2 Lite over its USB vendor HID interface (0xFF7A) and over
Bluetooth LE (GCM service 0x8650, characteristic 0x865F).  The same frame
format is used by GameSir's Android SDK.

Frame::

    [cmd, subtype, length, body..., checksum]

``length`` counts the whole frame including checksum; ``checksum`` is the
8-bit sum of every preceding byte.  Two legacy commands (0x01 basic info and
0x1F key mapping) do not carry a length byte.

This is a clean-room Python implementation of the wire format documented in
the public interoperability notes (see docs/SOURCES.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

CMD_BASIC_INFO = 0x01
CMD_LIGHTING = 0x05
CMD_LIGHTING_BUTTON = 0x08
CMD_DEAD_ZONE = 0x07
CMD_RESTORE = 0x15
CMD_KEY_MAPPING = 0x1F
CMD_TRIGGER_QUICK = 0x21
CMD_FEATURE = 0x23
CMD_GET_INFO = 0x24
CMD_VIBRATION = 0x25
CMD_GENERAL = 0x26
CMD_SLOT = 0x29
CMD_STATE_REPORT = 0xF3
CMD_REMAP = 0xF1
STATE_REPORT = 0xF4
CMD_LIGHTING_V3 = 0x05


class ProtocolError(ValueError):
    pass


def checksum(frame: bytes | bytearray) -> int:
    return sum(frame) & 0xFF


def seal(frame: bytes | bytearray) -> bytes:
    """Append the checksum to a frame whose last byte is a placeholder."""
    body = bytes(frame[:-1]) if frame else b""
    # Callers pass a trailing 0 placeholder; we replace it.
    if frame:
        return body + bytes([checksum(body)])
    return b""


def verify(request: bytes, reply: bytes | None, min_len: int = 2) -> bytes:
    if not reply:
        raise ProtocolError("empty reply")
    if len(reply) < min_len:
        raise ProtocolError(f"reply too short ({len(reply)} < {min_len} bytes)")
    if reply[0] != request[0]:
        raise ProtocolError(
            f"reply is for command {reply[0]:#04x}, expected {request[0]:#04x}"
        )
    if reply[-1] != checksum(reply[:-1]):
        raise ProtocolError("reply checksum mismatch")
    return bytes(reply)


def trim_report(reply: bytes) -> bytes:
    """Cut a zero-padded 64-byte HID report down to its GCM frame.

    Replies over USB come in three shapes:
      * a normal GCM frame with a length byte and checksum at length-1;
      * the request echoed with the value filled in and a checksum over the
        whole 64-byte report (last byte);
      * a frame with no length byte (0x1F) ending in a checksum, zero padded.
    """
    r = bytes(reply).rstrip(b"\x00")
    if len(r) >= 3:
        n = r[2]
        if 3 <= n <= len(r) and r[n - 1] == checksum(r[: n - 1]):
            return r[:n]
    if reply and reply[-1] == checksum(reply[:-1]):
        return bytes(reply)
    if len(r) >= 3:
        # Shortest prefix ending in a valid checksum, no length byte (0x1F).
        for n in range(3, len(r) + 1):
            if r[n - 1] == checksum(r[: n - 1]):
                return r[:n]
    return bytes(reply)


# --- basic info (0x01) -------------------------------------------------------


@dataclass
class BasicInfo:
    mac: str
    hardware_version: str
    radio_version: str
    firmware_version: str
    production_date: str
    gcm_version: str
    battery_raw: int = 0
    raw: bytes = b""

    @property
    def charging(self) -> bool:
        # Byte 18 is 0xFF while charging on newer firmware.
        return self.battery_raw == 0xFF

    @property
    def battery(self) -> int | None:
        if self.charging:
            return None
        return self.battery_raw if self.battery_raw <= 100 else None


def basic_info_query() -> bytes:
    return bytes([CMD_BASIC_INFO, 0x01])


def basic_info_parse(reply: bytes) -> BasicInfo:
    r = bytes(reply)
    if len(r) >= 20 and r[0] == 0xC9:
        r = r[:20]
    elif len(r) >= 19:
        r = b"\xc9" + r[:19]
    else:
        raise ProtocolError(f"not a basic-info reply ({len(r)} bytes)")
    return BasicInfo(
        mac=":".join(f"{b:02X}" for b in r[1:7]),
        hardware_version=f"{r[8]:02x}.{r[7]:02x}",
        radio_version=f"{r[9]:02x}",
        firmware_version=f"{r[11]:02x}{r[12]:02x}",
        production_date=f"{r[13] | (r[14] << 8)}/{r[15]:02d}/{r[16]:02d}",
        gcm_version=f"{r[18]}.{r[17]}",
        battery_raw=r[19] if len(r) > 19 else 0,
        raw=r,
    )


# --- host info / battery (0x24) ---------------------------------------------


def host_info_query() -> bytes:
    return seal(bytes([CMD_GET_INFO, 0x01, 4, 0]))


@dataclass
class Battery:
    raw: int

    @property
    def level(self) -> int:
        return min(self.raw & 0x7F, 100)

    @property
    def charging(self) -> bool:
        return bool(self.raw & 0x80)


def host_info_parse(request: bytes, reply: bytes) -> Battery:
    return Battery(verify(request, reply, min_len=5)[3])


# --- small 6-byte query/set commands (dead zones, features, general) ---------


class DeadZone(IntEnum):
    LEFT_STICK_INNER = 1
    RIGHT_STICK_INNER = 2
    LEFT_STICK_OUTER = 3
    RIGHT_STICK_OUTER = 4
    LEFT_TRIGGER_FRONT = 5
    RIGHT_TRIGGER_FRONT = 6
    LEFT_TRIGGER_BACK = 7
    RIGHT_TRIGGER_BACK = 8
    LEFT_STICK_ANTI = 9
    RIGHT_STICK_ANTI = 10


OUTER_DEAD_ZONE_MAX = 25  # firmware 8201 overflows above 25%


class Feature(IntEnum):
    DPAD_DIAGONAL_LOCK = 0x01
    LOW_BATTERY_WARNING = 0x02
    SWAP_STICKS = 0x03
    SWAP_LEFT_STICK_DPAD = 0x04
    INVERT_STICKS_XY = 0x05
    INVERT_LEFT_X = 0x06
    INVERT_LEFT_Y = 0x07
    INVERT_RIGHT_X = 0x08
    INVERT_RIGHT_Y = 0x09
    LEFT_STICK_RAW = 0x10
    RIGHT_STICK_RAW = 0x11
    PLAY_WHILE_CHARGING = 0x12
    AUTO_POWER_ON_DOCK = 0x13
    SWAP_LT_LB = 0x15
    SWAP_RT_RB = 0x16


GENERAL_AUTO_SLEEP = 0x01


def _small(cmd: int, sub: int, value: int | None) -> bytes:
    if value is not None and not 0 <= value <= 0xFF:
        raise ValueError(f"value {value} out of range 0-255")
    flag, val = (0, 0) if value is None else (1, value)
    return seal(bytes([cmd, sub, 6, flag, val, 0]))


def _small_value(request: bytes, reply: bytes) -> int:
    return verify(request, reply, min_len=6)[4]


def dead_zone_query(zone: DeadZone) -> bytes:
    return _small(CMD_DEAD_ZONE, int(zone), None)


def dead_zone_set(zone: DeadZone, value: int) -> bytes:
    return _small(CMD_DEAD_ZONE, int(zone), value)


def dead_zone_parse(request: bytes, reply: bytes) -> int:
    return _small_value(request, reply)


def feature_query(feature: Feature) -> bytes:
    return _small(CMD_FEATURE, int(feature), None)


def feature_set(feature: Feature, enabled: bool) -> bytes:
    return _small(CMD_FEATURE, int(feature), int(bool(enabled)))


def feature_parse(request: bytes, reply: bytes) -> bool:
    return _small_value(request, reply) == 1


def auto_sleep_query() -> bytes:
    return _small(CMD_GENERAL, GENERAL_AUTO_SLEEP, None)


def auto_sleep_set(minutes: int) -> bytes:
    return _small(CMD_GENERAL, GENERAL_AUTO_SLEEP, minutes)


def auto_sleep_parse(request: bytes, reply: bytes) -> int:
    return _small_value(request, reply)


# --- vibration (0x25) --------------------------------------------------------


@dataclass
class Vibration:
    left_grip: int
    left_trigger: int
    left_trigger_pressed: bool
    left_trigger_sync: bool
    right_grip: int
    right_trigger: int
    right_trigger_pressed: bool
    right_trigger_sync: bool


def vibration_query() -> bytes:
    return seal(bytes([CMD_VIBRATION, 1, 13, 0] + [0] * 8 + [0]))


def vibration_set(v: Vibration) -> bytes:
    for name in ("left_grip", "left_trigger", "right_grip", "right_trigger"):
        if not 0 <= getattr(v, name) <= 0xFF:
            raise ValueError(f"{name} out of range 0-255")
    body = [
        v.left_grip,
        v.left_trigger,
        int(v.left_trigger_pressed),
        int(v.left_trigger_sync),
        v.right_grip,
        v.right_trigger,
        int(v.right_trigger_pressed),
        int(v.right_trigger_sync),
    ]
    return seal(bytes([CMD_VIBRATION, 1, 13, 1] + body + [0]))


def vibration_parse(request: bytes, reply: bytes) -> Vibration:
    r = verify(request, reply, min_len=13)
    return Vibration(
        r[4], r[5], r[6] == 1, r[7] == 1, r[8], r[9], r[10] == 1, r[11] == 1
    )


# --- rumble test (raw report, no reply) --------------------------------------


def rumble(left: int, right: int) -> bytes:
    if not (0 <= left <= 100 and 0 <= right <= 100):
        raise ValueError("strength must be 0-100")
    return bytes([0x04, left, 0x08, right, 0x08, 0x00, 0x08, 0x00, 0x08])


# --- restore defaults (0x15) -------------------------------------------------


def restore_all() -> bytes:
    return seal(bytes([CMD_RESTORE, 0x01, 4, 0]))


# --- keys --------------------------------------------------------------------


class Key(IntEnum):
    UP = 432
    DOWN = 433
    LEFT = 434
    RIGHT = 435
    A = 436
    B = 437
    X = 439
    Y = 440
    LB = 442
    RB = 443
    SELECT = 444
    START = 445
    LT = 446
    RT = 447
    L3 = 448
    R3 = 449
    HOME = 450
    L4 = 459
    R4 = 461
    CAPTURE = 468
    LS_LEFT = 495
    LS_UP_LEFT = 496
    LS_UP = 497
    LS_UP_RIGHT = 498
    LS_RIGHT = 499
    LS_DOWN_RIGHT = 500
    LS_DOWN = 501
    LS_DOWN_LEFT = 502
    RS_LEFT = 503
    RS_UP_LEFT = 504
    RS_UP = 505
    RS_UP_RIGHT = 506
    RS_RIGHT = 507
    RS_DOWN_RIGHT = 508
    RS_DOWN = 509
    RS_DOWN_LEFT = 510


def scan_code(key: int) -> int:
    return int(key) & 0xFF


def key_from_scan(scan: int, kind: int = 1) -> int:
    return 0 if scan == 0 else (kind << 8) | scan


# --- remapping over USB/dongle (0xF1, T4N2) ----------------------------------


NOVA_REMAP_SOURCES = [
    Key.A, Key.B, Key.X, Key.Y, Key.LB, Key.RB, Key.LT, Key.RT,
    Key.UP, Key.DOWN, Key.LEFT, Key.RIGHT, Key.L4, Key.R4, Key.L3, Key.R3,
    Key.SELECT, Key.START, Key.CAPTURE,
]
NOVA_REMAP_TARGETS = [
    Key.A, Key.B, Key.X, Key.Y, Key.UP, Key.DOWN, Key.LEFT, Key.RIGHT, Key.LB,
    Key.RB, Key.LT, Key.RT, Key.L3, Key.R3, Key.SELECT, Key.START, Key.CAPTURE,
]
REMAP_MAX_TARGETS = 3


def remap_query(key: int) -> bytes:
    return seal(bytes([CMD_REMAP, 0x00, 0x09, scan_code(key), 0, 0, 0, 0, 0]))


def remap_set(key: int, targets: list[int] | tuple[int, ...]) -> bytes:
    if not 1 <= len(targets) <= REMAP_MAX_TARGETS:
        raise ValueError(f"1 to {REMAP_MAX_TARGETS} targets, not {len(targets)}")
    codes = [scan_code(t) for t in targets] + [0] * (REMAP_MAX_TARGETS - len(targets))
    return seal(bytes([CMD_REMAP, 0x01, 0x09, scan_code(key), len(targets), *codes, 0]))


def remap_reset(key: int) -> bytes:
    return seal(bytes([CMD_REMAP, 0x02, 0x09, scan_code(key), 0, 0, 0, 0, 0]))


def remap_parse(request: bytes, reply: bytes) -> tuple[int, ...]:
    r = verify(request, reply, min_len=9)
    if r[3] != request[3]:
        raise ProtocolError(
            f"reply is for key {r[3]:#04x}, expected {request[3]:#04x}"
        )
    n = r[4]
    if n > REMAP_MAX_TARGETS:
        raise ProtocolError(f"{n} targets in the reply")
    out = []
    for b in r[5 : 5 + n]:
        k = key_from_scan(b)
        out.append(int(Key(k)) if k in Key._value2member_map_ else k)
    return tuple(out)


# --- mapping over Bluetooth (0x1F, no length byte) ---------------------------

MAPPING_ID = {Key.L4: 1, Key.R4: 2, 462: 3, 463: 4, Key.A: 11, Key.B: 12, Key.X: 13, Key.Y: 14}
KEY_BY_MAPPING_ID = {v: k for k, v in MAPPING_ID.items()}

NOVA_REMAPPABLE = [Key.L4, Key.R4]
NOVA_TARGETS = [
    Key.A, Key.B, Key.X, Key.Y, Key.UP, Key.DOWN, Key.LEFT, Key.RIGHT,
    Key.LB, Key.RB, Key.LT, Key.RT, Key.L3, Key.R3, Key.SELECT, Key.START,
]
NOVA_STICK_TARGETS = list(range(Key.LS_LEFT, Key.RS_DOWN_LEFT + 1))


@dataclass
class Mapping:
    source: int
    kind: str  # "key" | "disabled" | "macro" | "keyboard"
    targets: tuple[int, ...] = ()


def mapping_query(source: int) -> bytes:
    return seal(bytes([CMD_KEY_MAPPING, 0, MAPPING_ID[source], 0, 0, 0]))


def mapping_set(source: int, target: int | None) -> bytes:
    if target is None:
        scan, flag = 0, 0xFF
    else:
        scan, flag = scan_code(target), 0
    return seal(bytes([CMD_KEY_MAPPING, 1, MAPPING_ID[source], scan, flag, 0]))


def mapping_reset(source: int) -> bytes:
    return seal(bytes([CMD_KEY_MAPPING, 2, MAPPING_ID[source], 0, 0, 0]))


def mapping_parse(request: bytes, reply: bytes) -> Mapping:
    r = verify(request, reply, min_len=6)
    source = KEY_BY_MAPPING_ID.get(r[2])
    if source is None:
        raise ProtocolError(f"unknown mapping id {r[2]}")
    flag = r[4]
    if flag == 0xFF:
        return Mapping(source, "disabled")
    if flag == 0xFE:
        return Mapping(source, "macro")
    if flag == 0x01:
        return Mapping(source, "keyboard", (key_from_scan(r[3], 2),))
    targets = tuple(k for k in (key_from_scan(r[3]), key_from_scan(flag)) if k)
    return Mapping(source, "key", targets)


# --- trigger quick mode (0x21) -----------------------------------------------


def trigger_quick_query() -> bytes:
    return seal(bytes([CMD_TRIGGER_QUICK, 0, 1, 1, 0]))


def trigger_quick_set(left: bool, right: bool) -> bytes:
    return seal(
        bytes([CMD_TRIGGER_QUICK, 1, 1 if left else 2, 1 if right else 2, 0])
    )


def trigger_quick_parse(request: bytes, reply: bytes) -> tuple[bool, bool]:
    r = verify(request, reply, min_len=5)
    return r[2] == 1, r[3] == 1


# --- profiles / slots (0x29) -------------------------------------------------


def slot_query() -> bytes:
    return seal(bytes([CMD_SLOT, 1, 5, 0, 0]))


def slot_switch(slot: int) -> bytes:
    if not 0 <= slot <= 0xFF:
        raise ValueError("slot out of range")
    return seal(bytes([CMD_SLOT, 1, 6, 1, slot, 0]))


def slot_query_parse(request: bytes, reply: bytes) -> tuple[int, int]:
    r = verify(request, reply, min_len=7)
    return r[4], r[5]


def slot_switch_parse(request: bytes, reply: bytes) -> int:
    return verify(request, reply, min_len=6)[4]


# --- button lighting (0x05 / 0x08) ------------------------------------------

EFFECT_SOLID = 1


@dataclass
class ButtonLight:
    key: int
    rgb: tuple[int, int, int]
    effect: int
    rate: int | None = None


def light_query(key: int = Key.HOME) -> bytes:
    return seal(bytes([CMD_LIGHTING, CMD_LIGHTING_BUTTON, 6, 0, scan_code(key), 0]))


def light_set(rgb: tuple[int, int, int], key: int = Key.HOME, effect: int = EFFECT_SOLID) -> bytes:
    if any(not 0 <= c <= 255 for c in rgb):
        raise ValueError("colour components must be 0-255")
    return seal(
        bytes([CMD_LIGHTING, CMD_LIGHTING_BUTTON, 10, 1, scan_code(key), *rgb, effect, 0])
    )


def light_reset(key: int = Key.HOME) -> bytes:
    return seal(bytes([CMD_LIGHTING, CMD_LIGHTING_BUTTON, 6, 2, scan_code(key), 0]))


def light_parse(request: bytes, reply: bytes) -> ButtonLight:
    r = verify(request, reply, min_len=10)
    return ButtonLight(
        key=key_from_scan(r[4]),
        rgb=(r[5], r[6], r[7]),
        effect=r[8],
        rate=r[9] if len(r) == 11 else None,
    )


# --- lighting V2 strip (Super Nova / T4nPro over GCM) -------------------------
# From the GameSir Android app (T4nProDevCfg uses LightingCfgV2 strip):
#   query: 05 04 13 00 ... 00 <sum>                 (19 bytes)
#   set:   05 04 10 01 Lh Ls Lv Ch Cs Cv Rh Rs Rv effect speed <sum>  (16 bytes)
# Colours are HSB bytes: hue 0-255 (0-360 deg), saturation/value 0-100.
# Effects: 1 solid, 2 breathe, 3 flow, 4 rainbow, 5 radar, 255 off.

LIGHT_V2_STRIP_SUBTYPE = 0x04
LIGHT_EFFECT_SOLID = 1
LIGHT_EFFECT_BREATHE = 2
LIGHT_EFFECT_FLOW = 3
LIGHT_EFFECT_RAINBOW = 4
LIGHT_EFFECT_RADAR = 5
LIGHT_EFFECT_OFF = 255


def light_v2_strip_query() -> bytes:
    frame = bytearray(19)
    frame[0] = CMD_LIGHTING
    frame[1] = LIGHT_V2_STRIP_SUBTYPE
    frame[2] = 19
    frame[18] = checksum(frame[:18])
    return bytes(frame)


def light_v2_strip_set(left: tuple[int, int, int], center: tuple[int, int, int],
                       right: tuple[int, int, int], effect: int, speed: int) -> bytes:
    for name, col in (("left", left), ("center", center), ("right", right)):
        if len(col) != 3:
            raise ValueError(f"{name} colour must be 3 bytes")
        h, s, v = (int(x) for x in col)
        if not (0 <= h <= 255 and 0 <= s <= 100 and 0 <= v <= 100):
            raise ValueError(f"{name} colour out of range")
    if not 0 <= int(effect) <= 255:
        raise ValueError("effect out of range")
    if not 0 <= int(speed) <= 100:
        raise ValueError("speed out of range")
    frame = bytearray(16)
    frame[0] = CMD_LIGHTING
    frame[1] = LIGHT_V2_STRIP_SUBTYPE
    frame[2] = 16
    frame[3] = 1
    frame[4:7] = bytes(int(x) for x in left)
    frame[7:10] = bytes(int(x) for x in center)
    frame[10:13] = bytes(int(x) for x in right)
    frame[13] = int(effect)
    frame[14] = int(speed)
    frame[15] = checksum(frame[:15])
    return bytes(frame)


def light_v2_strip_parse(reply: bytes) -> dict:
    r = bytes(reply)
    # Replies are normally 16 bytes; accept a 19-byte padded form too and
    # trim trailing zero padding when present.
    for n in (16, 19):
        if len(r) >= n and r[n - 1] == checksum(r[: n - 1]):
            r = r[:n]
            break
    else:
        r = r.rstrip(b"\x00")
    if len(r) < 15 or r[0] != CMD_LIGHTING or r[1] != LIGHT_V2_STRIP_SUBTYPE:
        raise ProtocolError("not a V2 strip lighting reply")
    if r[-1] != checksum(r[:-1]):
        raise ProtocolError("lighting reply checksum mismatch")
    return {
        "left": (r[4], r[5], r[6]),
        "center": (r[7], r[8], r[9]),
        "right": (r[10], r[11], r[12]),
        "effect": r[13],
        "speed": r[14],
    }


# --- state report (0xF4) -----------------------------------------------------

CMD_STATE_REPORT = 0xF3


class StateReportMode(IntEnum):
    OFF = 0
    ORIGINAL = 1
    MAPPED = 2


def state_report_set(mode: StateReportMode) -> bytes:
    return seal(bytes([CMD_STATE_REPORT, 0x01, 0x05, int(mode), 0]))


def state_report_version(report: bytes) -> str | None:
    if len(report) < 22 or report[0] != STATE_REPORT or report[1] != 0 or report[2] < 23:
        return None
    return f"{report[20]:02x}{report[21]:02x}"


def state_report_parse(report: bytes) -> dict:
    """Decode a 0xF4 live state report (at least 23 bytes)."""
    r = bytes(report)
    if len(r) < 23 or r[0] != STATE_REPORT:
        raise ProtocolError("not a 0xF4 state report")
    b4, b5, b6, b7 = r[4], r[5], r[6], r[7]
    lx = int.from_bytes(r[8:10], "little", signed=True)
    ly = int.from_bytes(r[10:12], "little", signed=True)
    rx = int.from_bytes(r[12:14], "little", signed=True)
    ry = int.from_bytes(r[14:16], "little", signed=True)

    def btn(bit: int) -> bool:
        return bool(bit)

    return {
        "buttons": {
            "A": btn(b4 & 0x01),
            "B": btn(b4 & 0x02),
            "X": btn(b4 & 0x08),
            "Y": btn(b4 & 0x10),
            "LB": btn(b4 & 0x40),
            "RB": btn(b4 & 0x80),
            "LT": btn(b5 & 0x01),
            "RT": btn(b5 & 0x02),
            "View": btn(b5 & 0x04),
            "Menu": btn(b5 & 0x08),
            "Home": btn(b5 & 0x10),
            "L3": btn(b5 & 0x20),
            "R3": btn(b5 & 0x40),
            "Capture": btn(b5 & 0x80),
            "M": btn(b7 & 0x40),
        },
        "dpad": {
            "up": btn(b6 & 0x01),
            "down": btn(b6 & 0x02),
            "left": btn(b6 & 0x04),
            "right": btn(b6 & 0x08),
        },
        "sticks": {
            "left": {"x": lx, "y": ly},
            "right": {"x": rx, "y": ry},
        },
        "triggers": {"LT": r[16], "RT": r[17]},
        "firmware": state_report_version(r),
        "valid_checksum": len(r) > 22 and r[22] == (sum(r[:22]) & 0xFF),
    }

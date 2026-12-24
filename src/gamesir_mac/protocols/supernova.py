"""GameSir Super Nova (T4NPro) configuration protocol over its 2.4 GHz dongle.

The Super Nova has its own request/reply protocol, unrelated to the newer
0x0F register protocol or the GCM Bluetooth protocol.  It is exposed on the
dongle's vendor HID collection (usage page 0xFFA0)::

    request   07 <len> <group> <op> <payload...>     (32-byte OUT report)
    get reply 06 <len> <group> <op> <data...>        (64-byte IN report)
    set reply 06 04    <group> <op> <status>         (status 0 = ok)

The dongle PID 0x103E is shared with the Tarantula Pro, so a session always
queries ``get_device_info`` and requires device type 3 before writing.

Payload layouts and the dead-zone rescaling maths follow the hardware-verified
interoperability captures summarised in docs/PROTOCOL.md.  This module is pure
(no I/O) and safe to unit test against the captured fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass

VID = 0x3537
PID_WIRED = 0x100E
PID_DONGLE = 0x103E
PID_WIRED_DS4 = (0x054C, 0x09CC)
DEVICE_TYPE_ID = 3

LIVE_USAGE_PAGE = 0xFFA0
LIVE_INTERFACE = 1
REPORT_OUT = 0x07
REPORT_IN = 0x06
OUT_REPORT_LEN = 32
REPLY_LEN = 64
REPLY_TIMEOUT = 1.0
READ_RETRIES = 2

COMMANDS: dict[str, tuple[int, int]] = {
    "set_stick_curve": (0x02, 0x01),
    "get_stick_curve": (0x02, 0x02),
    "set_stick_mapping": (0x02, 0x03),
    "get_stick_mapping": (0x02, 0x04),
    "set_trigger_param": (0x03, 0x01),
    "get_trigger_param": (0x03, 0x02),
    "get_motion_curve": (0x04, 0x02),
    "get_motion_mapping": (0x04, 0x04),
    "set_key_mapping": (0x05, 0x01),
    "get_key_mapping": (0x05, 0x02),
    "set_vibrate_param": (0x06, 0x01),
    "get_vibrate_param": (0x06, 0x02),
    "set_light_param": (0x07, 0x01),
    "get_light_param": (0x07, 0x02),
    "set_light_color": (0x07, 0x03),
    "get_light_color": (0x07, 0x04),
    "save_config_page": (0x08, 0x03),
    "get_dpad_param": (0x09, 0x02),
    "get_device_info": (0x0A, 0x01),
    "set_vibrate_test": (0x0A, 0x04),
    "get_version": (0x84, 0x01),
}
_ALLOWED = frozenset(COMMANDS.values())
READ_ONLY = frozenset(n for n in COMMANDS if n.startswith("get_"))

NOTIFY_GAMEPAD_STATE = (0x0A, 0x03)
NOTIFY_PROFILE_CHANGED = (0x0A, 0x0D)


class PadError(RuntimeError):
    pass


def encode_request(group: int, op: int, payload: bytes = b"") -> bytes:
    if (group, op) not in _ALLOWED:
        raise ValueError(f"command {group:#04x}/{op:#04x} is not on the allowlist")
    payload = bytes(payload)
    if len(payload) + 3 > 0xFF:
        raise ValueError("payload too long")
    return bytes((REPORT_OUT, len(payload) + 3, group, op)) + payload


def decode_reply(report: bytes) -> tuple[int, int, bytes] | None:
    report = bytes(report)
    if len(report) < 4 or report[0] != REPORT_IN or report[1] < 3:
        return None
    end = min(len(report), 1 + report[1])
    return report[2], report[3], report[4:end]


def set_succeeded(body: bytes) -> bool:
    return len(body) == 1 and body[0] == 0


def device_type_from_info(body: bytes) -> int | None:
    return body[0] if body else None


INFO_BATTERY = 9
INFO_BATTERY_CHARGING = 0xFF


def battery_from_info(body: bytes) -> tuple[int | None, bool]:
    if len(body) <= INFO_BATTERY:
        return None, False
    value = body[INFO_BATTERY]
    if value == INFO_BATTERY_CHARGING:
        return None, True
    return (value if value <= 100 else None), False


# --- payload layouts ---------------------------------------------------------

VIB_LEFT, VIB_RIGHT = 0, 1
VIB_LEN = 6

KEY_SOURCE, KEY_TURBO_TIMES, KEY_TYPE, KEY_COUNT, KEY_CODES = 6, 9, 10, 11, 12
KEY_LEN = 16
KEY_TYPE_VACANT, KEY_TYPE_GAMEPAD = 0, 1

P_DZ_BEGIN, P_ADZ_BEGIN, P_CURVE_X, P_DZ_END, P_ADZ_END = 0, 1, (2, 4, 6), 8, 9

TRIG_POINTS = 4
TRIG_LEN = 16
STICK_POINTS = 9
STICK_LEN = 21
STICKMAP_LEN = 12

LIGHT_BRIGHTNESS, LIGHT_SPEED, LIGHT_MODE = 0, 1, 2
LIGHT_LEN = 3
LIGHT_COLOR_LEN = 13  # zone id + 4 HSV triplets
LIGHT_SLOTS = 4

FACTORY_POINTS = {
    STICK_POINTS: (5, 0, 20, 16, 53, 50, 85, 84, 100, 100),
    TRIG_POINTS: (5, 0, 19, 16, 50, 50, 81, 84, 95, 100),
}
FACTORY_SHAPE_TOLERANCE = 0.05

REMAP_SOURCES = (
    ("A", 0x01), ("B", 0x00), ("X", 0x03), ("Y", 0x02),
    ("LB", 0x04), ("LT", 0x05), ("LS", 0x06),
    ("RB", 0x07), ("RT", 0x08), ("RS", 0x09),
    ("Dpad Up", 0x0E), ("Dpad Down", 0x0F),
    ("Dpad Left", 0x0C), ("Dpad Right", 0x0D),
    ("L4", 0x24), ("R4", 0x25),
    ("View", 0x0A), ("Menu", 0x0B), ("Capture", 0x2D),
)
REMAP_TARGETS = tuple((n, c) for n, c in REMAP_SOURCES if n not in ("L4", "R4"))

LIGHT_ZONES = (0x00, 0x04, 0x05, 0x06)


def _round_half_up(x: float) -> int:
    return int(x + 0.5)


def _rescaled(x: int, dz_from: int, dz_to: int, end: int) -> int:
    return _round_half_up(dz_to + (x - dz_from) * (end - dz_to) / (end - dz_from))


def has_factory_shape(data: bytes, points_at: int) -> bool:
    ref = FACTORY_POINTS.get(points_at)
    if ref is None:
        return False
    pts = data[points_at : points_at + 10]
    if any(pts[i] != ref[i] for i in (P_ADZ_BEGIN, 3, 5, 7, P_DZ_END, P_ADZ_END)):
        return False
    dz, end = pts[P_DZ_BEGIN], pts[P_DZ_END]
    rdz = ref[P_DZ_BEGIN]
    if dz >= end:
        return False
    return all(
        abs(
            (pts[ix] - dz) / (end - dz) - (ref[ix] - rdz) / (end - rdz)
        )
        <= FACTORY_SHAPE_TOLERANCE
        for ix in P_CURVE_X
    )


def with_begin_deadzone(data: bytes, points_at: int, new_dz: int) -> bytes:
    out = bytearray(data)
    p = points_at
    old, end = out[p + P_DZ_BEGIN], out[p + P_DZ_END]
    if not 0 <= new_dz < end or old >= end:
        raise ValueError(f"deadzone {new_dz} must be below the end ({end})")
    if has_factory_shape(data, p):
        ref = FACTORY_POINTS[p]
        dz_from = ref[P_DZ_BEGIN]
        src_x = {ix: ref[ix] for ix in P_CURVE_X}
    else:
        dz_from = old
        src_x = {ix: data[p + ix] for ix in P_CURVE_X}
    out[p + P_DZ_BEGIN] = new_dz
    for ix in P_CURVE_X:
        out[p + ix] = _rescaled(src_x[ix], dz_from, new_dz, end)
    return bytes(out)


def with_key_target(data: bytes, target: int) -> bytes:
    out = bytearray(data)
    own = out[KEY_SOURCE]
    out[KEY_TYPE] = KEY_TYPE_GAMEPAD
    out[KEY_COUNT] = 1
    if target == own and out[KEY_TURBO_MODE] == KEY_TURBO_OFF:
        out[KEY_TURBO_TIMES] = 0
    else:
        out[KEY_TURBO_TIMES] = max(out[KEY_TURBO_TIMES], 1)
    out[KEY_CODES : KEY_CODES + 4] = bytes((target, 0, 0, 0))
    return bytes(out)


KEY_TURBO_MODE = 8
KEY_TURBO_OFF = 0


def decode_remap(data: bytes) -> int:
    """Target key code, -1 for default/self, or REMAP_FOREIGN for unsupported."""
    own = data[KEY_SOURCE]
    if data[KEY_TYPE] != KEY_TYPE_GAMEPAD or data[KEY_COUNT] != 1:
        return REMAP_FOREIGN
    target = data[KEY_CODES]
    if target == own:
        return -1
    return target if target in dict(REMAP_TARGETS).values() else REMAP_FOREIGN


REMAP_FOREIGN = 0x100


def with_vibration(data: bytes, left: int | None = None, right: int | None = None) -> bytes:
    out = bytearray(data)
    if left is not None:
        if not 0 <= left <= 100:
            raise PadError(f"vibration {left} is not a percentage")
        out[VIB_LEFT] = left
    if right is not None:
        if not 0 <= right <= 100:
            raise PadError(f"vibration {right} is not a percentage")
        out[VIB_RIGHT] = right
    return bytes(out)


def with_light_param(data: bytes, brightness=None, speed=None, mode=None) -> bytes:
    out = bytearray(data)
    for idx, val, name in (
        (LIGHT_BRIGHTNESS, brightness, "brightness"),
        (LIGHT_SPEED, speed, "speed"),
        (LIGHT_MODE, mode, "mode"),
    ):
        if val is not None:
            if not 0 <= val <= 0xFF:
                raise PadError(f"light {name} out of range")
            out[idx] = val
    return bytes(out)


@dataclass(frozen=True)
class HSV:
    h: int  # 0..255 (0..360 degrees scaled)
    s: int  # 0..100
    v: int  # 0..100


def parse_light_color(data: bytes) -> list[HSV]:
    if len(data) < LIGHT_COLOR_LEN:
        raise PadError("short light colour block")
    out = []
    for slot in range(LIGHT_SLOTS):
        o = 1 + slot * 3
        out.append(HSV(data[o], data[o + 1], data[o + 2]))
    return out


def with_light_color(data: bytes, slot: int, hsv: HSV) -> bytes:
    if not 0 <= slot < LIGHT_SLOTS:
        raise PadError("light slot out of range")
    if not (0 <= hsv.h <= 255 and 0 <= hsv.s <= 100 and 0 <= hsv.v <= 100):
        raise PadError("colour out of range")
    out = bytearray(data)
    o = 1 + slot * 3
    out[o : o + 3] = bytes((hsv.h, hsv.s, hsv.v))
    return bytes(out)


# --- block definitions -------------------------------------------------------


@dataclass(frozen=True)
class Block:
    kind: str
    args: tuple[int, ...]
    restorable: bool
    id_at: tuple[tuple[int, int], ...] = ()

    @property
    def key(self) -> str:
        return self.kind + "".join(f"/{a:02x}" for a in self.args)

    @property
    def get_name(self) -> str:
        return "get_" + self.kind

    @property
    def set_name(self) -> str:
        return "set_" + self.kind


KEY_IDS = tuple(range(0x00, 0x2E))


def all_blocks() -> list[Block]:
    out: list[Block] = []
    out += [Block("key_mapping", (0, k), True, ((KEY_SOURCE, k),)) for k in KEY_IDS]
    for s in (0, 1):
        out.append(Block("stick_mapping", (s,), True, ((0, s),)))
        out.append(Block("stick_curve", (s, 0), True, ((0, s),)))
    out += [Block("trigger_param", (t,), True, ((0, t),)) for t in (0, 1)]
    out.append(Block("vibrate_param", (), True))
    out.append(Block("light_param", (), True))
    out += [Block("light_color", (z,), True, ((0, z),)) for z in LIGHT_ZONES]
    # Read-only blocks (their set layouts are not confirmed).
    out.append(Block("dpad_param", (), False))
    out.append(Block("motion_curve", (0,), False))
    out.append(Block("motion_mapping", (), False))
    return out


BLOCKS = {b.key: b for b in all_blocks()}


def encode_set_payload(group: int, op: int, data: bytes) -> bytes:
    """Requests for blocks whose set payload is the get data, except set_vibrate_param."""
    return encode_request(group, op, data)

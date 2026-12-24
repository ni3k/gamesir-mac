"""GameSir 0x0F register protocol (Cyclone 2, G7 Pro 8K, K2, Tegenaria Lite, …).

The protocol is shared by several GameSir families over the vendor HID
collection on usage page ``0xFFF0``.  Commands are 64-byte HID reports that
start with ``0x0F``; replies arrive as ``0x10`` and live input as ``0x12``
while a heartbeat (``0F F2 00``) is being sent.

Reference: MIT-licensed gamesir-hid research (docs/protocolo.md).  This module
only encodes/decodes the wire format; no vendor code is included.
"""

from __future__ import annotations

from typing import Any

OUTPUT_REPORT_ID = 0x0F
RESPONSE_REPORT_ID = 0x10
STATE_REPORT_ID = 0x12
PACKET_SIZE = 64
CHUNK_SIZE = 58

CMD_WRITE_PROFILE = 0x03
CMD_READ_PROFILE = 0x04
CMD_ACK = 0x06
CMD_SWITCH_PROFILE = 0x07
CMD_FW_VERSION = 0x09
CMD_CURRENT_PROFILE = 0x0B
CMD_LIGHT_STATUS = 0x0D
CMD_VIBRATE = 0x20
CMD_HEARTBEAT = 0xF2

VIBRATE_MAGIC = (0x66, 0x55)


def packet(cmd: int, *args: int) -> bytes:
    body = [OUTPUT_REPORT_ID, int(cmd), *(int(a) & 0xFF for a in args)]
    if len(body) > PACKET_SIZE:
        raise ValueError(f"packet has {len(body)} bytes (max {PACKET_SIZE})")
    return bytes(body).ljust(PACKET_SIZE, b"\x00")


def heartbeat(test_mode: bool = False) -> bytes:
    return packet(CMD_HEARTBEAT, 1 if test_mode else 0)


def read_fw_version() -> bytes:
    return packet(CMD_FW_VERSION)


def read_current_profile() -> bytes:
    return packet(CMD_CURRENT_PROFILE)


def read_profile(profile: int, offset: int, length: int) -> bytes:
    return packet(CMD_READ_PROFILE, profile, (offset >> 8) & 0xFF, offset & 0xFF, length)


def write_profile(profile: int, offset: int, data: bytes) -> bytes:
    return packet(
        CMD_WRITE_PROFILE,
        profile,
        (offset >> 8) & 0xFF,
        offset & 0xFF,
        len(data),
        *data,
    )


def vibrate(left: int, right: int) -> bytes:
    return packet(CMD_VIBRATE, *VIBRATE_MAGIC, max(0, min(255, int(left))), max(0, min(255, int(right))))


def light_status(playing: bool, frame: int = 0) -> bytes:
    return packet(CMD_LIGHT_STATUS, 1 if playing else 0, frame)


def _version_segment(raw: bytes, start: int) -> str:
    # Firmware strings are UTF-16LE text.  The first character is a format
    # prefix (e.g. "0346" -> "3.4.6"), matching GameSir's app.
    try:
        seg = raw[start:start + 8]
        text = seg.decode("utf-16le", "ignore").strip("\x00 ")
    except Exception:
        return ""
    digits = "".join(ch for ch in text if ch.isdigit())
    if not digits:
        return ""
    if len(digits) == 4 and digits.startswith("0"):
        digits = digits[1:]
    return ".".join(digits)


def parse_fw_version(raw: bytes) -> dict[str, Any]:
    r = bytes(raw)
    return {
        "firmware": _version_segment(r, 2),
        "dongle": _version_segment(r, 10),
        "raw": r,
    }


def parse_read_reply(raw: bytes, *, profile: int | None = None, offset: int | None = None) -> bytes:
    r = bytes(raw)
    if len(r) < 6 or r[0] != RESPONSE_REPORT_ID or r[1] != 0x05:
        raise ValueError(f"not a register read reply: {r[:8].hex()}")
    if profile is not None and r[2] != profile:
        raise ValueError(f"read reply for profile {r[2]}, expected {profile}")
    reply_offset = (r[3] << 8) | r[4]
    if offset is not None and reply_offset != offset:
        raise ValueError(f"read reply at offset 0x{reply_offset:04x}, expected 0x{offset:04x}")
    length = r[5]
    if len(r) < 6 + length:
        raise ValueError("short register read reply")
    return r[6:6 + length]


def _axis(raw: int) -> int:
    v = (int(raw) - 128) / 127.0
    v = max(-1.0, min(1.0, v))
    return int(round(v * 32767))


_HAT = {
    0: {"up": True},
    1: {"up": True, "right": True},
    2: {"right": True},
    3: {"down": True, "right": True},
    4: {"down": True},
    5: {"down": True, "left": True},
    6: {"left": True},
    7: {"up": True, "left": True},
}


def parse_state(raw: bytes) -> dict[str, Any] | None:
    """Decode a 0x12 state report (Cyclone 2 family layout)."""
    r = bytes(raw)
    if len(r) < 10 or r[0] != STATE_REPORT_ID:
        return None
    p = r
    hat = p[5] & 0x0F
    d = _HAT.get(hat, {})
    b5 = p[5]
    b6 = p[6]
    b7 = p[7]
    lt = p[8] if len(p) > 8 else 0
    rt = p[9] if len(p) > 9 else 0
    # Physical buttons live at bytes 54..62; extra back buttons/M at byte 60.
    phys = p[54:63] if len(p) >= 63 else b""
    extra = p[60] if len(p) > 60 else 0
    buttons = {
        "A": bool(b5 & 0x20),
        "B": bool(b5 & 0x40),
        "X": bool(b5 & 0x10),
        "Y": bool(b5 & 0x80),
        "LB": bool(b6 & 0x01),
        "RB": bool(b6 & 0x02),
        "LT": bool(b6 & 0x04) or lt > 128,
        "RT": bool(b6 & 0x08) or rt > 128,
        "View": bool(b6 & 0x10),
        "Menu": bool(b6 & 0x20),
        "L3": bool(b6 & 0x40),
        "R3": bool(b6 & 0x80),
        "Home": bool(b7 & 0x01),
        "Capture": bool(b7 & 0x02),
        "L4": bool(extra & 0x08),
        "R4": bool(extra & 0x10),
        "M": bool(extra & 0x20),
    }
    return {
        "buttons": buttons,
        "dpad": {
            "up": bool(d.get("up")),
            "down": bool(d.get("down")),
            "left": bool(d.get("left")),
            "right": bool(d.get("right")),
        },
        "sticks": {
            "left": {"x": _axis(p[1]), "y": -_axis(p[2])},
            "right": {"x": _axis(p[3]), "y": -_axis(p[4])},
        },
        "triggers": {"LT": int(lt), "RT": int(rt)},
        "firmware": None,
        "valid_checksum": True,
        "source": "gamesir-register",
        "battery": int(p[36]) if len(p) > 36 and p[36] <= 100 else None,
        "charging": bool(p[35]) if len(p) > 35 else False,
        "physical": bool(phys),
    }


def state_battery(raw: bytes | None) -> tuple[int | None, bool]:
    if not raw or len(raw) <= 36 or raw[0] != STATE_REPORT_ID:
        return None, False
    level = int(raw[36])
    if level > 100:
        level = None
    return level, bool(raw[35])

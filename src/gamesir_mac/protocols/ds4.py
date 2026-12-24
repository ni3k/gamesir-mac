"""DualShock 4 input report parser (used by GameSir pads in DS4/Bluetooth mode).

Supports USB/minimal report 0x01 and the full Bluetooth report 0x11.
Output uses the same normalized shape as the Nova 2 Lite live state so the
test-controls UI can display both.
"""

from __future__ import annotations

from typing import Any

DS4_VID = 0x054C
DS4_PIDS = (0x05C4, 0x09CC)


def _scale_stick(raw: int) -> int:
    # 128 is centre, 0 left/up, 255 right/down (before Y inversion).
    v = (raw - 128) / 127.0
    v = max(-1.0, min(1.0, v))
    return int(round(v * 32767))


def parse_report(report: bytes | bytearray | list[int]) -> dict[str, Any] | None:
    r = bytes(report)
    if len(r) < 10:
        return None
    if r[0] == 0x01:
        base = 1
    elif r[0] == 0x11:
        if len(r) < 12:
            return None
        base = 3  # report id + 0xC0 flags + 0x00
    else:
        return None
    if len(r) < base + 9:
        return None

    lx, ly, rx, ry = r[base], r[base + 1], r[base + 2], r[base + 3]
    b1, b2, b3 = r[base + 4], r[base + 5], r[base + 6]
    l2, r2 = r[base + 7], r[base + 8]
    hat = b1 & 0x0F
    face = b1 >> 4

    return {
        "buttons": {
            "A": bool(face & 0x2),   # cross
            "B": bool(face & 0x4),   # circle
            "X": bool(face & 0x1),   # square
            "Y": bool(face & 0x8),   # triangle
            "LB": bool(b2 & 0x01),
            "RB": bool(b2 & 0x02),
            "LT": bool(b2 & 0x04) or l2 > 128,
            "RT": bool(b2 & 0x08) or r2 > 128,
            "View": bool(b2 & 0x10),   # Share
            "Menu": bool(b2 & 0x20),   # Options
            "L3": bool(b2 & 0x40),
            "R3": bool(b2 & 0x80),
            "Home": bool(b3 & 0x01),   # PS
            "Touchpad": bool(b3 & 0x02),
        },
        "dpad": {
            "up": hat in (7, 0, 1),
            "right": 1 <= hat <= 3,
            "down": 3 <= hat <= 5,
            "left": 5 <= hat <= 7,
        },
        "sticks": {
            # UI expects positive Y = up, so invert the raw Y axes.
            "left": {"x": _scale_stick(lx), "y": -_scale_stick(ly)},
            "right": {"x": _scale_stick(rx), "y": -_scale_stick(ry)},
        },
        "triggers": {"LT": l2, "RT": r2},
        "firmware": None,
        "valid_checksum": True,
        "source": "ds4",
    }

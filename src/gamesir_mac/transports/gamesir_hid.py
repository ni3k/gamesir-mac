"""GameSir Bluetooth HID input monitor (Android mode live test).

Once the BLE GCM settings connection is open, macOS also exposes the pad's
HID gamepad collections (VID 0x3537 PID 0x100F, usage page 1).  This module
reads their input reports using the GameSir "simple" report layout documented
by SDL's hidapi driver:

    report id 0x02 or 0x07, then payload:
      [0..3]  left X, left Y, right X, right Y (0..255, 0x80 centre)
      [4]     D-pad hat (low nibble) + M 0x10, L4 0x40, R4 0x80
      [5]     A 0x01 B 0x02 C 0x04 X 0x08 Y 0x10 Z 0x20 LB 0x40 RB 0x80
      [6]     LT 0x01 RT 0x02 View 0x04 Menu 0x08 Home 0x10 L3 0x20 R3 0x40 Capture 0x80
      [7]     right trigger analog (SDL offset 7)
      [8]     left trigger analog  (SDL offset 8)

Unrecognised reports are logged as hex so a debug log can reveal another
layout.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .. import debuglog
from . import hid_usb

log = logging.getLogger("gamesir_mac.gamesir_hid")

HAT = {
    0: {"up": True},
    1: {"up": True, "right": True},
    2: {"right": True},
    3: {"down": True, "right": True},
    4: {"down": True},
    5: {"down": True, "left": True},
    6: {"left": True},
    7: {"up": True, "left": True},
}


def _axis(raw: int) -> int:
    if raw == 0x80:
        return 0
    v = (raw - 0x80) / 127.0
    v = max(-1.0, min(1.0, v))
    return int(round(v * 32767))


def parse_simple_report(report: bytes | bytearray | list[int]) -> dict[str, Any] | None:
    r = bytes(report)
    if len(r) < 10 or r[0] not in (0x02, 0x07):
        return None
    p = r[1:]
    b1 = p[4]
    hat = b1 & 0x0F
    d = HAT.get(hat, {})
    sticks = {
        "left": {"x": _axis(p[0]), "y": -_axis(p[1])},
        "right": {"x": _axis(p[2]), "y": -_axis(p[3])},
    }
    lt_analog = p[8]
    rt_analog = p[7]
    b2 = p[5]
    b3 = p[6]
    return {
        "buttons": {
            "A": bool(b2 & 0x01),
            "B": bool(b2 & 0x02),
            "X": bool(b2 & 0x08),
            "Y": bool(b2 & 0x10),
            "LB": bool(b2 & 0x40),
            "RB": bool(b2 & 0x80),
            "LT": bool(b3 & 0x01) or lt_analog > 128,
            "RT": bool(b3 & 0x02) or rt_analog > 128,
            "View": bool(b3 & 0x04),
            "Menu": bool(b3 & 0x08),
            "Home": bool(b3 & 0x10),
            "L3": bool(b3 & 0x20),
            "R3": bool(b3 & 0x40),
            "Capture": bool(b3 & 0x80),
            "M": bool(b1 & 0x10),
            "L4": bool(b1 & 0x40),
            "R4": bool(b1 & 0x80),
        },
        "dpad": {
            "up": bool(d.get("up")),
            "down": bool(d.get("down")),
            "left": bool(d.get("left")),
            "right": bool(d.get("right")),
        },
        "sticks": sticks,
        "triggers": {"LT": int(lt_analog), "RT": int(rt_analog)},
        "firmware": None,
        "valid_checksum": True,
        "source": "gamesir-hid",
    }


class GameSirHidMonitor:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._dev: Any = None
        self._path: str | None = None
        self.name: str | None = None
        self._latest: dict[str, Any] | None = None
        self._last_try = 0.0
        self._raw_logs = 0
        self._logged_error: str | None = None
        self.error: str | None = None

    def _close_locked(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            except Exception:
                pass
        self._dev = None
        self._path = None

    def _open_locked(self) -> None:
        now = time.monotonic()
        if now - self._last_try < 1.0:
            return
        self._last_try = now
        try:
            entries = [
                d
                for d in hid_usb.enumerate_hid(0x3537, 0)
                if int(d.get("product_id", 0)) == 0x100F and d.get("usage_page") == 1
            ]
        except Exception as exc:
            self.error = f"USB HID enumerate failed: {exc}"
            return
        if not entries:
            self.error = "GameSir Android-mode HID input collection not found"
            return
        entries.sort(key=lambda d: (d.get("path_str", "")))
        log.debug(
            "GameSir HID candidates: %s",
            [
                (e.get("path_str"), e.get("usage_page"), e.get("usage"))
                for e in entries
            ],
        )
        errors = []
        for entry in entries:
            dev = None
            try:
                hid = hid_usb._hid()
                dev = hid.device()
                raw_path = entry.get("path")
                path_bytes = raw_path if isinstance(raw_path, bytes) else str(raw_path).encode()
                try:
                    dev.open_path(path_bytes)
                except Exception as first_exc:
                    # A stale path can fail after the BLE link reconnects.  Try
                    # opening by VID/PID as a fallback before giving up.
                    log.debug(
                        "GameSir HID open_path failed for %s: %s; trying VID/PID",
                        entry.get("path_str"),
                        first_exc,
                    )
                    try:
                        dev.close()
                    except Exception:
                        pass
                    dev = hid.device()
                    try:
                        dev.open(0x3537, 0x100F)
                    except Exception:
                        if dev is not None:
                            try:
                                dev.close()
                            except Exception:
                                pass
                        raise first_exc
                try:
                    desc = bytes(dev.get_report_descriptor())
                    log.debug("GameSir HID descriptor (%s): %s", entry.get("path_str"), debuglog.frame_hex(desc, limit=256))
                except Exception:
                    pass
                try:
                    dev.set_nonblocking(1)
                except Exception:
                    pass
                self._dev = dev
                self._path = entry.get("path_str")
                self.name = " ".join(
                    x for x in (entry.get("manufacturer_string"), entry.get("product_string")) if x
                ) or "GameSir Android-mode controller"
                self.error = None
                self._logged_error = None
                self._raw_logs = 0
                log.info("GameSir HID input opened: %s (%s)", self.name, self._path)
                return
            except Exception as exc:
                errors.append(f"{entry.get('path_str')}: {exc}")
                log.debug("GameSir HID open failed for %s: %s", entry.get("path_str"), exc)
                if dev is not None:
                    try:
                        dev.close()
                    except Exception:
                        pass
        self.error = "Could not open GameSir HID input: " + "; ".join(errors[:2])
        if self.error != self._logged_error:
            self._logged_error = self.error
            log.warning("GameSir HID input unavailable: %s", self.error)

    def poll(self) -> dict[str, Any] | None:
        with self._lock:
            if self._dev is None:
                self._open_locked()
            if self._dev is None:
                return None
            try:
                for _ in range(32):
                    data = self._dev.read(128)
                    if not data:
                        break
                    parsed = parse_simple_report(data)
                    if parsed is not None:
                        self._latest = parsed
                        self._parsed_logs = getattr(self, "_parsed_logs", 0) + 1
                        if self._parsed_logs <= 4:
                            log.debug("GameSir HID report #%d: %s", self._parsed_logs, debuglog.frame_hex(data))
                    else:
                        self._raw_logs += 1
                        if self._raw_logs <= 8:
                            log.debug("GameSir HID report (unparsed) #%d: %s", self._raw_logs, debuglog.frame_hex(data))
            except Exception as exc:
                log.warning("GameSir HID read failed: %s", exc)
                self._close_locked()
                self.error = f"GameSir HID input disconnected: {exc}"
                return None
            return self._latest

    def close(self) -> None:
        with self._lock:
            self._close_locked()
            self._latest = None
            self._logged_error = None

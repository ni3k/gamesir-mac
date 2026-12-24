"""DualShock 4-compatible HID input monitor (for input-only Bluetooth pads)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from ..protocols import ds4
from . import hid_usb

log = logging.getLogger("gamesir_mac.ds4")


class Ds4InputMonitor:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._dev: Any = None
        self._path: str | None = None
        self.name: str | None = None
        self._latest: dict[str, Any] | None = None
        self._last_report = 0.0
        self._last_try = 0.0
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
                for d in hid_usb.enumerate_hid(ds4.DS4_VID, 0)
                if int(d.get("product_id", 0)) in ds4.DS4_PIDS
                and (d.get("usage_page") in (1, None, 0))
            ]
        except Exception as exc:
            self.error = f"USB HID enumerate failed: {exc}"
            return
        if not entries:
            self.error = "No DualShock 4 compatible HID controller found"
            return
        # Prefer the primary gamepad collection (usage page 1).
        entries.sort(key=lambda d: (0 if d.get("usage_page") == 1 else 1, d.get("path_str", "")))
        for entry in entries:
            dev = None
            try:
                dev = hid_usb._hid().device()
                raw_path = entry.get("path")
                dev.open_path(raw_path if isinstance(raw_path, bytes) else str(raw_path).encode())
                try:
                    dev.set_nonblocking(1)
                except Exception:
                    pass
                self._dev = dev
                self._path = entry.get("path_str")
                self.name = " ".join(
                    x for x in (entry.get("manufacturer_string"), entry.get("product_string")) if x
                ) or "DualShock 4 compatible controller"
                self.error = None
                self._last_report = time.monotonic()
                log.info("DS4 input monitor opened %s (%s)", self.name, self._path)
                return
            except Exception as exc:
                if dev is not None:
                    try:
                        dev.close()
                    except Exception:
                        pass
                self.error = f"Could not open DualShock HID input: {exc}"
        log.debug("DS4 monitor could not open any device: %s", self.error)

    def poll(self) -> dict[str, Any] | None:
        with self._lock:
            if self._dev is None:
                self._open_locked()
            if self._dev is None:
                return None
            got = False
            try:
                for _ in range(32):
                    data = self._dev.read(128)
                    if not data:
                        break
                    parsed = ds4.parse_report(data)
                    if parsed is not None:
                        self._latest = parsed
                        self._last_report = time.monotonic()
                        got = True
            except Exception as exc:
                log.warning("DS4 input read failed: %s", exc)
                self._close_locked()
                self.error = f"Input device disconnected: {exc}"
                return None
            if self._latest is not None and not got:
                # If the device goes quiet for a long time, try reopening.
                if time.monotonic() - self._last_report > 10.0:
                    self._close_locked()
                    self._latest = None
                    self.error = "No input reports received from controller"
                    return None
            return self._latest

    def close(self) -> None:
        with self._lock:
            self._close_locked()
            self._latest = None

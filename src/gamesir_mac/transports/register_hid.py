"""HID transport for GameSir's 0x0F register protocol (experimental)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .. import debuglog
from ..protocols import register as reg
from . import hid_usb

log = logging.getLogger("gamesir_mac.register_hid")


class RegisterHidTransport:
    """Request/reply + live 0x12 state over the 0xFFF0 vendor collection."""

    REPORT_SIZE = reg.PACKET_SIZE
    READ_TIMEOUT = 0.25
    RETRIES = 3

    def __init__(self, dev: Any):
        self.dev = dev
        self._lock = threading.RLock()
        self.closed = False
        self.last_state: bytes | None = None
        self._last_heartbeat = 0.0

    @classmethod
    def open(cls, path: Any) -> "RegisterHidTransport":
        hid = hid_usb._hid()
        dev = hid.device()
        try:
            dev.open_path(path if isinstance(path, bytes) else str(path).encode())
        except Exception as exc:
            log.warning("Register HID open failed for %r: %s", hid_usb._path_str(path), exc)
            raise hid_usb.HidError(f"Could not open GameSir register HID channel: {exc}") from exc
        log.debug("Register HID channel opened: %r", hid_usb._path_str(path))
        try:
            dev.set_nonblocking(1)
        except Exception:
            pass
        return cls(dev)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self.dev.close()
            except Exception:
                pass

    def _read_report(self) -> bytes | None:
        try:
            data = self.dev.read(self.REPORT_SIZE + 1)
        except Exception:
            return None
        if not data:
            return None
        r = bytes(data)
        if len(r) > self.REPORT_SIZE and r[0] == 0x00 and r[1] in (
            reg.OUTPUT_REPORT_ID, reg.RESPONSE_REPORT_ID, reg.STATE_REPORT_ID,
        ):
            r = r[1:]
        if r and r[0] not in (reg.OUTPUT_REPORT_ID, reg.RESPONSE_REPORT_ID, reg.STATE_REPORT_ID):
            if len(r) > 1 and r[1] in (reg.RESPONSE_REPORT_ID, reg.STATE_REPORT_ID):
                r = r[1:]
        return r

    def _write_report(self, frame: bytes) -> None:
        frame = bytes(frame)
        if len(frame) != self.REPORT_SIZE:
            raise hid_usb.HidError(f"register packet must be {self.REPORT_SIZE} bytes")
        try:
            written = self.dev.write(frame)
        except Exception as exc:
            raise hid_usb.HidError(f"HID write failed: {exc}") from exc
        if written is not None and written < 0:
            raise hid_usb.HidError("HID write was rejected")

    def _drain(self) -> None:
        while True:
            report = self._read_report()
            if not report:
                return
            if report[0] == reg.STATE_REPORT_ID:
                self.last_state = report
            elif report[0] == reg.RESPONSE_REPORT_ID:
                log.debug("<- register notify %s", debuglog.frame_hex(report[:16]))

    def _write_command(self, frame: bytes) -> None:
        log.debug("-> register %s", debuglog.frame_hex(frame[:24]))
        self._write_report(frame)

    def _request(self, frame: bytes, expect_cmd: int) -> bytes:
        with self._lock:
            for attempt in range(self.RETRIES):
                self._drain()
                self._write_command(frame)
                deadline = time.monotonic() + self.READ_TIMEOUT
                while time.monotonic() < deadline:
                    report = self._read_report()
                    if not report:
                        time.sleep(0.002)
                        continue
                    if report[0] == reg.STATE_REPORT_ID:
                        self.last_state = report
                        continue
                    if report[0] != reg.RESPONSE_REPORT_ID:
                        continue
                    cmd = report[1]
                    if cmd in (0x0E, 0x0F):
                        log.debug("<- register notify %s", debuglog.frame_hex(report[:16]))
                        continue
                    if cmd == reg.CMD_ACK:
                        if len(report) > 2 and report[2] == 1:
                            log.debug("register busy ack, retrying")
                            break
                        log.debug("<- register ack %s", debuglog.frame_hex(report[:8]))
                        return report
                    if cmd == expect_cmd:
                        log.debug("<- register %s", debuglog.frame_hex(report[:24]))
                        return report
                    log.debug("<- register ignored cmd %#x %s", cmd, debuglog.frame_hex(report[:16]))
                if attempt + 1 == self.RETRIES:
                    break
            log.warning("Register timeout waiting for cmd %#x", expect_cmd)
            raise hid_usb.HidError(f"No reply to register command (expected {expect_cmd:#04x})")

    def read_fw_version(self) -> dict[str, Any]:
        reply = self._request(reg.read_fw_version(), 0x0A)
        return reg.parse_fw_version(reply)

    def read_current_profile(self) -> int:
        reply = self._request(reg.read_current_profile(), 0x0C)
        return int(reply[2]) if len(reply) > 2 else 0

    def read_profile(self, profile: int, offset: int = 0, length: int = 1) -> bytes:
        out = bytearray()
        pos = offset
        remaining = int(length)
        while remaining > 0:
            size = min(reg.CHUNK_SIZE, remaining)
            reply = self._request(reg.read_profile(profile, pos, size), 0x05)
            try:
                data = reg.parse_read_reply(reply, profile=profile, offset=pos)
            except ValueError as exc:
                raise hid_usb.HidError(str(exc)) from exc
            out.extend(data)
            pos += len(data)
            remaining -= len(data)
            if not data:
                break
        return bytes(out)

    def write_profile(self, profile: int, offset: int, data: bytes) -> None:
        data = bytes(data)
        pos = offset
        index = 0
        while index < len(data):
            chunk = data[index:index + reg.CHUNK_SIZE]
            reply = self._request(reg.write_profile(profile, pos, chunk), reg.CMD_ACK)
            if len(reply) < 3 or reply[2] != 0:
                raise hid_usb.HidError("Controller rejected register write")
            pos += len(chunk)
            index += len(chunk)

    def vibrate(self, left: int, right: int) -> None:
        with self._lock:
            self._write_command(reg.vibrate(left, right))

    def send_heartbeat(self, test_mode: bool = False) -> None:
        with self._lock:
            self._write_command(reg.heartbeat(test_mode))
            self._last_heartbeat = time.monotonic()

    def poll_state(self, timeout: float = 0.06) -> bytes | None:
        with self._lock:
            now = time.monotonic()
            if now - self._last_heartbeat >= 0.7:
                try:
                    self._write_command(reg.heartbeat(False))
                    self._last_heartbeat = now
                except Exception:
                    pass
            deadline = time.monotonic() + max(0.0, timeout)
            while time.monotonic() < deadline:
                report = self._read_report()
                if not report:
                    break
                if report[0] == reg.STATE_REPORT_ID:
                    self.last_state = report
                elif report[0] == reg.RESPONSE_REPORT_ID:
                    log.debug("<- register notify %s", debuglog.frame_hex(report[:16]))
            return self.last_state

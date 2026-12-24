"""USB HID transports for GameSir controllers, using the ``hidapi`` package.

``hidapi`` is available on macOS as a prebuilt wheel (``pip install hidapi``)
and needs no kernel driver, root or kext for GameSir's vendor HID collections.
On Linux it uses hidraw.  This module keeps all hidapi specifics in one place
so the protocol code can be tested without hardware.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from .. import debuglog
from ..protocols import gcm, supernova as sn

log = logging.getLogger("gamesir_mac.hid")

VID = 0x3537


class HidError(RuntimeError):
    pass


def hidapi_installed() -> bool:
    import importlib.util

    return importlib.util.find_spec("hid") is not None


def _hid():
    try:
        import hid  # type: ignore
    except ImportError as exc:
        raise HidError(
            "USB support needs the hidapi package. Install it with: "
            "python3 -m pip install hidapi"
        ) from exc
    return hid


def _path_str(path: Any) -> str:
    if isinstance(path, bytes):
        try:
            return path.decode("utf-8", "replace")
        except Exception:
            return repr(path)
    return str(path)


def enumerate_hid(vid: int = 0, pid: int = 0) -> list[dict[str, Any]]:
    """Enumerate HID devices; returns [] when hidapi is unavailable."""
    try:
        hid = _hid()
    except HidError:
        return []
    out = []
    try:
        for d in hid.enumerate(vid, pid):
            item = dict(d)
            item["path_str"] = _path_str(item.get("path", ""))
            out.append(item)
    except Exception as exc:
        log.exception("hidapi enumerate(%#x, %#x) failed", vid, pid)
        raise HidError(f"hidapi enumerate failed: {exc}") from exc
    log.debug(
        "enumerate vid=%#x pid=%#x -> %d device(s): %s",
        vid,
        pid,
        len(out),
        [
            (
                f"{int(d.get('vendor_id', 0)):04x}:{int(d.get('product_id', 0)):04x}",
                f"usage_page={d.get('usage_page')}",
                f"if={d.get('interface_number')}",
                d.get("product_string"),
            )
            for d in out
        ],
    )
    return out


def _report_id_path(report: bytes) -> bytes:
    return bytes(report)


class SuperNovaHidLink:
    """Request/reply link over the Super Nova dongle's 0xFFA0 collection."""

    def __init__(self, dev: Any, *, timeout: float = sn.REPLY_TIMEOUT, read_retries: int = sn.READ_RETRIES):
        self.dev = dev
        self.timeout = timeout
        self.read_retries = read_retries
        self._lock = threading.RLock()
        self.closed = False

    @classmethod
    def open(cls, path: Any, **kwargs: Any) -> "SuperNovaHidLink":
        hid = _hid()
        dev = hid.device()
        try:
            dev.open_path(path if isinstance(path, bytes) else path.encode())
        except Exception as exc:
            log.warning("Super Nova HID open failed for %r: %s", _path_str(path), exc)
            raise HidError(f"Could not open Super Nova HID channel: {exc}") from exc
        log.debug("Super Nova HID channel opened: %r", _path_str(path))
        try:
            dev.set_nonblocking(1)
        except Exception:
            pass
        return cls(dev, **kwargs)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self.dev.close()
            except Exception:
                pass

    def _drain(self) -> None:
        while True:
            try:
                data = self.dev.read(64)
            except Exception:
                return
            if not data:
                return

    def _normalize(self, data: bytes) -> bytes:
        data = bytes(data)
        # Some backends omit the report ID in reads for numbered reports.
        if data and data[0] in (sn.REPORT_IN, sn.REPORT_OUT):
            return data
        if len(data) >= 2 and data[1] == sn.REPORT_IN:
            return data[1:]
        return data

    def _read_report(self) -> bytes:
        end = time.monotonic() + self.timeout
        while time.monotonic() < end:
            try:
                data = self.dev.read(64)
            except Exception as exc:
                raise HidError(f"HID read failed: {exc}") from exc
            if data:
                return self._normalize(data)
            time.sleep(0.002)
        raise TimeoutError("no HID report within timeout")

    def _request_once(self, name: str, payload: bytes) -> bytes:
        group, op = sn.COMMANDS[name]
        frame = sn.encode_request(group, op, payload)
        out = frame.ljust(sn.OUT_REPORT_LEN, b"\x00")
        with self._lock:
            self._drain()
            log.debug("-> sn %-24s %s", name, debuglog.frame_hex(frame))
            try:
                written = self.dev.write(out)
            except Exception as exc:
                log.warning("Super Nova HID write failed for %s: %s", name, exc)
                raise HidError(f"HID write failed: {exc}") from exc
            if written is not None and written < 0:
                raise HidError("HID write was rejected")
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                try:
                    report = self._read_report()
                except TimeoutError:
                    break
                reply = sn.decode_reply(report)
                if reply:
                    log.debug(
                        "<- sn %-24s %s",
                        name,
                        debuglog.frame_hex(report[: 1 + min(report[1], len(report) - 1)]),
                    )
                if reply and reply[:2] == (group, op):
                    return reply[2]
            log.warning("Super Nova timeout waiting for %s", name)
            raise TimeoutError(f"no reply to {name} within {self.timeout:.1f}s")

    def request(self, name: str, payload: bytes = b"") -> bytes:
        if name not in sn.COMMANDS:
            raise ValueError(f"unknown command {name}")
        tries = 1 + (self.read_retries if name in sn.READ_ONLY else 0)
        last: Exception | None = None
        for attempt in range(tries):
            try:
                return self._request_once(name, bytes(payload))
            except TimeoutError as exc:
                last = exc
                if attempt + 1 == tries:
                    raise
        raise last or TimeoutError(f"no reply to {name}")


class GcmHidTransport:
    """GCM request/reply + 0xF4 live state over the 0xFF7A HID collection."""

    REPORT_SIZE = 64
    READ_TIMEOUT = 0.2
    READ_ATTEMPTS = 12

    def __init__(self, dev: Any):
        self.dev = dev
        self._lock = threading.RLock()
        self.closed = False
        self.last_state: bytes | None = None

    @classmethod
    def open(cls, path: Any) -> "GcmHidTransport":
        hid = _hid()
        dev = hid.device()
        try:
            dev.open_path(path if isinstance(path, bytes) else path.encode())
        except Exception as exc:
            log.warning("GCM HID open failed for %r: %s", _path_str(path), exc)
            raise HidError(f"Could not open GameSir HID channel: {exc}") from exc
        log.debug("GCM HID channel opened: %r", _path_str(path))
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

    def _read_raw(self) -> bytes | None:
        try:
            data = self.dev.read(self.REPORT_SIZE + 1)
        except Exception:
            return None
        if not data:
            return None
        data = bytes(data)
        # Unnumbered interface: hidapi normally returns exactly the 64 payload
        # bytes.  Strip a leading 0x00 if a backend includes the report ID.
        if len(data) == self.REPORT_SIZE + 1 and data[0] == 0x00:
            data = data[1:]
        return data

    def _write_report(self, payload: bytes) -> None:
        if len(payload) > self.REPORT_SIZE:
            raise HidError(f"report too long ({len(payload)} bytes)")
        data = b"\x00" + payload + bytes(self.REPORT_SIZE - len(payload))
        try:
            res = self.dev.write(data)
        except Exception as exc:
            raise HidError(f"HID write failed: {exc}") from exc
        if res is not None and res < 0:
            raise HidError("HID write was rejected")

    def _absorb(self, report: bytes | None) -> None:
        if report and len(report) >= 1 and report[0] == gcm.STATE_REPORT:
            self.last_state = report
        elif report and len(report) > 1 and report[0] == 0 and report[1] == gcm.STATE_REPORT:
            self.last_state = report[1:]

    def _drain(self) -> None:
        while True:
            report = self._read_raw()
            if not report:
                return
            self._absorb(report)

    def exchange(self, frame: bytes) -> bytes:
        frame = bytes(frame)
        with self._lock:
            log.debug("-> gcm %s", debuglog.frame_hex(frame))
            self._drain()
            self._write_report(frame)
            last = b""
            for _ in range(self.READ_ATTEMPTS):
                deadline = time.monotonic() + self.READ_TIMEOUT
                while time.monotonic() < deadline:
                    report = self._read_raw()
                    if report:
                        break
                    time.sleep(0.002)
                else:
                    continue
                if len(report) >= 1 and report[0] == gcm.STATE_REPORT:
                    self._absorb(report)
                    continue
                if len(report) > 1 and report[0] == 0 and report[1] == gcm.STATE_REPORT:
                    self._absorb(report)
                    continue
                last = report
                if last:
                    trimmed = gcm.trim_report(last)
                    log.debug("<- gcm %s", debuglog.frame_hex(trimmed))
                    return trimmed
            log.warning("GCM timeout waiting for reply to %s (last=%s)", debuglog.frame_hex(frame), debuglog.frame_hex(last))
            raise HidError(f"No reply to command {frame[:1].hex()} (last: {last.hex()})")

    def basic_info(self) -> bytes:
        with self._lock:
            log.debug("-> gcm basic_info 01 01")
            self._drain()
            self._write_report(gcm.basic_info_query())
            for _ in range(self.READ_ATTEMPTS):
                report = self._read_raw()
                if not report:
                    time.sleep(0.01)
                    continue
                if report[0] == gcm.STATE_REPORT:
                    self._absorb(report)
                    continue
                if len(report) > 1 and report[0] == 0 and report[1] == gcm.STATE_REPORT:
                    self._absorb(report)
                    continue
                log.debug("<- gcm basic_info %s", debuglog.frame_hex(report[:24]))
                return report
            log.warning("GCM timeout waiting for basic info")
            raise HidError("No basic-info reply from controller")

    def write_raw(self, payload: bytes) -> None:
        with self._lock:
            log.debug("-> gcm raw %s", debuglog.frame_hex(payload))
            self._write_report(bytes(payload))

    def poll_state(self) -> bytes | None:
        if not self._lock.acquire(timeout=0.02):
            return self.last_state
        try:
            deadline = time.monotonic() + 0.04
            while time.monotonic() < deadline:
                report = self._read_raw()
                if not report:
                    break
                self._absorb(report)
            return self.last_state
        finally:
            self._lock.release()


def _descriptor_has_usage_page_bytes(desc: bytes, page: int) -> bool:
    return page.to_bytes(2, "little") in desc and b"\x06" in desc


def linux_hidraw_find(pid_filter: dict[int, int], page: int = 0xFF7A) -> list[dict[str, Any]]:
    """Fallback finder for Linux when hidapi enumerate lacks usage_page."""
    out = []
    base = Path("/sys/class/hidraw")
    if not base.exists():
        return out
    for node in sorted(base.iterdir()):
        devdir = node / "device"
        try:
            uevent = (devdir / "uevent").read_text()
            desc = (devdir / "report_descriptor").read_bytes()
        except OSError:
            continue
        fields = dict(line.split("=", 1) for line in uevent.splitlines() if "=" in line)
        try:
            _bus, vid, pid = (int(x, 16) for x in fields.get("HID_ID", "").split(":"))
        except ValueError:
            continue
        if vid != VID or pid not in pid_filter:
            continue
        if page and page.to_bytes(2, "little") not in desc:
            continue
        out.append(
            {
                "path": f"/dev/{node.name}".encode(),
                "path_str": f"/dev/{node.name}",
                "vendor_id": vid,
                "product_id": pid,
                "usage_page": page,
                "interface_number": 0,
                "product_string": fields.get("HID_NAME", ""),
                "manufacturer_string": "",
            }
        )
    return out


def find_nova2lite_usb() -> list[dict[str, Any]]:
    """HID entries for Nova 2 Lite's 0xFF7A config collection."""
    pids = {0x100F: "cable", 0x1098: "2.4 GHz dongle"}
    entries = [d for d in enumerate_hid(VID, 0) if d.get("product_id") in pids]
    picked: dict[str, dict[str, Any]] = {}
    for d in entries:
        if d.get("usage_page") == 0xFF7A:
            picked[d["path_str"]] = d
    if not picked and Path("/sys/class/hidraw").exists():
        for d in linux_hidraw_find(pids):
            picked[d["path_str"]] = d
    if not picked:
        # Some hidapi builds omit usage_page on other platforms.  Keep entries
        # whose interface is the vendor one when we have no better signal.
        for d in entries:
            if d.get("usage_page") in (0, None) and d.get("interface_number") in (1, 2):
                picked.setdefault(d["path_str"], d)
    return sorted(picked.values(), key=lambda x: x["path_str"])


def find_register_usb(pids: set[int] | dict[int, str] | None = None) -> list[dict[str, Any]]:
    """HID entries for GameSir's 0x0F register collection on usage page 0xFFF0."""
    wanted = set(pids.keys()) if isinstance(pids, dict) else set(pids or [])
    entries = [
        d
        for d in enumerate_hid(VID, 0)
        if d.get("usage_page") == 0xFFF0
        and (not wanted or int(d.get("product_id", 0)) in wanted)
    ]
    if not entries and Path("/sys/class/hidraw").exists():
        filter_map = {pid: "" for pid in wanted} if wanted else {}
        entries = [
            d
            for d in linux_hidraw_find(filter_map, page=0xFFF0)
            if not wanted or int(d.get("product_id", 0)) in wanted
        ]
    return sorted(entries, key=lambda x: (int(x.get("product_id", 0)), x.get("path_str", "")))


def find_supernova_dongle_usb() -> list[dict[str, Any]]:
    entries = [d for d in enumerate_hid(VID, sn.PID_DONGLE)]
    picked: dict[str, dict[str, Any]] = {}
    for d in entries:
        if d.get("usage_page") in (sn.LIVE_USAGE_PAGE, None, 0):
            picked.setdefault(d["path_str"], d)
    if not picked and Path("/sys/class/hidraw").exists():
        for d in linux_hidraw_find({sn.PID_DONGLE: "dongle"}, page=sn.LIVE_USAGE_PAGE):
            picked[d["path_str"]] = d
    # Prefer the vendor page 0xFFA0 collection when several interfaces are listed.
    ordered = sorted(
        picked.values(),
        key=lambda d: (0 if d.get("usage_page") == sn.LIVE_USAGE_PAGE else 1, d["path_str"]),
    )
    return ordered


def usage_page_report() -> str:
    """Small diagnostic string for the help section."""
    try:
        devs = enumerate_hid(VID, 0)
    except HidError as exc:
        return f"hidapi error: {exc}"
    if not devs:
        return "No GameSir USB HID devices found."
    lines = []
    for d in devs:
        lines.append(
            f"{d.get('vendor_id', 0):04x}:{d.get('product_id', 0):04x} "
            f"usage_page={d.get('usage_page', 0):#06x} if={d.get('interface_number')} "
            f"{d.get('product_string') or ''} {d.get('manufacturer_string') or ''}"
        )
    return "\n".join(lines)

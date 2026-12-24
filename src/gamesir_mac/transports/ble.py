"""Bluetooth LE GCM transport (Nova 2 Lite config channel) using bleak."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any

from .. import debuglog

log = logging.getLogger("gamesir_mac.ble")

SERVICE_UUID = "00008650-0000-1000-8000-00805f9b34fb"
COMMAND_UUID = "0000865f-0000-1000-8000-00805f9b34fb"
DATA_UUID = "00008655-0000-1000-8000-00805f9b34fb"
DFU_SUFFIX = "_DFU"
READ_DELAY = 0.06
READ_ATTEMPTS = 5


class BleError(RuntimeError):
    pass


def _bleak():
    try:
        import bleak  # type: ignore
    except ImportError as exc:
        raise BleError(
            "Bluetooth configuration needs the bleak package. Install it with: "
            "python3 -m pip install bleak"
        ) from exc
    return bleak


def is_gcm_config_name(name: str | None) -> bool:
    if not name:
        return False
    return ("GameSir" in name or "GameSir-" in name or "Nova" in name) and not name.endswith(DFU_SUFFIX) and ("_" in name or "GameSir-" in name)


async def _scan_async(timeout: float) -> list[dict[str, Any]]:
    bleak = _bleak()
    log.info("BLE scan started (timeout %.1fs)", timeout)
    try:
        try:
            found = await bleak.BleakScanner.discover(timeout=timeout, return_adv=True)
        except TypeError:
            found = await bleak.BleakScanner.discover(timeout=timeout)
    except Exception as exc:
        log.exception("Bluetooth scan failed")
        raise BleError(f"Bluetooth scan failed: {exc}") from exc
    out = []
    if isinstance(found, dict):
        iterable = [v[0] if isinstance(v, tuple) else v for v in found.values()]
    else:
        iterable = found
    all_seen = []
    for dev in iterable:
        name = getattr(dev, "name", None)
        addr = getattr(dev, "address", "")
        rssi = getattr(dev, "rssi", None)
        all_seen.append((name, addr, rssi))
        log.debug("BLE scan saw name=%r address=%s rssi=%s", name, addr, rssi)
        if not is_gcm_config_name(name):
            continue
        out.append(
            {
                "address": addr,
                "name": name,
                "rssi": rssi,
                "config_channel": True,
            }
        )
    log.info("BLE scan finished: %d device(s) seen, %d GameSir config channel(s): %s", len(all_seen), len(out), [(d["name"], d["address"]) for d in out])
    out.sort(key=lambda d: (-(d["rssi"] or -999), d["name"] or ""))
    return out


def scan_gcm(timeout: float = 6.0) -> list[dict[str, Any]]:
    """Scan for GameSir BLE config channels and return device dicts."""
    return asyncio.run(_scan_async(timeout))


def _short_uuid(uuid: Any) -> str:
    s = str(uuid).lower()
    if s.startswith("0000") and s.endswith("-0000-1000-8000-00805f9b34fb") and len(s) == 36:
        return s[4:8]
    return s


class BleGcmTransport:
    """Synchronous facade over a bleak client on a private event-loop thread."""

    def __init__(self, address: str, *, timeout: float = 15.0):
        self.address = address
        self.timeout = timeout
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._client: Any = None
        self._lock = asyncio.Lock()
        self._notify_queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue()
        self.closed = False
        self._write_candidates: list[tuple[str, bool]] = []
        self._write_pref: int = 0
        self._read_chars: list[str] = []
        self._notify_chars: list[str] = []
        self.last_state: bytes | None = None
        self._state_log_count = 0
        self.device_info: dict[str, str] = {}

    def is_connected(self) -> bool:
        try:
            return bool(self._client is not None and self._client.is_connected)
        except Exception:
            return False

    def _run(self, coro: Any, timeout: float = 20.0) -> Any:
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result(timeout=timeout)

    def _on_notify(self, sender: Any, data: bytearray) -> None:
        try:
            raw = bytes(data)
            if raw and raw[0] == 0xF4:
                self.last_state = raw
                self._state_log_count += 1
                if self._state_log_count <= 3 or self._state_log_count % 120 == 0:
                    log.debug("<- ble state #%d %s", self._state_log_count, debuglog.frame_hex(raw))
                return
            uuid = str(getattr(sender, "uuid", sender))
            self._other_notify_count = getattr(self, "_other_notify_count", 0) + 1
            if self._other_notify_count <= 12 or self._other_notify_count % 200 == 0:
                log.debug("<- ble notify %s %s", _short_uuid(uuid), debuglog.frame_hex(raw))
            self._notify_queue.put_nowait((uuid, raw))
        except Exception:
            pass

    async def _discover_gatt(self) -> None:
        """Log the GATT table and choose writable/readable/notify chars."""
        write_candidates: list[tuple[str, bool]] = []
        read_chars: list[str] = []
        notify_chars: list[str] = []
        seen_write: set[tuple[str, bool]] = set()
        try:
            services = list(self._client.services)
        except Exception:
            services = []
            log.exception("Could not read GATT service table")
        log.info("GATT table of %s (%d service(s)):", self.address, len(services))
        for service in services:
            suuid = str(getattr(service, "uuid", "?"))
            log.info("  service %s (%s)", suuid, _short_uuid(suuid))
            try:
                chars = list(getattr(service, "characteristics", []) or [])
            except Exception:
                chars = []
            for char in chars:
                cuuid = str(getattr(char, "uuid", "?"))
                props = list(getattr(char, "properties", []) or [])
                log.info(
                    "    char %s (%s) props=%s handle=%s desc=%r",
                    cuuid,
                    _short_uuid(cuuid),
                    props,
                    getattr(char, "handle", None),
                    getattr(char, "description", None),
                )
                short = _short_uuid(cuuid)
                is_cmd = short in ("865f", "8655") or cuuid in (COMMAND_UUID, DATA_UUID)
                if not is_cmd:
                    continue
                if "write" in props and (cuuid, True) not in seen_write:
                    seen_write.add((cuuid, True))
                    write_candidates.append((cuuid, True))
                if "write-without-response" in props and (cuuid, False) not in seen_write:
                    seen_write.add((cuuid, False))
                    write_candidates.append((cuuid, False))
                if "read" in props:
                    read_chars.append(cuuid)
                if "notify" in props or "indicate" in props:
                    notify_chars.append(cuuid)
        # Prefer 0x865F (command) with response, then without response, then 0x8655.
        def rank(item: tuple[str, bool]) -> tuple[int, int]:
            uuid, resp = item
            short = _short_uuid(uuid)
            return (0 if short == "865f" else 1, 0 if resp else 1)

        write_candidates.sort(key=rank)
        read_chars.sort(key=lambda u: 0 if _short_uuid(u) == "865f" else 1)
        notify_chars.sort(key=lambda u: 0 if _short_uuid(u) == "865f" else 1)
        self._write_candidates = write_candidates
        self._write_pref = 0
        self._read_chars = read_chars
        self._notify_chars = notify_chars
        log.info(
            "BLE GATT choice: write=%s read=%s notify=%s",
            [( _short_uuid(u), "response" if resp else "no-response") for u, resp in write_candidates],
            [_short_uuid(u) for u in read_chars],
            [_short_uuid(u) for u in notify_chars],
        )
        # Read standard Device Information service strings when present.
        for service in services:
            for char in list(getattr(service, "characteristics", []) or []):
                cuuid = str(getattr(char, "uuid", "?"))
                short = _short_uuid(cuuid)
                props = list(getattr(char, "properties", []) or [])
                if short not in ("2a26", "2a29", "2a50") or "read" not in props:
                    continue
                try:
                    raw = bytes(await self._client.read_gatt_char(cuuid))
                    if short == "2a26":
                        self.device_info["firmware"] = raw.decode("utf-8", "replace").strip("\x00 ")
                    elif short == "2a29":
                        self.device_info["manufacturer"] = raw.decode("utf-8", "replace").strip("\x00 ")
                    else:
                        self.device_info["pnp"] = raw.hex(" ")
                    log.info("BLE device info %s = %r", short, raw)
                except Exception as exc:
                    log.debug("BLE could not read device info %s: %s", short, exc)
        # Subscribe to both known characteristics (or any notifying 865x char).
        for uuid in notify_chars or [COMMAND_UUID, DATA_UUID]:
            try:
                await self._client.start_notify(uuid, self._on_notify)
                log.debug("BLE notifications enabled on %s", uuid)
            except Exception as exc:
                log.debug("BLE could not enable notifications on %s: %s", uuid, exc)

    async def _connect_async(self) -> None:
        bleak = _bleak()
        self._client = bleak.BleakClient(self.address, timeout=self.timeout)
        await self._client.connect()
        log.info("BLE connected to %s", self.address)
        await self._discover_gatt()

    async def _write_payload(self, payload: bytes) -> str:
        if not self.is_connected():
            raise BleError("Bluetooth connection lost — reconnect with Connect settings / Pair over Bluetooth.")
        if not self._write_candidates:
            # No properties found: retain the historical default.
            await self._client.write_gatt_char(COMMAND_UUID, payload, response=True)
            return COMMAND_UUID
        order = list(range(len(self._write_candidates)))
        if self._write_pref in order:
            order.remove(self._write_pref)
            order.insert(0, self._write_pref)
        errors: list[str] = []
        for idx in order:
            uuid, use_response = self._write_candidates[idx]
            try:
                await self._client.write_gatt_char(uuid, payload, response=use_response)
                if idx != self._write_pref:
                    log.info(
                        "BLE write works on %s (%s); switching from previous choice",
                        _short_uuid(uuid),
                        "response" if use_response else "no-response",
                    )
                self._write_pref = idx
                log.debug(
                    "-> ble %s %s (%s)",
                    _short_uuid(uuid),
                    debuglog.frame_hex(payload),
                    "response" if use_response else "no-response",
                )
                return uuid
            except Exception as exc:
                errors.append(f"{_short_uuid(uuid)}/{'response' if use_response else 'no-response'}: {exc}")
                log.debug("BLE write attempt failed (%s)", errors[-1])
                if not self.is_connected() or "Service Discovery has not been performed" in str(exc):
                    break
        log.warning("BLE write failed on all writable characteristics: %s", "; ".join(errors))
        raise BleError("BLE write failed: " + "; ".join(errors))

    def open(self) -> "BleGcmTransport":
        log.info("BLE connecting to %s", self.address)
        try:
            self._run(self._connect_async(), timeout=self.timeout + 5)
        except Exception as exc:
            log.exception("BLE connection to %s failed", self.address)
            self.close()
            raise BleError(f"Could not connect to {self.address}: {exc}") from exc
        return self

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        log.info("BLE disconnecting %s", self.address)
        try:
            if self._client is not None:
                self._run(self._client.disconnect(), timeout=5)
        except Exception:
            log.debug("BLE disconnect raised", exc_info=True)
        try:
            self._loop.call_soon_threadsafe(self._loop.stop)
        except Exception:
            pass
        self._thread.join(timeout=2)
        try:
            self._loop.close()
        except Exception:
            pass

    async def _write_read(self, payload: bytes, accept, attempts: int = READ_ATTEMPTS) -> bytes:
        async with self._lock:
            # Drop stale notifications from earlier exchanges before writing.
            while not self._notify_queue.empty():
                try:
                    self._notify_queue.get_nowait()
                except Exception:
                    break
            try:
                await self._write_payload(payload)
            except Exception as exc:
                if isinstance(exc, BleError):
                    raise
                log.warning("BLE write failed: %s", exc)
                raise BleError(f"BLE write failed: {exc}") from exc
            last = b""
            last_from = ""
            last_read_exc: Exception | None = None
            for _ in range(attempts):
                await asyncio.sleep(READ_DELAY)
                # Prefer queued notifications, then read from readable characteristic(s).
                while not self._notify_queue.empty():
                    try:
                        n_uuid, n_data = self._notify_queue.get_nowait()
                    except Exception:
                        break
                    log.debug("<- ble notify %s %s", _short_uuid(n_uuid), debuglog.frame_hex(n_data))
                    if accept(n_data):
                        return n_data
                    last, last_from = n_data, f"notify {_short_uuid(n_uuid)}"
                for ruuid in (self._read_chars or [COMMAND_UUID]):
                    try:
                        candidate = bytes(await self._client.read_gatt_char(ruuid))
                        last_read_exc = None
                    except Exception as exc:
                        last_read_exc = exc
                        msg = str(exc)
                        if "Service Discovery has not been performed" in msg or "not connected" in msg.lower():
                            log.warning("BLE connection appears to have dropped: %s", msg)
                            raise BleError("Bluetooth connection lost — reconnect with Connect settings / Pair over Bluetooth.") from exc
                        continue
                    if candidate:
                        log.debug("<- ble read %s %s", _short_uuid(ruuid), debuglog.frame_hex(candidate))
                        if accept(candidate):
                            return candidate
                        last, last_from = candidate, f"read {_short_uuid(ruuid)}"
                if last and accept(last):
                    return last
            log.warning(
                "BLE no valid reply to %s after %d attempts (last=%s from %s, read_error=%s)",
                debuglog.frame_hex(payload),
                attempts,
                debuglog.frame_hex(last),
                last_from or "nothing",
                last_read_exc,
            )
            raise BleError(
                f"no valid reply to {payload[:3].hex(' ')} (last: {last.hex(' ') or 'nothing'})"
                + (f": {last_read_exc}" if last_read_exc else "")
            )

    def exchange(self, frame: bytes) -> bytes:
        frame = bytes(frame)
        return self._run(
            self._write_read(frame, lambda r: len(r) >= 2 and r[0] == frame[0]),
            timeout=8.0,
        )

    def basic_info(self) -> bytes:
        payload = bytes([0x01, 0x01])
        return self._run(
            self._write_read(payload, lambda r: len(r) >= 18, attempts=6),
            timeout=8.0,
        )

    def write_raw(self, payload: bytes) -> None:
        async def _write() -> None:
            async with self._lock:
                await self._write_payload(bytes(payload))

        self._run(_write(), timeout=5.0)

    def poll_state(self) -> bytes | None:
        return self.last_state

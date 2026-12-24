"""Bluetooth LE GCM transport (Nova 2 Lite config channel) using bleak."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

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
    try:
        try:
            found = await bleak.BleakScanner.discover(timeout=timeout, return_adv=True)
        except TypeError:
            found = await bleak.BleakScanner.discover(timeout=timeout)
    except Exception as exc:
        raise BleError(f"Bluetooth scan failed: {exc}") from exc
    out = []
    if isinstance(found, dict):
        iterable = [v[0] if isinstance(v, tuple) else v for v in found.values()]
    else:
        iterable = found
    for dev in iterable:
        name = getattr(dev, "name", None)
        if not is_gcm_config_name(name):
            continue
        out.append(
            {
                "address": getattr(dev, "address", ""),
                "name": name,
                "rssi": getattr(dev, "rssi", None),
                "config_channel": True,
            }
        )
    out.sort(key=lambda d: (-(d["rssi"] or -999), d["name"] or ""))
    return out


def scan_gcm(timeout: float = 6.0) -> list[dict[str, Any]]:
    """Scan for GameSir BLE config channels and return device dicts."""
    return asyncio.run(_scan_async(timeout))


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
        self._notify_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.closed = False

    def _run(self, coro: Any, timeout: float = 20.0) -> Any:
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return fut.result(timeout=timeout)

    def _on_notify(self, _sender: Any, data: bytearray) -> None:
        try:
            self._notify_queue.put_nowait(bytes(data))
        except Exception:
            pass

    async def _connect_async(self) -> None:
        bleak = _bleak()
        self._client = bleak.BleakClient(self.address, timeout=self.timeout)
        await self._client.connect()
        for uuid in (COMMAND_UUID, DATA_UUID):
            try:
                await self._client.start_notify(
                    uuid, self._on_notify if uuid == COMMAND_UUID else (lambda *_: None)
                )
            except Exception:
                pass

    def open(self) -> "BleGcmTransport":
        try:
            self._run(self._connect_async(), timeout=self.timeout + 5)
        except Exception as exc:
            self.close()
            raise BleError(f"Could not connect to {self.address}: {exc}") from exc
        return self

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            if self._client is not None:
                self._run(self._client.disconnect(), timeout=5)
        except Exception:
            pass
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
            try:
                await self._client.write_gatt_char(COMMAND_UUID, payload, response=True)
            except Exception as exc:
                raise BleError(f"BLE write failed: {exc}") from exc
            last = b""
            for _ in range(attempts):
                await asyncio.sleep(READ_DELAY)
                # Prefer a queued notification, then a read of 0x865F.
                try:
                    if not self._notify_queue.empty():
                        last = self._notify_queue.get_nowait()
                except Exception:
                    pass
                if not last or not accept(last):
                    try:
                        last = bytes(await self._client.read_gatt_char(COMMAND_UUID))
                    except Exception:
                        pass
                if accept(last):
                    return last
            raise BleError(
                f"no valid reply to {payload[:3].hex(' ')} (last: {last.hex(' ') or 'nothing'})"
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
                await self._client.write_gatt_char(COMMAND_UUID, bytes(payload), response=True)

        self._run(_write(), timeout=5.0)

    def poll_state(self) -> bytes | None:
        return None

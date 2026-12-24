"""Read Bluetooth-connected gamepads reported by macOS.

Classic Bluetooth controllers (DualShock 4 / Switch Pro / Xbox identities) do
not expose GameSir's configuration channel, so GameSir Mac cannot edit them
over Bluetooth.  They should still show up in the sidebar as connected and
input-only, with the right guidance.  macOS's ``system_profiler`` JSON is the
only supported public source for this information.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from typing import Any

from . import debuglog, registry

_CACHE_TTL = 5.0
_cache: dict[str, Any] = {"at": 0.0, "data": []}

_GAMEPAD_HINTS = ("gamepad", "joystick", "controller", "gamesir", "nova")


def _is_true(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("yes", "true", "1", "connected")


def _battery_from(entry: dict[str, Any]) -> int | None:
    preferred = (
        "device_batteryLevel",
        "device_batteryLevelMain",
        "device_batteryLevelLeft",
        "device_batteryLevelRight",
    )
    for key in preferred + tuple(entry.keys()):
        if "batterylevel" not in key.lower():
            continue
        val = entry.get(key)
        if isinstance(val, str):
            m = re.search(r"(\d{1,3})", val)
            if m:
                n = int(m.group(1))
                if 0 <= n <= 100:
                    return n
    return None


def _walk(
    node: Any,
    out: list[tuple[str, dict[str, Any]]],
    *,
    connected_section: bool = False,
) -> None:
    """Collect device entries, tracking whether they are in a connected section.

    macOS puts paired-but-disconnected devices under ``device_not_connected``
    and they carry no ``device_connected`` field at all -- so the section name
    is the source of truth, not a per-entry flag.
    """
    if isinstance(node, dict):
        for key, val in node.items():
            if key == "device_connected":
                _walk(val, out, connected_section=True)
                continue
            if key in ("device_not_connected", "device_paired"):
                continue
            if isinstance(val, dict) and (
                "device_address" in val or "device_connected" in val or "device_title" in val
            ):
                if connected_section or _is_true(val.get("device_connected", False)):
                    out.append((str(key), val))
                continue
            _walk(val, out, connected_section=connected_section)
    elif isinstance(node, list):
        for item in node:
            _walk(item, out, connected_section=connected_section)


def parse_system_profiler(text: str) -> list[dict[str, Any]]:
    """Parse ``system_profiler SPBluetoothDataType -json`` output."""
    try:
        data = json.loads(text)
    except Exception:
        return []
    entries: list[tuple[str, dict[str, Any]]] = []
    _walk(data, entries)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name, entry in entries:
        # Some macOS versions nest the title in the value.
        display_name = str(entry.get("device_title") or entry.get("_name") or name)
        if "device_connected" in entry and not _is_true(entry.get("device_connected")):
            continue
        if "device_paired" in entry and not _is_true(entry.get("device_paired")):
            continue
        minor = str(entry.get("device_minorType") or entry.get("device_type") or "").lower()
        name_l = display_name.lower()
        if not (
            registry.find_models_for_bluetooth_name(display_name)
            or any(h in minor for h in _GAMEPAD_HINTS)
            or any(h in name_l for h in _GAMEPAD_HINTS)
        ):
            continue
        address = str(entry.get("device_address") or entry.get("device_addressString") or "")
        key = address or display_name
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "name": display_name,
                "address": address,
                "battery": _battery_from(entry),
                "minor_type": minor,
            }
        )
    return out


def connected_bluetooth_gamepads(force: bool = False) -> list[dict[str, Any]]:
    """Connected gamepads as reported by macOS (cached briefly)."""
    if sys.platform != "darwin":
        return []
    now = time.monotonic()
    if not force and now - _cache["at"] < _CACHE_TTL:
        return list(_cache["data"])
    data: list[dict[str, Any]] = []
    try:
        res = subprocess.run(
            ["system_profiler", "SPBluetoothDataType", "-json"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        data = parse_system_profiler(res.stdout or "")
        debuglog.logger("bluetooth").debug(
            "system_profiler connected gamepads: %s", data
        )
    except Exception:
        debuglog.logger("bluetooth").debug("system_profiler Bluetooth query failed", exc_info=True)
        data = []
    _cache["at"] = now
    _cache["data"] = data
    return list(data)


def clear_cache() -> None:
    _cache["at"] = 0.0
    _cache["data"] = []

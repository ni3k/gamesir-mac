"""Debug logging for GameSir Mac.

Enabled with ``--debug`` (optionally ``--debug-log PATH``).  Every protocol
frame, USB/Bluetooth discovery step, API call and exception is written to a
timestamped log file so a user can share it when a controller does not pair or
a setting fails.

Launch tokens are automatically redacted before anything reaches the log.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

LOGGER_NAME = "gamesir_mac"
_configured = False
_debug_enabled = False
_log_path: Path | None = None

_TOKEN_RE = re.compile(r"(token=)[A-Za-z0-9_\-]+")
_COOKIE_RE = re.compile(r"(gm_token=)[^;\s]+")


def default_log_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "GameSirMac"
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / "gamesir-mac"
    return Path.home() / ".local" / "state" / "gamesir-mac"


def default_log_path() -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return default_log_dir() / f"debug-{stamp}.log"


def redact(text: Any) -> str:
    s = str(text)
    s = _TOKEN_RE.sub(r"\1REDACTED", s)
    s = _COOKIE_RE.sub(r"\1REDACTED", s)
    return s


class _RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def is_debug() -> bool:
    return _debug_enabled


def log_path() -> Path | None:
    return _log_path


def setup(debug: bool = False, path: str | Path | None = None, verbose: bool = False) -> Path | None:
    """Configure logging.  Always safe to call more than once."""
    global _configured, _debug_enabled, _log_path
    root = logging.getLogger(LOGGER_NAME)
    root.propagate = False
    for handler in list(root.handlers):
        try:
            handler.close()
        except Exception:
            pass
        root.removeHandler(handler)

    root.setLevel(logging.DEBUG if (debug or verbose) else logging.INFO)
    fmt = _RedactingFormatter(
        "%(asctime)s.%(msecs)03d %(levelname)-7s [%(threadName)s] %(name)s: %(message)s",
        "%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(fmt)
    console.setLevel(logging.DEBUG if verbose else (logging.INFO if debug else logging.WARNING))
    root.addHandler(console)

    _debug_enabled = bool(debug)
    _log_path = None
    if debug:
        target = Path(path).expanduser() if path else default_log_path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(target, mode="a", encoding="utf-8")
            file_handler.setFormatter(fmt)
            file_handler.setLevel(logging.DEBUG)
            root.addHandler(file_handler)
            _log_path = target
        except Exception as exc:  # keep the app usable even if the log dir is read-only
            sys.stderr.write(f"GameSir Mac: could not open debug log {target}: {exc}\n")
            _debug_enabled = False
    _configured = True
    return _log_path


def logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def frame_hex(data: bytes | bytearray | list[int] | None, limit: int = 96) -> str:
    if data is None:
        return "(none)"
    b = bytes(data)
    if len(b) > limit:
        return b[:limit].hex(" ") + f" … (+{len(b) - limit} bytes)"
    return b.hex(" ") if b else "(empty)"


def _version_of(dist: str) -> str:
    try:
        from importlib import metadata

        return metadata.version(dist)
    except Exception:
        return "not installed"


def startup_snapshot() -> None:
    """Write environment and USB/Bluetooth state useful for bug reports."""
    if not _debug_enabled:
        return
    log = logger("startup")
    log.info("=" * 78)
    log.info("GameSir Mac debug session started %s", time.strftime("%Y-%m-%d %H:%M:%S"))
    log.info("platform: %s", platform.platform())
    log.info("system: %s %s (%s)", platform.system(), platform.release(), platform.machine())
    log.info("python: %s (%s)", sys.version.replace("\n", " "), sys.executable)
    log.info("frozen/app: %s", os.environ.get("__CFBundleIdentifier", "cli"))
    log.info("hidapi: %s | bleak: %s", _version_of("hidapi"), _version_of("bleak"))
    log.info("debug log: %s", _log_path)
    log.info("=" * 78)

    try:
        from .transports import hid_usb

        log.info("USB HID report:\n%s", hid_usb.usage_page_report())
        for d in hid_usb.enumerate_hid(0, 0):
            if d.get("vendor_id") == hid_usb.VID:
                log.info(
                    "HID %04x:%04x usage_page=%s usage=%s if=%s path=%s product=%r manufacturer=%r",
                    int(d.get("vendor_id", 0)),
                    int(d.get("product_id", 0)),
                    d.get("usage_page"),
                    d.get("usage"),
                    d.get("interface_number"),
                    d.get("path_str"),
                    d.get("product_string"),
                    d.get("manufacturer_string"),
                )
    except Exception:
        log.exception("USB snapshot failed")

    if sys.platform == "darwin":
        _bluetooth_snapshot()


def bluetooth_snapshot(reason: str = "snapshot") -> None:
    if _debug_enabled and sys.platform == "darwin":
        _bluetooth_snapshot(reason)


def _bluetooth_snapshot(reason: str = "startup") -> None:
    log = logger("bluetooth")
    try:
        result = subprocess.run(
            ["system_profiler", "SPBluetoothDataType", "-json"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        text = (result.stdout or "").strip()
        if result.stderr:
            log.info("system_profiler stderr: %s", result.stderr.strip()[:500])
        log.info("macOS Bluetooth state (%s): %s", reason, text[:60000])
    except Exception as exc:
        log.info("macOS Bluetooth state unavailable (%s): %s", reason, exc)


def log_request(method: str, path: str, token_values: list[str] | None = None, body: Any = None) -> None:
    if not _debug_enabled:
        return
    safe_path = redact(path)
    # Belt and braces: strip any exact launch token that might appear anywhere.
    for value in token_values or []:
        if value:
            safe_path = safe_path.replace(value, "REDACTED")
    log = logger("http")
    if body is not None:
        try:
            import json

            raw = json.dumps(body, ensure_ascii=False)
        except Exception:
            raw = str(body)
        for value in token_values or []:
            if value:
                raw = raw.replace(value, "REDACTED")
        if len(raw) > 8000:
            raw = raw[:8000] + f" … (+{len(raw) - 8000} chars)"
        log.debug("%s %s body=%s", method, safe_path, redact(raw))
    else:
        log.debug("%s %s", method, safe_path)


def session_stop() -> None:
    if _debug_enabled:
        logger("startup").info("GameSir Mac stopped %s", time.strftime("%Y-%m-%d %H:%M:%S"))

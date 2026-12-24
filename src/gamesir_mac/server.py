"""Local web server for the GameSir Mac control panel.

Binds to 127.0.0.1 only.  A random token protects the API from other local
processes and from browser pages trying to post to us; the token is put in the
one-time launch URL and stored in an HttpOnly-style cookie by the JS app.
"""

from __future__ import annotations

import json
import mimetypes
import secrets
import threading
import traceback
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import APP_NAME, __version__, debuglog
from .devices.base import DeviceError
from .manager import Manager

WEB_DIR = Path(__file__).resolve().parent / "web"
_log = debuglog.logger("server")


class AppContext:
    def __init__(
        self,
        manager: Manager | None = None,
        token: str | None = None,
        *,
        allow_demo: bool = False,
        debug: bool = False,
        debug_path: str | None = None,
    ):
        self.manager = manager or Manager()
        self.token = token or secrets.token_urlsafe(24)
        self.lock = threading.RLock()
        self.allow_demo = allow_demo
        self.debug = debug
        self.debug_path = debug_path


class Handler(BaseHTTPRequestHandler):
    server_version = f"{APP_NAME}/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def ctx(self) -> AppContext:
        return self.server.ctx  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter console
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)
        if self.ctx.debug:
            line = fmt % args
            if any(q in line for q in ("/api/test-live", "/api/devices", "/api/live")):
                return
            _log.debug("http %s", debuglog.redact(line))

    # -- response helpers --------------------------------------------------

    def _send_bytes(self, status: int, body: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"ok": False, "error": message}, status=status)

    def _token_ok(self, query_token: str | None = None) -> bool:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            pass
        candidates = [
            query_token,
            self.headers.get("X-GameSir-Token"),
        ]
        if "gm_token" in cookie:
            candidates.append(cookie["gm_token"].value)
        return any(c == self.ctx.token for c in candidates if c)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1", "")

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length > 2_000_000:
            raise DeviceError("Request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception as exc:
            raise DeviceError(f"Invalid JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise DeviceError("JSON body must be an object")
        return data

    # -- routing -----------------------------------------------------------

    def do_GET(self) -> None:
        if not self._host_ok():
            self._error("Invalid Host header", 403)
            return
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/test-live", "/api/devices", "/api/live"):
            debuglog.log_request("GET", self.path, [self.ctx.token])
        path = parsed.path
        qs = parse_qs(parsed.query)
        if path.startswith("/api/"):
            if not self._token_ok((qs.get("token") or [None])[0]):
                _log.warning("GET %s rejected: missing or invalid token", path)
                self._error("Missing or invalid token", 403)
                return
            try:
                self._handle_get(path, qs)
            except DeviceError as exc:
                _log.warning("GET %s failed: %s", path, exc)
                self._error(str(exc), 400)
            except Exception as exc:  # pragma: no cover - defensive
                _log.exception("GET %s crashed", path)
                if getattr(self.server, "verbose", False):
                    traceback.print_exc()
                self._error(f"Internal error: {exc}", 500)
            return
        self._serve_static(path, qs)

    def do_POST(self) -> None:
        if not self._host_ok():
            self._error("Invalid Host header", 403)
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if not path.startswith("/api/"):
            self._error("Not found", 404)
            return
        if not self._token_ok():
            _log.warning("POST %s rejected: missing or invalid token", path)
            self._error("Missing or invalid token", 403)
            return
        try:
            data = self._read_json()
            debuglog.log_request("POST", path, [self.ctx.token], data)
            self._handle_post(path, data)
        except DeviceError as exc:
            _log.warning("POST %s failed: %s", path, exc)
            self._error(str(exc), 400)
        except Exception as exc:  # pragma: no cover - defensive
            _log.exception("POST %s crashed", path)
            if getattr(self.server, "verbose", False):
                traceback.print_exc()
            self._error(f"Internal error: {exc}", 500)

    def _serve_static(self, path: str, qs: dict[str, list[str]]) -> None:
        if path in ("/", "/index.html"):
            query_token = (qs.get("token") or [None])[0]
            cookie_header = None
            if query_token == self.ctx.token:
                cookie_header = f"gm_token={self.ctx.token}; Path=/; SameSite=Strict"
            elif not self._token_ok():
                self._send_bytes(
                    403,
                    b"<h1>GameSir Mac</h1><p>Open the launch URL printed by the app (it contains a one-time token).</p>",
                    "text/html; charset=utf-8",
                )
                return
            index = WEB_DIR / "index.html"
            if not index.exists():
                self._error("Web UI files are missing", 500)
                return
            headers = {"Set-Cookie": cookie_header} if cookie_header else None
            self._send_bytes(200, index.read_bytes(), "text/html; charset=utf-8", headers)
            return
        rel = path.lstrip("/")
        if ".." in rel or rel.startswith("/"):
            self._error("Not found", 404)
            return
        target = (WEB_DIR / rel).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._error("Not found", 404)
            return
        if not target.is_file():
            self._error("Not found", 404)
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in (".js", ".css"):
            ctype += "; charset=utf-8"
        self._send_bytes(200, target.read_bytes(), ctype)

    def _handle_get(self, path: str, qs: dict[str, list[str]]) -> None:
        m = self.ctx.manager
        with self.ctx.lock:
            if path == "/api/ping":
                self._json(
                    {
                        "ok": True,
                        "app": APP_NAME,
                        "version": __version__,
                        "demo": m.demo,
                        "demo_allowed": self.ctx.allow_demo,
                        "debug": self.ctx.debug,
                        "debug_log": self.ctx.debug_path,
                    }
                )
            elif path == "/api/system":
                self._json(
                    {
                        "ok": True,
                        **m.system_info(),
                        "demo_allowed": self.ctx.allow_demo,
                        "debug": self.ctx.debug,
                        "debug_log": self.ctx.debug_path,
                    }
                )
            elif path == "/api/debug-log":
                if not self.ctx.debug or not self.ctx.debug_path:
                    raise DeviceError(
                        "Debug logging is off. Start GameSir Mac with --debug to record a log."
                    )
                log_file = Path(self.ctx.debug_path)
                if not log_file.is_file():
                    raise DeviceError(f"Debug log file not found: {log_file}")
                text = log_file.read_text(encoding="utf-8", errors="replace")
                max_chars = 2_000_000
                if len(text) > max_chars:
                    text = "… (truncated to the last 2 MB) …\n" + text[-max_chars:]
                self._json({"ok": True, "path": str(log_file), "content": text})
            elif path == "/api/models":
                self._json({"ok": True, "models": m.models()})
            elif path == "/api/guide":
                model_id = (qs.get("model") or [None])[0]
                self._json({"ok": True, **m.guide(model_id)})
            elif path == "/api/devices":
                force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
                self._json({"ok": True, "devices": m.list_devices(force=force), "demo": m.demo})
            elif path == "/api/state":
                sid = (qs.get("sid") or [None])[0]
                self._json({"ok": True, **m.state(sid)})
            elif path == "/api/live":
                self._json({"ok": True, **m.live()})
            elif path == "/api/test-live":
                prefer_ds4 = (qs.get("prefer") or [""])[0] == "ds4"
                self._json({"ok": True, **m.test_live(prefer_ds4=prefer_ds4)})
            elif path == "/api/backup":
                backup = m.backup()
                self._json({"ok": True, "backup": backup})
            elif path == "/api/bluetooth/scan":
                try:
                    timeout = float((qs.get("timeout") or ["6"])[0])
                except ValueError:
                    timeout = 6.0
                devices = m.scan_bluetooth(timeout)
                self._json({"ok": True, "devices": devices})
            else:
                self._error("Unknown API endpoint", 404)

    def _handle_post(self, path: str, data: dict[str, Any]) -> None:
        m = self.ctx.manager
        with self.ctx.lock:
            if path == "/api/demo":
                if not self.ctx.allow_demo:
                    raise DeviceError(
                        "Demo mode is disabled. Start GameSir Mac with --demo to use simulated controllers."
                    )
                enabled = bool(data.get("enabled"))
                if enabled:
                    devices = m.start_demo()
                else:
                    m.stop_demo()
                    devices = m.list_devices(force=True)
                self._json({"ok": True, "devices": devices, "demo": m.demo})
            elif path == "/api/select":
                sid = str(data.get("id") or "")
                self._json({"ok": True, "devices": m.select(sid)})
            elif path == "/api/apply":
                patch = data.get("patch")
                if not isinstance(patch, dict):
                    raise DeviceError("patch must be an object")
                self._json({"ok": True, **m.apply(patch)})
            elif path == "/api/test-vibration":
                try:
                    left = int(data.get("left", 50))
                    right = int(data.get("right", 50))
                except (TypeError, ValueError):
                    raise DeviceError("left and right must be integers 0-100")
                self._json({"ok": True, **m.test_vibration(left, right)})
            elif path == "/api/restore":
                backup = data.get("backup")
                if not isinstance(backup, dict):
                    raise DeviceError("backup must be an object")
                self._json({"ok": True, **m.restore(backup)})
            elif path == "/api/reset":
                if data.get("confirm") is not True:
                    raise DeviceError("Factory reset needs confirm: true")
                self._json({"ok": True, **m.reset_defaults()})
            elif path == "/api/profile":
                try:
                    slot = int(data.get("slot"))
                except (TypeError, ValueError):
                    raise DeviceError("slot must be an integer")
                self._json({"ok": True, **m.switch_profile(slot)})
            elif path == "/api/bluetooth/connect":
                address = str(data.get("address") or "")
                name = str(data.get("name") or "")
                self._json({"ok": True, **m.connect_bluetooth(address, name)})
            elif path == "/api/disconnect":
                sid = str(data.get("id") or "")
                self._json({"ok": True, "devices": m.disconnect_manual(sid)})
            elif path == "/api/open-bluetooth":
                import subprocess
                import sys

                if sys.platform != "darwin":
                    raise DeviceError("Opening Bluetooth settings is only available on macOS")
                try:
                    subprocess.Popen(
                        ["open", "x-apple.systempreferences:com.apple.BluetoothSettings"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception as exc:
                    raise DeviceError(f"Could not open System Settings: {exc}") from exc
                self._json({"ok": True})
            else:
                self._error("Unknown API endpoint", 404)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr: tuple[str, int], ctx: AppContext, verbose: bool = False):
        super().__init__(addr, Handler)
        self.ctx = ctx
        self.verbose = verbose


def create_server(
    manager: Manager | None = None,
    token: str | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    verbose: bool = False,
    *,
    allow_demo: bool = False,
    debug: bool = False,
    debug_log: str | None = None,
) -> LocalServer:
    debug_path = debug_log
    if debug:
        resolved = debuglog.setup(True, debug_log, verbose=verbose)
        debug_path = str(resolved) if resolved else None
    else:
        debuglog.setup(False, verbose=verbose)
    ctx = AppContext(
        manager=manager,
        token=token,
        allow_demo=allow_demo,
        debug=bool(debug and debug_path),
        debug_path=debug_path,
    )
    return LocalServer((host, port), ctx, verbose=verbose)


def launch_url(server: LocalServer) -> str:
    host, port = server.server_address[:2]
    return f"http://{host}:{port}/?token={server.ctx.token}"

"""Command-line entry point for GameSir Mac."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import APP_NAME, __version__, debuglog
from .manager import Manager
from .server import create_server, launch_url


def _session_path() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "GameSirMac"
    else:
        base = Path.home() / ".cache" / "gamesir-mac"
    return base / "session.json"


def _running_session() -> dict | None:
    """Return the existing live session, if one is still serving."""
    try:
        data = json.loads(_session_path().read_text())
        pid = int(data["pid"])
        os.kill(pid, 0)
        req = urllib.request.Request(
            f"http://127.0.0.1:{data['port']}/api/ping",
            headers={"X-GameSir-Token": data["token"]},
        )
        with urllib.request.urlopen(req, timeout=1.0) as res:
            if res.status == 200:
                return data
    except Exception:
        return None
    return None


def _save_session(port: int, token: str, url: str) -> None:
    path = _session_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"pid": os.getpid(), "port": port, "token": token, "url": url})
        )
    except Exception:
        pass


def _clear_session() -> None:
    try:
        path = _session_path()
        data = json.loads(path.read_text())
        if int(data.get("pid", -1)) == os.getpid():
            path.unlink()
    except Exception:
        pass


def _doctor() -> int:
    mgr = Manager()
    print(f"{APP_NAME} {__version__} — diagnostics")
    print(f"Platform: {sys.platform}")
    print("\nUSB HID scan:")
    info = mgr.system_info()
    print(info.get("hid_devices") or "(none)")
    print("\nControllable / connected devices:")
    devices = mgr.list_devices(force=True)
    info = mgr.system_info()
    if not devices:
        print("  none found (use --demo to try simulated controllers, or --debug for logs)")
    for d in devices:
        if d["guide_only"]:
            tag = "experimental" if d.get("experimental") else "guide only"
        else:
            tag = "demo" if d["demo"] else ("experimental" if d.get("experimental") else "controllable")
        bat = ""
        if d.get("battery") is not None:
            bat = f"  battery {d['battery']}%{' charging' if d.get('charging') else ''}"
        print(f"  {d['model']}  [{d['connection']}]  {d['identity']}  ({tag}){bat}")
        if d.get("note"):
            print(f"    {d['note']}")
    if info.get("warnings"):
        print("\nWarnings:")
        for w in info["warnings"]:
            print(f"  - {w}")
    try:
        import hid  # noqa: F401
        print("\nhidapi: installed")
    except ImportError:
        print("\nhidapi: NOT installed — pip install hidapi")
    try:
        import bleak  # noqa: F401
        print("bleak: installed")
    except ImportError:
        print("bleak: NOT installed (needed only for Nova 2 Lite over Bluetooth)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gamesir-mac",
        description="Unofficial macOS companion for GameSir controllers",
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default loopback only)")
    parser.add_argument("--port", type=int, default=0, help="port (default: pick a free one)")
    parser.add_argument("--demo", action="store_true", help="start with simulated Super Nova + Nova 2 Lite")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--doctor", action="store_true", help="print USB/HID diagnostics and exit")
    parser.add_argument("--scan-bt", action="store_true", help="scan for Bluetooth LE config channels and exit")
    parser.add_argument("--verbose", action="store_true", help="log HTTP requests")
    parser.add_argument("--debug", action="store_true", help="write a detailed, secret-redacted debug log for troubleshooting")
    parser.add_argument("--debug-log", metavar="PATH", help="where to write the --debug log (default: logs folder, timestamped)")
    parser.add_argument("--new", action="store_true", help="start a new instance even if one is already running")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)

    debug_path: Path | None = None
    if args.debug:
        debug_path = debuglog.setup(True, args.debug_log, verbose=args.verbose)
        if debug_path is None:
            print("Could not create the debug log file; continuing without file logging.", file=sys.stderr, flush=True)
        else:
            print(f"Debug log: {debug_path}", flush=True)
    else:
        debuglog.setup(False, verbose=args.verbose)

    if args.doctor:
        if args.debug:
            debuglog.startup_snapshot()
        code = _doctor()
        debuglog.session_stop()
        return code
    if args.scan_bt:
        mgr = Manager()
        try:
            devices = mgr.scan_bluetooth(8.0)
        except Exception as exc:
            print(f"Bluetooth scan failed: {exc}", file=sys.stderr)
            return 1
        if not devices:
            print("No GameSir BLE config channels found.")
            return 1
        for d in devices:
            print(f"{d['address']}  {d['name']}  rssi={d.get('rssi')}")
        debuglog.session_stop()
        return 0

    if not args.new:
        existing = _running_session()
        if existing:
            url = existing.get("url")
            print(f"{APP_NAME} is already running.")
            if args.debug:
                print("Use --new to start a separate instance with its own debug log.")
            if url:
                print(f"Open: {url}")
                if not args.no_open:
                    webbrowser.open(url)
            return 0

    debuglog.startup_snapshot()
    mgr = Manager()
    if args.demo:
        mgr.start_demo()
    server = create_server(
        manager=mgr,
        host=args.host,
        port=args.port,
        verbose=args.verbose,
        allow_demo=args.demo,
        debug=args.debug,
        debug_log=str(debug_path) if debug_path else None,
    )
    url = launch_url(server)
    _save_session(server.server_address[1], server.ctx.token, url)
    print(f"{APP_NAME} {__version__}", flush=True)
    print(f"Open: {url}", flush=True)
    if debug_path:
        print(f"Debug log: {debug_path}", flush=True)
        print("Reproduce the problem, then stop the app (Ctrl+C) and share that log file.", flush=True)
    print("Press Ctrl+C to quit.", flush=True)
    if not args.no_open:
        threading.Thread(target=lambda: (time.sleep(0.4), webbrowser.open(url)), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nStopping…")
    finally:
        debuglog.logger("startup").info("GameSir Mac shutting down")
        try:
            mgr.stop_demo()
            for sid in list(getattr(mgr, "_sessions", {})):
                mgr.disconnect_manual(sid)
        except Exception:
            debuglog.logger("startup").exception("Shutdown cleanup failed")
        _clear_session()
        server.server_close()
        debuglog.session_stop()
        if debug_path:
            print(f"Debug log saved: {debug_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

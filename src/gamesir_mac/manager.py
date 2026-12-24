"""Controller discovery and active-session management."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import debuglog, macos_bt, registry
from .devices.base import DeviceError, Session
from .devices.experimental import RegisterSession
from .devices.nova2lite import Nova2LiteSession
from .devices.supernova import SuperNovaSession
from .protocols import supernova as sn
from .simulator import make_demo_sessions
from .transports import ble, hid_usb
from .transports.register_hid import RegisterHidTransport
from .transports.ds4_hid import Ds4InputMonitor
from .transports.gamesir_hid import GameSirHidMonitor

log = logging.getLogger("gamesir_mac.manager")


class Manager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, Session] = {}
        self._manual: set[str] = set()
        self._guide_detected: list[dict[str, Any]] = []
        self._active_id: str | None = None
        self._demo = False
        self._warnings: list[str] = []
        self._last_scan = 0.0
        self._scan_interval = 1.5
        self._hid_available: bool | None = None
        self._ds4_monitor: Ds4InputMonitor | None = None
        self._gamesir_hid_monitor: GameSirHidMonitor | None = None
        self._ble_names: dict[str, str] = {}
        self._experimental_failed: dict[str, float] = {}
        self._ble_known: dict[str, str] = self._load_known_ble()

    @staticmethod
    def _ble_store_path() -> Path:
        if sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support" / "GameSirMac"
        else:
            base = Path.home() / ".cache" / "gamesir-mac"
        return base / "ble_devices.json"

    def _load_known_ble(self) -> dict[str, str]:
        try:
            raw = json.loads(self._ble_store_path().read_text())
            if isinstance(raw, dict):
                return {str(k): str(v) for k, v in raw.items() if k and v}
        except Exception:
            pass
        return {}

    def _remember_ble(self, name: str | None, address: str | None) -> None:
        if not name or not address:
            return
        if self._ble_known.get(name) == address:
            return
        self._ble_known[name] = address
        try:
            path = self._ble_store_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._ble_known, indent=1, sort_keys=True))
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        except Exception:
            log.debug("Could not persist BLE address map", exc_info=True)

    # -- helpers -----------------------------------------------------------

    @property
    def demo(self) -> bool:
        return self._demo

    def _add_warning(self, text: str) -> None:
        if text:
            log.warning("%s", text)
        if text and text not in self._warnings:
            self._warnings.append(text)
            del self._warnings[:-6]

    def _pick_active(self) -> None:
        if self._active_id in self._sessions:
            return
        self._active_id = next(iter(self._sessions), None)

    # -- demo --------------------------------------------------------------

    def start_demo(self) -> list[dict[str, Any]]:
        with self._lock:
            self.stop_demo()
            self._demo = True
            for session in make_demo_sessions():
                ident = session.info()["id"]
                self._sessions[ident] = session
                self._manual.add(ident)
            self._active_id = next(iter(self._sessions), None)
            return self.list_devices(force=True)

    def stop_demo(self) -> None:
        with self._lock:
            if not self._demo:
                return
            for sid, session in list(self._sessions.items()):
                session.close()
                self._sessions.pop(sid, None)
            self._manual.clear()
            self._demo = False
            self._active_id = None
            self._guide_detected = []

    # -- USB scan ----------------------------------------------------------

    def _scan_usb_locked(self) -> None:
        if self._demo:
            return
        self._guide_detected = []
        if not hid_usb.hidapi_installed():
            self._hid_available = False
            self._add_warning(
                "USB HID support is not installed (python3 -m pip install hidapi). "
                "Demo mode and connection guides still work."
            )
            return
        try:
            supernova_entries = hid_usb.find_supernova_dongle_usb()
            nova_entries = hid_usb.find_nova2lite_usb()
            all_hid = hid_usb.enumerate_hid(hid_usb.VID, 0)
            self._hid_available = True
        except Exception as exc:
            self._hid_available = False
            self._add_warning(f"USB scan failed: {exc}")
            return

        scan_sig = (
            tuple(d.get("path_str") for d in supernova_entries),
            tuple((d.get("product_id"), d.get("path_str")) for d in nova_entries),
            len(all_hid),
        )
        if scan_sig != getattr(self, "_last_scan_sig", None):
            self._last_scan_sig = scan_sig
            log.debug(
                "USB scan: supernova_candidates=%s nova2lite_candidates=%s hid_entries=%d",
                [d.get("path_str") for d in supernova_entries],
                [(d.get("product_id"), d.get("path_str")) for d in nova_entries],
                len(all_hid),
            )
        present: set[str] = set()
        # Super Nova dongle (shared PID 0x103E: ask the device who it is).
        # The dongle exposes several HID collections; try them until the
        # vendor 0xFFA0 collection answers. Keep at most one Super Nova open.
        sn_found = False
        sn_tarantula = False
        sn_error: str | None = None
        for entry in supernova_entries:
            if sn_found:
                break
            sid = f"supernova:dongle:{entry['path_str']}"
            if sid in self._sessions:
                present.add(sid)
                sn_found = True
                break
            link = None
            try:
                link = hid_usb.SuperNovaHidLink.open(entry["path"])
                session = SuperNovaSession(
                    link,
                    connection="dongle",
                    identity="3537:103E",
                    transport_name="USB HID 0xFFA0 (2.4 GHz dongle)",
                )
                session._ensure_verified()
                self._sessions[sid] = session
                present.add(sid)
                sn_found = True
                log.info("Super Nova connected over dongle: %s", entry.get("path_str"))
            except DeviceError as exc:
                log.warning("Super Nova probe failed on %s: %s", entry.get("path_str"), exc)
                if link is not None:
                    link.close()
                if "not a Super Nova" in str(exc):
                    sn_tarantula = True
                    sn_error = str(exc)
                    break
                sn_error = str(exc)
            except Exception as exc:
                log.exception("Super Nova open failed on %s", entry.get("path_str"))
                if link is not None:
                    link.close()
                sn_error = str(exc)
        if not sn_found and sn_tarantula:
            first = supernova_entries[0]["path_str"] if supernova_entries else "0"
            self._guide_detected.append(
                {
                    "id": f"guide:tarantula_pro:{first}",
                    "model_id": "tarantula_pro",
                    "guide_only": True,
                    "experimental": True,
                    "config": "experimental",
                    "transport": "USB HID 0xFFA0 (shared dongle PID)",
                    "identity": "3537:103E",
                    "note": (sn_error or "Shared dongle PID answered as a non-Super-Nova device.")
                    + " Experimental support — please file a GitHub issue with your debug log.",
                }
            )
        elif not sn_found and sn_error:
            self._add_warning(f"Super Nova dongle found but not readable: {sn_error}")

        # Nova 2 Lite over USB cable or 2.4 GHz dongle.
        for entry in nova_entries:
            pid = int(entry.get("product_id", 0))
            connection = "wired" if pid == 0x100F else "dongle"
            sid = f"nova2lite:usb:{entry['path_str']}"
            if sid in self._sessions:
                present.add(sid)
                continue
            transport = None
            try:
                transport = hid_usb.GcmHidTransport.open(entry["path"])
                session = Nova2LiteSession(
                    transport,
                    kind="usb",
                    connection=connection,
                    identity=f"3537:{pid:04X}",
                )
                session._open_info()
                self._sessions[sid] = session
                present.add(sid)
                log.info("Nova 2 Lite connected over %s: PID %04x %s", connection, pid, entry.get("path_str"))
            except Exception as exc:
                log.warning("Nova 2 Lite open failed on %s: %s", entry.get("path_str"), exc)
                if transport is not None:
                    transport.close()
                self._add_warning(
                    f"Nova 2 Lite channel found ({pid:04x}) but could not be opened: {exc}"
                )

        # Experimental: 0x0F register-protocol controllers (Cyclone 2, G7 Pro 8K,
        # K2, Tegenaria Lite, Tarantula CE, …) over the 0xFFF0 collection.
        register_sessions: dict[str, str] = {}
        try:
            register_entries = hid_usb.find_register_usb()
        except Exception:
            register_entries = []
        for entry in register_entries:
            pid = int(entry.get("product_id", 0))
            candidates = registry.find_models_for_pid(pid)
            if not candidates:
                continue
            model, mode = next(
                ((m, md) for m, md in candidates if m.protocol == "register"),
                (candidates[0][0], candidates[0][1]),
            )
            if model.protocol != "register":
                continue
            if model.id in register_sessions:
                continue
            path_str = str(entry.get("path_str", ""))
            sid = f"experimental:register:{pid:04x}:{path_str}"
            if sid in self._sessions:
                present.add(sid)
                register_sessions[model.id] = sid
                continue
            fail_key = f"{pid:04x}:{path_str}"
            now = time.monotonic()
            if now - self._experimental_failed.get(fail_key, 0.0) < 15.0:
                continue
            transport = None
            try:
                transport = RegisterHidTransport.open(entry["path"])
                session = RegisterSession(
                    transport,
                    model,
                    connection=mode.connection,
                    identity=f"3537:{pid:04X}",
                    transport_name=f"USB HID 0xFFF0 ({mode.label})",
                )
                if not session.probe():
                    raise DeviceError("no response to experimental 0x0F probe")
                self._sessions[sid] = session
                present.add(sid)
                register_sessions[model.id] = sid
                self._experimental_failed.pop(fail_key, None)
                log.info("Experimental controller connected: %s PID %04x %s", model.name, pid, path_str)
            except Exception as exc:
                log.warning("Experimental register probe failed on %s (%s): %s", model.name, path_str, exc)
                if transport is not None:
                    transport.close()
                self._experimental_failed[fail_key] = now

        # Drop auto-discovered sessions that disappeared (keep BLE/manual ones).
        for sid in list(self._sessions):
            if sid in self._manual:
                continue
            if sid not in present:
                try:
                    self._sessions[sid].close()
                except Exception:
                    pass
                self._sessions.pop(sid, None)

        # Experimental entries for other GameSir USB devices.  Register-family
        # controllers that opened above are real sessions; everything else is
        # listed with Test + connection guide and a clear experimental notice.
        guides = list(self._guide_detected)
        seen_model: set[str] = set()
        for g in guides:
            if g.get("model_id"):
                seen_model.add(str(g["model_id"]))
            g["experimental"] = True
            g["config"] = "experimental"
        for entry in all_hid:
            vid = int(entry.get("vendor_id", 0))
            pid = int(entry.get("product_id", 0))
            usage_page = entry.get("usage_page")
            if vid != hid_usb.VID:
                continue
            # Bluetooth HID identities (e.g. GameSir-Nova Pro in Android mode)
            # show up in hidapi on macOS with a non-USB usage page; they are
            # handled through the Bluetooth/GCM path, not as USB devices.
            if usage_page == 13:
                continue
            if pid == 0x100F and usage_page not in (0xFF7A, None, 0):
                continue
            candidates = registry.find_models_for_pid(pid)
            if not candidates:
                key = f"unknown:{pid:04x}"
                if key in seen_model:
                    continue
                seen_model.add(key)
                guides.append(
                    {
                        "id": f"guide:unknown_gamesir:{pid:04x}",
                        "model_id": "unknown_gamesir",
                        "model_name": f"GameSir controller (3537:{pid:04X})",
                        "guide_only": True,
                        "experimental": True,
                        "config": "experimental",
                        "transport": "USB HID",
                        "identity": f"3537:{pid:04X}",
                        "product": entry.get("product_string") or "",
                        "note": "Unrecognized GameSir controller — experimental support. "
                        "Please file a GitHub issue with your debug log.",
                    }
                )
                continue
            model = candidates[0][0]
            if model.id == "supernova" and any(
                s for s in self._sessions if s.startswith("supernova:")
            ):
                continue
            if model.id == "nova2lite" and any(
                s for s in self._sessions if s.startswith("nova2lite:")
            ):
                continue
            if model.id in register_sessions:
                continue
            key = model.id
            if key in seen_model:
                continue
            seen_model.add(key)
            if model.protocol == "register":
                note = (
                    f"Experimental support — {model.name} detected, but the 0x0F "
                    "config channel did not answer on this connection. Use Test, or "
                    "file a GitHub issue with your debug log."
                )
            else:
                note = (
                    f"Experimental support — {model.name} detected. Live Test and "
                    "connection help are available; settings editing is not implemented "
                    "for this model yet. Please file a GitHub issue with your debug log."
                )
            guides.append(
                {
                    "id": f"guide:{model.id}:{pid:04x}",
                    "model_id": model.id,
                    "guide_only": True,
                    "experimental": True,
                    "config": "experimental",
                    "transport": "USB HID",
                    "identity": f"3537:{pid:04X}" if vid == hid_usb.VID else f"{vid:04X}:{pid:04X}",
                    "product": entry.get("product_string") or "",
                    "note": note,
                }
            )
        self._guide_detected = guides
        self._pick_active()

    def _maybe_scan(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_scan < self._scan_interval:
            return
        self._last_scan = now
        self._scan_usb_locked()

    # -- devices list ------------------------------------------------------

    def _drop_dead_manual_sessions(self) -> None:
        for sid in list(self._manual):
            if not sid.startswith("nova2lite:ble:"):
                continue
            sess = self._sessions.get(sid)
            tr = getattr(sess, "transport", None) if sess is not None else None
            if tr is None or not hasattr(tr, "is_connected"):
                continue
            try:
                alive = tr.is_connected()
            except Exception:
                alive = False
            if alive:
                continue
            log.warning("Bluetooth session %s disconnected; removing it", sid)
            try:
                sess.close()
            except Exception:
                pass
            self._sessions.pop(sid, None)
            self._manual.discard(sid)
            if self._active_id == sid:
                self._active_id = None
                self._pick_active()
            if self._gamesir_hid_monitor is not None:
                self._gamesir_hid_monitor.close()

    def list_devices(self, force: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            self._drop_dead_manual_sessions()
            if not self._demo:
                self._maybe_scan(force=force)
            items: list[dict[str, Any]] = []
            for sid, session in list(self._sessions.items()):
                try:
                    info = session.info()
                except Exception as exc:
                    self._add_warning(f"Lost controller {sid}: {exc}")
                    continue
                items.append(
                    {
                        "id": info["id"],
                        "session_id": sid,
                        "model_id": info["model_id"],
                        "model": info["model"],
                        "connection": info["connection"],
                        "transport": info["transport"],
                        "identity": info["identity"],
                        "battery": info.get("battery"),
                        "charging": info.get("charging", False),
                        "firmware": info.get("firmware"),
                        "config": info.get("config", "guide"),
                        "experimental": bool(
                            info.get("experimental") or info.get("config") == "experimental"
                        ),
                        "guide_only": False,
                        "active": sid == self._active_id,
                        "demo": self._demo,
                    }
                )
            # Classic Bluetooth gamepads connected through macOS.  They are
            # visible to games but carry no GameSir settings channel, so they
            # appear as "connected, input only" with the relevant guidance.
            if not self._demo and sys.platform == "darwin":
                try:
                    for bt in macos_bt.connected_bluetooth_gamepads():
                        if self._has_ble_session_for(bt.get("name")):
                            continue
                        items.append(self._bt_device_item(bt))
                except Exception:
                    log.exception("Could not read macOS Bluetooth gamepads")
            for g in self._guide_detected:
                model = registry.MODEL_BY_ID.get(g["model_id"])
                items.append(
                    {
                        "id": g["id"],
                        "session_id": g["id"],
                        "model_id": g["model_id"],
                        "model": model.name if model else (g.get("model_name") or g["model_id"]),
                        "connection": "usb",
                        "transport": g.get("transport", "USB HID"),
                        "identity": g.get("identity", ""),
                        "battery": None,
                        "charging": False,
                        "firmware": None,
                        "config": g.get("config", "experimental"),
                        "experimental": bool(g.get("experimental", True)),
                        "guide_only": True,
                        "active": False,
                        "demo": False,
                        "note": g.get("note", ""),
                    }
                )
            return items

    def _has_ble_session_for(self, name: str | None) -> bool:
        if not name:
            return False
        for sid, sess in self._sessions.items():
            if not sid.startswith("nova2lite:ble:"):
                continue
            if getattr(sess, "display_name", None) == name:
                return True
            ident = getattr(sess, "identity", "")
            if self._ble_names.get(ident) == name:
                return True
        return False

    def _bt_device_item(self, bt: dict[str, Any]) -> dict[str, Any]:
        name = bt.get("name") or "Bluetooth gamepad"
        matches = registry.find_models_for_bluetooth_name(name)
        if len(matches) == 1:
            model = matches[0]
            model_id = model.id
            model_name = model.name
        else:
            model_id = "bluetooth_connected"
            model_name = f"Bluetooth gamepad · {name}"
        if model_id == "nova2lite":
            note = "Input only. To edit settings: Pair over Bluetooth (Home + A, Android mode) or use USB-C / dongle."
        elif model_id == "supernova":
            note = "Input only. To edit settings: click Pair over Bluetooth (Home + A) or use the 2.4 GHz dongle."
        else:
            note = f"Connected over Bluetooth as “{name}” (input only). To edit settings, use Pair over Bluetooth (Home + A) or the 2.4 GHz dongle / USB-C."
        experimental = model_id not in ("supernova", "nova2lite")
        if experimental:
            note += " Experimental support — please file a GitHub issue with your debug log."
        addr = bt.get("address") or ""
        is_settings_channel = name == "GameSir-Nova Pro" or (
            name.startswith("GameSir-Nova") and "_" in name
        )
        if is_settings_channel:
            note = "Android mode connected via macOS. Click Connect settings to edit."
        return {
            "id": f"bt:{addr or name}",
            "session_id": f"bt:{addr or name}",
            "model_id": model_id,
            "model": model_name,
            "connection": "bluetooth",
            "transport": "Bluetooth",
            "identity": addr or name,
            "battery": bt.get("battery"),
            "charging": False,
            "firmware": None,
            "config": "experimental" if experimental else "guide",
            "experimental": experimental,
            "guide_only": True,
            "active": False,
            "demo": False,
            "note": note,
            "bluetooth_name": name,
            "settings_channel": is_settings_channel,
        }

    def select(self, sid: str) -> dict[str, Any]:
        with self._lock:
            if sid in self._sessions:
                self._active_id = sid
            return self.list_devices(force=False)

    def active_session(self) -> Session:
        with self._lock:
            self._pick_active()
            if self._active_id is None or self._active_id not in self._sessions:
                raise DeviceError("No controllable GameSir controller is connected.")
            return self._sessions[self._active_id]

    # -- session operations ------------------------------------------------

    def state(self, sid: str | None = None) -> dict[str, Any]:
        with self._lock:
            if sid:
                self.select(sid)
            session = self.active_session()
            state = session.state()
            state["session_id"] = self._active_id
            state["demo"] = self._demo
            return state

    def apply(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            session = self.active_session()
            state = session.apply(patch)
            state["session_id"] = self._active_id
            state["demo"] = self._demo
            return state

    def test_vibration(self, left: int, right: int) -> dict[str, Any]:
        with self._lock:
            return self.active_session().test_vibration(left, right)

    def live(self) -> dict[str, Any]:
        with self._lock:
            if self._active_id is None:
                return {"available": False}
            session = self._sessions.get(self._active_id)
            if session is None:
                return {"available": False}
            data = session.live()
            return {"available": data is not None, "state": data}

    def _ds4(self) -> Ds4InputMonitor:
        if self._ds4_monitor is None:
            self._ds4_monitor = Ds4InputMonitor()
        return self._ds4_monitor

    def test_live(self, prefer_ds4: bool = False) -> dict[str, Any]:
        """Live input for the Test controller zone.

        Prefers the active session's own live stream; for input-only
        controllers (Bluetooth DualShock 4 mode) falls back to reading the
        standard DS4 HID input reports.  When viewing a guide-only Bluetooth
        device, ``prefer_ds4=True`` skips the active config session.
        """
        if not prefer_ds4:
            with self._lock:
                session = self._sessions.get(self._active_id) if self._active_id else None
                if session is not None and "live_input" in (session.info().get("capabilities") or []):
                    data = session.live()
                    if data is not None:
                        return {
                            "available": True,
                            "source": "session",
                            "name": session.info().get("model") or "Controller",
                            "state": data,
                        }
            if self._demo:
                return {"available": False, "error": "Demo controller has no live input on this connection"}
        if self._gamesir_hid_monitor is None:
            self._gamesir_hid_monitor = GameSirHidMonitor()
        if self._ds4_monitor is None:
            self._ds4_monitor = Ds4InputMonitor()
        active_ble = bool(self._active_id and str(self._active_id).startswith("nova2lite:ble:"))
        order = (
            [self._gamesir_hid_monitor, self._ds4_monitor]
            if (active_ble or prefer_ds4)
            else [self._ds4_monitor, self._gamesir_hid_monitor]
        )
        # If the active BLE session is in DS4 mode there is no GameSir HID
        # collection; the first monitor simply errors quickly and we try next.
        errors: list[str] = []
        for mon in order:
            data = mon.poll()
            if data is not None:
                source = "gamesir-hid" if mon is self._gamesir_hid_monitor else "ds4"
                return {
                    "available": True,
                    "source": source,
                    "name": mon.name or ("GameSir controller" if source == "gamesir-hid" else "DualShock 4 compatible controller"),
                    "state": data,
                }
            if getattr(mon, "error", None):
                errors.append(str(mon.error))
        return {
            "available": False,
            "error": errors[-1] if errors else "No live controller input available on this connection",
        }

    def backup(self) -> dict[str, Any]:
        with self._lock:
            return self.active_session().backup()

    def restore(self, backup: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            result = self.active_session().restore(backup)
            result["session_id"] = self._active_id
            result["demo"] = self._demo
            return result

    def reset_defaults(self) -> dict[str, Any]:
        with self._lock:
            state = self.active_session().reset_defaults()
            state["session_id"] = self._active_id
            state["demo"] = self._demo
            return state

    def switch_profile(self, slot: int) -> dict[str, Any]:
        with self._lock:
            state = self.active_session().switch_profile(slot)
            state["session_id"] = self._active_id
            state["demo"] = self._demo
            return state

    # -- Bluetooth ---------------------------------------------------------

    def scan_bluetooth(self, timeout: float = 6.0) -> list[dict[str, Any]]:
        try:
            devices = ble.scan_gcm(timeout=min(max(timeout, 2.0), 15.0))
            log.info("Bluetooth config scan returned %d device(s)", len(devices))
            for d in devices:
                if d.get("address"):
                    addr = str(d["address"])
                    name = str(d.get("name") or "")
                    self._ble_names[addr] = name
                    self._remember_ble(name, addr)
            return devices
        except Exception as exc:
            log.warning("Bluetooth config scan failed: %s", exc)
            raise DeviceError(str(exc)) from exc

    def connect_bluetooth(self, address: str = "", name: str = "") -> dict[str, Any]:
        address = (address or "").strip()
        name = (name or "").strip()
        if not address and name:
            address = self._ble_known.get(name, "")
            if address:
                self._ble_names[address] = name
            log.info("Bluetooth connect by name %r -> remembered %r", name, address)
        if not address:
            raise DeviceError(
                "No Bluetooth address remembered for this device. Disconnect it in "
                "System Settings → Bluetooth, keep Android mode (Home + A), then click "
                "Pair over Bluetooth and connect it from the scan list."
            )
        sid = f"nova2lite:ble:{address}"
        with self._lock:
            if sid in self._sessions:
                self._active_id = sid
                return self.state(sid)
        transport = None
        try:
            log.info("Connecting to Bluetooth controller %s (name=%r)", address, name or self._ble_names.get(address))
            transport = ble.BleGcmTransport(address)
            transport.open()
            session = Nova2LiteSession(
                transport,
                kind="ble",
                connection="bluetooth",
                identity=address,
            )
            device_name = name or self._ble_names.get(address)
            if device_name:
                session.display_name = device_name
            session._open_info()
        except Exception as exc:
            log.exception("Bluetooth connect to %s failed", address)
            if transport is not None:
                transport.close()
            msg = str(exc)
            if "Write Not Permitted" in msg or "write" in msg.lower():
                msg += (
                    " — if it is connected in System Settings → Bluetooth, disconnect/forget "
                    "it there and connect it from Pair over Bluetooth instead."
                )
            raise DeviceError(msg) from exc
        with self._lock:
            self._sessions[sid] = session
            self._manual.add(sid)
            self._active_id = sid
            if device_name:
                self._remember_ble(device_name, address)
            log.info("Bluetooth controller %s connected and identified", address)
            return self.state(sid)

    def disconnect_manual(self, sid: str) -> list[dict[str, Any]]:
        with self._lock:
            if sid in self._manual:
                self._manual.discard(sid)
                session = self._sessions.pop(sid, None)
                if session:
                    session.close()
                if self._active_id == sid:
                    self._active_id = None
                    self._pick_active()
            return self.list_devices(force=True)

    # -- system info / guides ---------------------------------------------

    def system_info(self) -> dict[str, Any]:
        with self._lock:
            return {
                "demo": self._demo,
                "warnings": list(self._warnings),
                "hid_available": self._hid_available,
                "hid_devices": _safe_usage_report(),
                "guide_ids": [m.id for m in registry.MODELS],
            }

    def guide(self, model_id: str | None = None) -> dict[str, Any]:
        if model_id == "unknown_gamesir":
            guide = registry.default_guide()
            model = {
                "id": "unknown_gamesir",
                "name": "Unknown GameSir controller",
                "family": "GameSir USB",
                "protocol": "unknown",
                "config": "experimental",
                "notes": [
                    "Experimental support: this GameSir product ID is not in the model table yet.",
                    "Use Test to check buttons and sticks, then file a GitHub issue with your debug log.",
                ],
                "guide": guide,
            }
            return {"model": model, "guide": guide}
        if model_id == "bluetooth_connected":
            guide = registry.default_guide()
            model = {
                "id": "bluetooth_connected",
                "name": "Bluetooth gamepad",
                "family": "Bluetooth HID",
                "protocol": "hid",
                "config": "guide",
                "notes": [
                    "This Bluetooth mode is input only. Use Test to check buttons and sticks.",
                    "For settings: Pair over Bluetooth in Android mode (Home + A) for Nova 2 Lite / Super Nova, or use the dongle / USB-C.",
                ],
                "guide": guide,
            }
            return {"model": model, "guide": guide}
        if model_id and model_id in registry.MODEL_BY_ID:
            model = registry.MODEL_BY_ID[model_id]
            return {"model": model.to_dict(), "guide": model.guide}
        return {"model": None, "guide": registry.default_guide()}

    def models(self) -> list[dict[str, Any]]:
        return [m.to_dict() for m in registry.MODELS]


def _safe_usage_report() -> str:
    try:
        return hid_usb.usage_page_report()
    except Exception as exc:
        return f"USB diagnostic unavailable: {exc}"

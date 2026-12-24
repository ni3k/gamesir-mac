"""Experimental sessions for GameSir controllers outside the full-support set."""

from __future__ import annotations

import logging
from typing import Any

from .. import registry
from ..protocols import register as reg
from .base import DeviceError, Session

log = logging.getLogger("gamesir_mac.experimental")


class RegisterSession(Session):
    """Experimental read-only session over GameSir's 0x0F register protocol.

    Supported today: identification, firmware version, live input state,
    battery (from live state) and vibration test.  Settings editing is left
    read-only until the model-specific profile maps are verified on hardware.
    """

    def __init__(
        self,
        transport: Any,
        model: registry.ModelInfo,
        *,
        connection: str = "wired",
        identity: str = "",
        transport_name: str = "USB HID 0xFFF0 (0x0F register protocol)",
    ):
        self.transport = transport
        self.model = model
        self.model_id = model.id
        self.connection = connection
        self.identity = identity
        self.transport_name = transport_name
        self._firmware: str | None = None
        self._dongle_firmware: str | None = None
        self._battery: int | None = None
        self._charging = False
        self._last_state: dict[str, Any] | None = None

    def close(self) -> None:
        try:
            self.transport.close()
        except Exception:
            pass

    def probe(self) -> bool:
        """Read firmware and try to start the live state stream."""
        ok = False
        try:
            fw = self.transport.read_fw_version()
            self._firmware = fw.get("firmware") or None
            self._dongle_firmware = fw.get("dongle") or None
            ok = True
            log.info(
                "%s experimental firmware: %s%s",
                self.model.name,
                self._firmware or "?",
                f" (dongle {self._dongle_firmware})" if self._dongle_firmware else "",
            )
        except Exception as exc:
            log.debug("%s firmware probe failed: %s", self.model.name, exc)
        try:
            raw = self.transport.poll_state(0.3)
            if raw:
                self._absorb_state(raw)
                ok = True
        except Exception as exc:
            log.debug("%s state probe failed: %s", self.model.name, exc)
        return ok

    def _absorb_state(self, raw: bytes | None) -> dict[str, Any] | None:
        if not raw:
            return None
        state = reg.parse_state(raw)
        if state is not None:
            self._last_state = state
            if state.get("battery") is not None:
                self._battery = int(state["battery"])
            self._charging = bool(state.get("charging"))
        return state

    def info(self) -> dict[str, Any]:
        caps = ["experimental", "vibration", "live_input"]
        return {
            "id": f"experimental:{self.model_id}:{self.identity}",
            "model_id": self.model_id,
            "model": self.model.name,
            "family": self.model.family,
            "connection": self.connection,
            "transport": self.transport_name,
            "identity": self.identity,
            "battery": self._battery,
            "charging": self._charging,
            "firmware": self._firmware,
            "firmware_raw": self._firmware,
            "dongle_firmware": self._dongle_firmware,
            "config": "experimental",
            "experimental": True,
            "protocol": self.model.protocol,
            "capabilities": caps,
            "notes": list(self.model.notes),
            "guide": self.model.guide,
        }

    def schema(self) -> dict[str, Any]:
        return {
            "groups": [
                {
                    "id": "experimental",
                    "title": "Experimental support",
                    "type": "experimental",
                    "note": (
                        "This controller is detected over GameSir's 0x0F register protocol. "
                        "Firmware, live Test and vibration test are enabled as an experiment; "
                        "settings editing is not available yet. Please report what works or "
                        "fails on GitHub with your debug log."
                    ),
                    "actions": ["vibration_test"],
                }
            ]
        }

    def state(self) -> dict[str, Any]:
        info = self.info()
        return {
            "info": info,
            "settings": {},
            "schema": self.schema(),
            "capabilities": info["capabilities"],
        }

    def apply(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not patch:
            return self.state()
        raise DeviceError(
            "Experimental controller support is read-only for now. "
            "Please open a GitHub issue with your debug log so this model can be added."
        )

    def test_vibration(self, left: int, right: int) -> dict[str, Any]:
        for name, val in (("left", left), ("right", right)):
            if not 0 <= int(val) <= 100:
                raise DeviceError(f"vibration {name} must be 0-100")
        try:
            self.transport.vibrate(
                round(int(left) * 255 / 100),
                round(int(right) * 255 / 100),
            )
        except Exception as exc:
            raise DeviceError(f"Vibration test failed: {exc}") from exc
        return {"ok": True, "left": int(left), "right": int(right)}

    def live(self) -> dict[str, Any] | None:
        try:
            raw = self.transport.poll_state(0.03)
        except Exception as exc:
            log.debug("%s live poll failed: %s", self.model.name, exc)
            return self._last_state
        state = self._absorb_state(raw)
        if state is not None and self._firmware:
            state["firmware"] = self._firmware
        return state or self._last_state

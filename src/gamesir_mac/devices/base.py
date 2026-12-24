"""Device session interface shared by real controllers and simulators."""

from __future__ import annotations

from typing import Any


class DeviceError(RuntimeError):
    """A recoverable controller/protocol problem with a user-facing message."""


class Session:
    model_id: str = "unknown"
    connection: str = "unknown"
    transport_name: str = "unknown"
    identity: str = ""

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        pass

    # -- info / settings ---------------------------------------------------

    def info(self) -> dict[str, Any]:
        raise NotImplementedError

    def state(self) -> dict[str, Any]:
        """Return {\"info\", \"settings\", \"schema\", \"capabilities\"}."""
        raise NotImplementedError

    def apply(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Apply a nested settings patch (same shape as state()['settings'])."""
        raise NotImplementedError

    def test_vibration(self, left: int, right: int) -> dict[str, Any]:
        raise DeviceError("Vibration test is not supported on this connection")

    def live(self) -> dict[str, Any] | None:
        return None

    def backup(self) -> dict[str, Any]:
        raise DeviceError("Backup is not supported on this connection")

    def restore(self, backup: dict[str, Any]) -> dict[str, Any]:
        raise DeviceError("Restore is not supported on this connection")

    def reset_defaults(self) -> dict[str, Any]:
        raise DeviceError("Factory reset is not supported on this connection")

    def switch_profile(self, slot: int) -> dict[str, Any]:
        raise DeviceError("Profiles are not supported on this connection")

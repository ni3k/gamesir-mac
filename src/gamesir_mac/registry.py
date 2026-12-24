"""Known GameSir controllers, their USB IDs and how to connect them on a Mac.

The product-ID table is assembled from GameSir Connect 1.14.5 (the Windows
Electron app), the public reverse-engineering notes listed in docs/SOURCES.md,
and the controller manuals.  It is intentionally conservative: an ID we are not
sure about is described as a family or marked unconfirmed rather than silently
mapped to the wrong model.

Protocol facts only are used here; no GameSir code or assets are included.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

GAMESIR_VID = 0x3537


@dataclass(frozen=True)
class Mode:
    """A USB identity (or Bluetooth name) for a controller."""

    pid: int
    connection: str  # "wired" | "dongle"
    label: str
    usage_page: int | None = None


@dataclass(frozen=True)
class ModelInfo:
    id: str
    name: str
    family: str
    protocol: str  # "supernova" | "gcm" | "register" | "gip" | "unknown"
    config: str  # "full" | "experimental" | "guide"
    modes: tuple[Mode, ...] = ()
    bluetooth_names: tuple[str, ...] = ()
    bluetooth_pids: tuple[tuple[int, int], ...] = ()
    capabilities: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    guide: dict[str, Any] = field(default_factory=dict)
    aliases: tuple[str, ...] = ()

    def pids(self) -> list[int]:
        return [m.pid for m in self.modes]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "family": self.family,
            "protocol": self.protocol,
            "config": self.config,
            "modes": [
                {
                    "pid": m.pid,
                    "connection": m.connection,
                    "label": m.label,
                    "usage_page": m.usage_page,
                }
                for m in self.modes
            ],
            "bluetooth_names": list(self.bluetooth_names),
            "bluetooth_pids": [
                {"vid": v, "pid": p} for v, p in self.bluetooth_pids
            ],
            "capabilities": list(self.capabilities),
            "notes": list(self.notes),
            "guide": self.guide,
            "aliases": list(self.aliases),
        }


def _guide(
    *,
    bluetooth: dict[str, Any] | None = None,
    wired: dict[str, Any] | None = None,
    dongle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if wired:
        out["wired"] = wired
    if dongle:
        out["dongle"] = dongle
    if bluetooth:
        out["bluetooth"] = bluetooth
    return out


def _step(*lines: str) -> list[str]:
    return list(lines)


MAC_GAMEPAD_NOTE = (
    "macOS natively reads controllers that present themselves as a Switch Pro "
    "Controller, a DualShock 4, or a Bluetooth Xbox controller. A green "
    "PC/Xbox (XInput) identity over USB normally has no macOS driver; Steam "
    "brings its own Xbox driver, other games do not."
)

MODELS: tuple[ModelInfo, ...] = (
    ModelInfo(
        id="supernova",
        name="Super Nova",
        aliases=("Nova Pro", "NovaPro", "T4NPro"),
        family="T4NPro",
        protocol="supernova",
        config="full",
        modes=(
            Mode(0x100E, "wired", "Wired (XInput / Xbox mode)"),
            Mode(0x103E, "dongle", "2.4 GHz dongle (shares ID with Tarantula Pro)"),
        ),
        bluetooth_names=("Wireless Controller", "Pro Controller", "GameSir-Nova Pro"),
        bluetooth_pids=((0x054C, 0x09CC),),
        capabilities=(
            "deadzones",
            "remap",
            "vibration",
            "lighting",
            "battery",
            "backup",
        ),
        notes=(
            "Settings: 2.4 GHz dongle, or Bluetooth Android mode (GameSir-Nova Pro via Pair over Bluetooth).",
            "0x103E dongle ID is shared with Tarantula Pro; the app verifies the device before writing.",
        ),
        guide=_guide(
            dongle={
                "title": "2.4 GHz dongle · settings + play",
                "steps": [
                    "Switch the controller to 2.4 GHz and plug the receiver into the Mac.",
                    "Turn the pad on and wait for it to link.",
                    "Open GameSir Mac — settings are ready.",
                ],
                "names": ["3537:103E"],
                "mac_notes": "For native games outside Steam, use Bluetooth DS4/Switch mode.",
            },
            bluetooth={
                "title": "Bluetooth · play + settings",
                "steps": [
                    "Play: switch to Bluetooth, hold Home + B until 2–4 flash, then pair “Wireless Controller” in System Settings → Bluetooth.",
                    "Switch mode: hold Home + Y and pair “Pro Controller”.",
                    "Settings: hold Home + A until 3–4 flash, then click Pair over Bluetooth and pick “GameSir-Nova Pro”. Don’t pair it in System Settings first.",
                ],
                "names": ["Wireless Controller", "Pro Controller", "GameSir-Nova Pro"],
                "mac_notes": "DS4 mode supports triggers, rumble and auto-reconnect.",
            },
            wired={
                "title": "USB-C · play + charge",
                "steps": [
                    "Plug a data USB-C cable into the Mac.",
                    "Cold plug appears as DualShock 4; XInput mode needs Steam.",
                    "For settings on macOS, use the dongle or Bluetooth Android mode.",
                ],
                "names": ["054C:09CC", "3537:100E"],
            },
        ),
    ),
    ModelInfo(
        id="nova2lite",
        name="Nova 2 Lite",
        aliases=("T4N2", "Nova 2 Lite"),
        family="T4N2",
        protocol="gcm",
        config="full",
        modes=(
            Mode(0x100F, "wired", "USB-C cable (green PC mode)", 0xFF7A),
            Mode(0x1098, "dongle", "2.4 GHz dongle (green PC mode)", 0xFF7A),
            Mode(0x2106, "dongle", "Dongle with no controller linked", 0xFF7A),
        ),
        bluetooth_names=("GameSir-Nova 2 Lite", "GameSir-Nova 2 Lite_*"),
        capabilities=(
            "deadzones",
            "features",
            "remap",
            "vibration",
            "lighting",
            "quick_trigger",
            "profiles",
            "battery",
            "backup",
            "live_input",
            "bluetooth_config",
        ),
        notes=(
            "View + Menu cycles green (PC), red (Switch), blue (DualShock 4).",
            "Never flash firmware meant for another Nova model.",
        ),
        guide=_guide(
            wired={
                "title": "USB-C · settings + play",
                "steps": [
                    "Plug in USB-C and hold View + Menu 2 s until the light is green.",
                    "Change settings here.",
                    "For native games, press View + Menu again for blue (DualShock 4) or red (Switch).",
                ],
                "names": ["3537:100F"],
                "mac_notes": "Green mode needs Steam for non-Steam games.",
            },
            dongle={
                "title": "2.4 GHz dongle",
                "steps": [
                    "Plug in the receiver, turn the pad on, hold View + Menu until green.",
                    "Settings are ready here.",
                ],
                "names": ["3537:1098"],
                "mac_notes": "Use blue/red mode for native games.",
            },
            bluetooth={
                "title": "Bluetooth",
                "steps": [
                    "Settings: off + hold Home + A 2 s (yellow), click Pair over Bluetooth and pick “GameSir-Nova 2 Lite_xxxx”.",
                    "Play: pair “GameSir-Nova 2 Lite” in System Settings → Bluetooth.",
                ],
                "names": ["GameSir-Nova 2 Lite_xxxx", "GameSir-Nova 2 Lite"],
                "mac_notes": "Paired controllers reconnect automatically.",
            },
        ),
    ),
    ModelInfo(
        id="nova_lite",
        name="Nova Lite (original)",
        aliases=("T4N lite",),
        family="T4N lite",
        protocol="unknown",
        config="experimental",
        bluetooth_names=("Pro Controller", "Wireless Controller", "Gamesir-Nova Lite"),
        notes=(
            "Different hardware and firmware from the Nova 2 Lite — do not "
            "cross-flash firmware.",
        ),
        guide=_guide(
            bluetooth={
                "title": "Bluetooth — pick a mode the Mac understands",
                "steps": [
                    "With the controller off, hold Y + Home for Switch mode (shows as “Pro Controller”).",
                    "Or hold B + Home for PC mode (shows as “Wireless Controller”, a DualShock 4).",
                    "Or hold A + Home for Android mode (shows as “Gamesir-Nova Lite”).",
                    "Pair in System Settings → Bluetooth; macOS reconnects automatically afterwards.",
                ],
                "names": ["Pro Controller", "Wireless Controller", "Gamesir-Nova Lite"],
                "mac_notes": "Switch mode and DS4 (PC) mode are both natively read by macOS.",
            },
            wired={
                "title": "USB-C cable",
                "steps": [
                    "Plug the controller into the MacBook with a data cable.",
                    "If macOS does not see it, try holding View + Menu for 2 seconds to switch input mode.",
                ],
                "names": ["GameSir Nova Lite"],
                "mac_notes": "Experimental support: Test controller and connection help are available. Settings for the original Nova Lite are not reverse engineered yet.",
            },
        ),
    ),
    ModelInfo(
        id="cyclone2",
        name="Cyclone 2",
        aliases=("C2",),
        family="C2",
        protocol="register",
        config="experimental",
        modes=(
            Mode(0x101D, "wired", "Wired"),
            Mode(0x1053, "wired", "Wired (after firmware-library image)"),
            Mode(0x100B, "dongle", "2.4 GHz dongle"),
            Mode(0x102A, "dongle", "2.4 GHz dongle"),
            Mode(0x0575, "wired", "Extras / keyboard-macro mode"),
        ),
        bluetooth_names=("Pro Controller", "Wireless Controller"),
        capabilities=("connection_help",),
        notes=(
            "Experimental support: detects the controller, reads firmware, "
            "streams live input and tests vibration over the 0x0F register "
            "protocol (wired/dongle). Full settings editing is still in progress.",
        ),
        guide=_guide(
            bluetooth={
                "title": "Bluetooth — Switch or DS4 mode",
                "steps": [
                    "Use the mode pair your manual gives for Switch or DS4/PlayStation mode.",
                    "Pair “Pro Controller” or “Wireless Controller” in System Settings → Bluetooth.",
                    "macOS reconnects it automatically once paired.",
                ],
                "names": ["Pro Controller", "Wireless Controller"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
            wired={
                "title": "USB-C cable / 2.4 GHz dongle",
                "steps": [
                    "Plug the controller or dongle directly into the MacBook.",
                    "If you only need to play and not configure, use Switch or DS4 mode over Bluetooth for native macOS support.",
                    "For Steam games, the green Xbox mode works because Steam supplies the controller driver.",
                ],
                "names": ["GameSir Cyclone 2", "3537:101D", "3537:100B"],
                "mac_notes": "Do not use GameSir Connect's firmware updater through a VM or Wine.",
            },
        ),
    ),
    ModelInfo(
        id="g7pro8k",
        name="G7 Pro 8K",
        aliases=("G7 Pro CE", "G7Pro"),
        family="G7Pro",
        protocol="register",
        config="experimental",
        modes=(
            Mode(0x1032, "wired", "Wired"), Mode(0x1033, "dongle", "Dongle"),
            Mode(0x1034, "wired", "Wired"), Mode(0x1035, "dongle", "Dongle"),
            Mode(0x10B7, "wired", "Wired (Gold)"), Mode(0x10B9, "dongle", "Dongle (Gold)"),
            Mode(0x10C5, "wired", "Wired (Aimlabs)"), Mode(0x10C6, "dongle", "Dongle (Aimlabs)"),
            Mode(0x10C7, "wired", "Wired (Nioh)"), Mode(0x10C8, "dongle", "Dongle (Nioh)"),
            Mode(0x10C9, "wired", "Wired"), Mode(0x10CA, "dongle", "Dongle"),
            Mode(0x10CB, "wired", "Wired"), Mode(0x10CC, "dongle", "Dongle"),
            Mode(0x10CD, "wired", "Wired"), Mode(0x10CE, "dongle", "Dongle"),
            Mode(0x10FB, "wired", "Wired"), Mode(0x10FC, "dongle", "Dongle"),
            Mode(0x10FD, "wired", "Wired"), Mode(0x10FE, "dongle", "Dongle"),
        ),
        capabilities=("connection_help",),
        notes=("Wired/dongle configuration uses the 0x0F register protocol on usage page 0xFFF0.",),
        guide=_guide(
            wired={
                "title": "Wired / dongle",
                "steps": [
                    "Plug the controller or its 2.4 GHz receiver directly into the MacBook.",
                    "On macOS, standard XInput has no system driver; use Steam for Xbox-style games or Bluetooth for native games.",
                ],
                "names": ["GameSir G7 Pro", "3537:1032"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
            bluetooth={
                "title": "Bluetooth",
                "steps": [
                    "Pair the controller in System Settings → Bluetooth.",
                ],
                "names": ["GameSir G7 Pro"],
                "mac_notes": "Pairing details vary by G7 Pro edition; check the quick-start card.",
            },
        ),
    ),
    ModelInfo(
        id="g7pro_xbox",
        name="G7 Pro XBox",
        family="G7ProXBox",
        protocol="gip",
        config="experimental",
        modes=(
            Mode(0x10BA, "wired", "App mode (Xbox GIP)"),
            Mode(0x10BB, "dongle", "2.4 GHz dongle (Xbox GIP)"),
            Mode(0x1022, "dongle", "Plain HID fallback"),
        ),
        bluetooth_pids=((0x045E, 0x02FD),),
        bluetooth_names=("Xbox Wireless Controller",),
        capabilities=("connection_help",),
        notes=(
            "Xbox-licensed controller configured with GameSir Nexus (GIP), "
            "not GameSir Connect. On macOS the dongle drops to plain HID "
            "about a second after linking.",
        ),
        guide=_guide(
            bluetooth={
                "title": "Bluetooth — real Xbox controller mode",
                "steps": [
                    "Set the mode switch to Bluetooth and hold the pairing button until the Xbox light blinks.",
                    "Hold B + Xbox for about 5 seconds. The light turns off briefly and comes back on.",
                    "Pair in System Settings → Bluetooth; macOS now lists it as an Xbox controller with rumble.",
                ],
                "names": ["Xbox Wireless Controller", "GameSir G7 Pro"],
                "mac_notes": "This hidden mode makes macOS treat the G7 Pro as a genuine Bluetooth Xbox controller.",
            },
            wired={
                "title": "USB-C cable / dongle",
                "steps": [
                    "Plug the controller or dongle into the MacBook.",
                    "For native games, prefer the Bluetooth Xbox mode above; wired/dongle Xbox mode is primarily for Windows.",
                ],
                "names": ["3537:10BA", "3537:10BB", "3537:1022"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="tarantula_pro",
        name="Tarantula Pro",
        aliases=("T3 Pro", "T3Pro"),
        family="T3Pro",
        protocol="unknown",
        config="experimental",
        modes=(
            Mode(0x1050, "wired", "Wired"),
            Mode(0x103E, "dongle", "2.4 GHz dongle (shared ID with Super Nova)"),
        ),
        capabilities=("connection_help",),
        notes=(
            "Dongle PID 0x103E is shared with the Super Nova; GameSir Mac "
            "queries the device type before configuring a Super Nova and "
            "refuses a Tarantula Pro.",
        ),
        guide=_guide(
            wired={
                "title": "Wired / dongle",
                "steps": [
                    "Plug the controller or dongle into the MacBook.",
                    "Use Bluetooth Switch/DS4 mode (if available) for native macOS games.",
                ],
                "names": ["3537:1050", "GameSir-Dongle"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="tarantula_ce",
        name="Tarantula CE",
        aliases=("T3CE",),
        family="T3CE",
        protocol="register",
        config="experimental",
        modes=(
            Mode(0x090D, "wired", "Wired"),
            Mode(0x103D, "wired", "Wired (PC mode)"),
        ),
        capabilities=("connection_help",),
        guide=_guide(
            wired={
                "title": "Wired",
                "steps": [
                    "Plug into the MacBook with a data cable.",
                    "Use Bluetooth Switch/DS4 mode if the game does not run through Steam.",
                ],
                "names": ["3537:090D", "3537:103D"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="t3xs",
        name="T3XS",
        family="T3XS",
        protocol="unknown",
        config="experimental",
        modes=(
            Mode(0x105A, "wired", "Wired"),
            Mode(0x10BE, "dongle", "2.4 GHz dongle"),
        ),
        capabilities=("connection_help",),
        guide=_guide(
            wired={
                "title": "Wired / dongle",
                "steps": ["Plug into the MacBook; use Bluetooth DS4/Switch mode for native games."],
                "names": ["3537:105A", "3537:10BE"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="nova_vision",
        name="Nova Vision (N2S)",
        aliases=("N2S",),
        family="N2S",
        protocol="unknown",
        config="experimental",
        modes=(
            Mode(0x1141, "wired", "Wired"),
            Mode(0x10BD, "dongle", "2.4 GHz dongle"),
        ),
        capabilities=("connection_help",),
        notes=("The internal name N2S in GameSir Connect 1.14.5 is Nova Vision, not the Super Nova.",),
        guide=_guide(
            wired={
                "title": "Wired / dongle",
                "steps": ["Plug into the MacBook; for native macOS games prefer Bluetooth DS4/Switch mode."],
                "names": ["3537:1141", "3537:10BD"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="k2",
        name="K2 8K",
        family="K2",
        protocol="register",
        config="experimental",
        modes=(
            Mode(0x108E, "wired", "Wired"),
            Mode(0x109F, "dongle", "Dongle"),
        ),
        capabilities=("connection_help",),
        notes=("Newer reports also list 108E/109F as Cyclone 3; identify by the product string.",),
        guide=_guide(
            wired={
                "title": "Wired / dongle",
                "steps": ["Plug into the MacBook; use Steam or Bluetooth for macOS game input."],
                "names": ["3537:108E", "3537:109F"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="tegenaria_lite",
        name="Tegenaria Lite",
        aliases=("T3Lite",),
        family="T3Lite",
        protocol="register",
        config="experimental",
        modes=(Mode(0x1093, "wired", "Wired"),),
        capabilities=("connection_help",),
        guide=_guide(
            wired={
                "title": "Wired",
                "steps": ["Plug into the MacBook with a data cable."],
                "names": ["3537:1093"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
    ModelInfo(
        id="g7se",
        name="G7 SE / HE",
        family="G7SE",
        protocol="gip",
        config="experimental",
        modes=(
            Mode(0x1010, "wired", "Wired (Xbox)"),
            Mode(0x1069, "wired", "Wired (GIP app mode)"),
            Mode(0x1082, "wired", "Wired (HID fallback)"),
            Mode(0x10A0, "wired", "Wired (Xbox 360)"),
        ),
        capabilities=("connection_help",),
        notes=("Configured with GameSir Nexus over Xbox GIP; no HID settings channel.",),
        guide=_guide(
            wired={
                "title": "Wired",
                "steps": [
                    "Plug into the MacBook with a data cable.",
                    "Xbox-licensed G7 SE/HE is mainly for Xbox/Windows; macOS native gamepad support is limited — use a Switch/DS4-mode GameSir controller or Steam.",
                ],
                "names": ["GameSir-G7 SE/HE Controller for Xbox", "3537:1010"],
                "mac_notes": MAC_GAMEPAD_NOTE,
            },
        ),
    ),
)

MODEL_BY_ID = {m.id: m for m in MODELS}

# PIDs that can be claimed by more than one model.  The app resolves these by
# asking the device (Super Nova device type) or by the HID usage page.
AMBIGUOUS_PIDS: dict[int, tuple[str, ...]] = {
    0x103E: ("supernova", "tarantula_pro"),
}

_PID_INDEX: dict[int, list[tuple[str, Mode]]] = {}
for _model in MODELS:
    for _mode in _model.modes:
        _PID_INDEX.setdefault(_mode.pid, []).append((_model.id, _mode))


def find_models_for_pid(pid: int) -> list[tuple[ModelInfo, Mode]]:
    return [(MODEL_BY_ID[mid], mode) for mid, mode in _PID_INDEX.get(pid, [])]


def find_models_for_bluetooth_name(name: str | None) -> list[ModelInfo]:
    if not name:
        return []
    low = name.strip().lower()
    matches: list[ModelInfo] = []
    for model in MODELS:
        for pat in model.bluetooth_names:
            if pat.endswith("*"):
                if low.startswith(pat[:-1].lower()):
                    matches.append(model)
                    break
            elif low == pat.lower():
                matches.append(model)
                break
    return matches


def identify_usb(vid: int, pid: int, product: str | None = None) -> dict[str, Any]:
    """Describe a USB HID identity.

    Returns ``{"models": [...], "ambiguous": bool, "unknown": bool}``.
    Model *names* in the product string are used to resolve known shared PIDs.
    """
    if vid == 0x054C and pid == 0x09CC:
        return {
            "models": ["supernova", "nova2lite"],
            "ambiguous": True,
            "unknown": False,
            "note": "DualShock 4 identity used by GameSir pads in DS4/blue mode (input-only).",
        }
    if vid == 0x045E and pid == 0x02FD:
        return {
            "models": ["g7pro_xbox"],
            "ambiguous": False,
            "unknown": False,
            "note": "Xbox Bluetooth Gamepad identity.",
        }
    if vid != GAMESIR_VID:
        return {"models": [], "ambiguous": False, "unknown": True}
    candidates = [mid for mid, _mode in _PID_INDEX.get(pid, [])]
    unique = list(dict.fromkeys(candidates))
    if len(unique) > 1 and product:
        pl = product.lower()
        if "nova" in pl or "super" in pl or "dongle" in pl and "t3" not in pl:
            # "GameSir-Dongle" really is ambiguous; product strings rarely help.
            if "super" in pl or "nova" in pl:
                unique = [m for m in unique if m in ("supernova",) ] or unique
        if "tarantula" in pl or "t3" in pl:
            unique = [m for m in unique if m == "tarantula_pro"] or unique
    return {
        "models": unique,
        "ambiguous": len(unique) > 1,
        "unknown": len(unique) == 0,
        "note": "Shared product ID — device is asked to identify itself." if len(unique) > 1 else None,
    }


def get_guide(model_id: str) -> dict[str, Any]:
    model = MODEL_BY_ID.get(model_id)
    return dict(model.guide) if model else {}


def default_guide() -> dict[str, Any]:
    return _guide(
        bluetooth={
            "title": "Any GameSir controller over Bluetooth",
            "steps": [
                "Turn the controller off, then hold the mode button pair from its manual while pressing Home.",
                "Pick the mode whose name macOS knows: “Pro Controller” (Switch), “Wireless Controller” (DualShock 4/PC) or a Bluetooth Xbox controller.",
                "Open System Settings → Bluetooth and connect the controller.",
                "Once paired, macOS reconnects it automatically whenever it wakes up.",
            ],
            "names": ["Pro Controller", "Wireless Controller", "Xbox Wireless Controller"],
            "mac_notes": MAC_GAMEPAD_NOTE,
        },
        wired={
            "title": "Any GameSir controller over USB",
            "steps": [
                "Use a data-capable USB-C cable and plug it directly into the MacBook.",
                "Check System Settings → Game Controllers to see whether macOS recognized it.",
                "If it is not listed, the controller is in an Xbox/XInput mode. Switch it to Switch or DS4 mode, or use Bluetooth.",
            ],
            "names": ["3537:xxxx (GameSir)"],
            "mac_notes": MAC_GAMEPAD_NOTE,
        },
    )

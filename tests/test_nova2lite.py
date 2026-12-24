import unittest

from gamesir_mac.devices.base import DeviceError
from gamesir_mac.devices.nova2lite import BACKUP_FORMAT, Nova2LiteSession
from gamesir_mac.simulator import SimGcmTransport


def usb_session():
    return Nova2LiteSession(SimGcmTransport("usb"), kind="usb", connection="wired", identity="3537:100F")


def ble_session():
    return Nova2LiteSession(SimGcmTransport("ble"), kind="ble", connection="bluetooth", identity="AA:BB:CC:DD:EE:FF")


class Nova2LiteUsbTests(unittest.TestCase):
    def test_info(self):
        s = usb_session()
        info = s.info()
        self.assertEqual(info["model_id"], "nova2lite")
        self.assertEqual(info["firmware"], "8201")
        self.assertEqual(info["battery"], 82)
        self.assertFalse(info["charging"])
        self.assertEqual(info["gcm_version"], "2.4")
        self.assertIn("live_input", info["capabilities"])
        self.assertNotIn("profiles", info["capabilities"])

    def test_read_defaults(self):
        state = usb_session().state()
        s = state["settings"]
        self.assertEqual(s["deadzones"]["ls_inner"], 5)
        self.assertEqual(s["deadzones"]["ls_outer"], 0)
        self.assertEqual(s["deadzones"]["lt_back"], 95)
        self.assertFalse(s["features"]["INVERT_LEFT_X"])
        self.assertTrue(s["features"]["AUTO_POWER_ON_DOCK"])
        self.assertEqual(s["vibration"]["left_grip"], 75)
        self.assertEqual(s["light"]["home_rgb"], [255, 255, 255])
        self.assertEqual(s["remap"]["A"], [])
        self.assertEqual(s["quick_trigger"], {"left": False, "right": False})
        self.assertNotIn("profiles", s)
        # USB-only fields are marked disabled in the schema.
        fields = {f["path"]: f for g in state["schema"]["groups"] if g["id"] == "features" for f in g["fields"]}
        self.assertTrue(fields["features.SWAP_STICKS"].get("disabled"))
        self.assertFalse(fields["features.INVERT_LEFT_X"].get("disabled", False))

    def test_apply_all_sections_and_verify(self):
        session = usb_session()
        session.state()
        state = session.apply({
            "deadzones": {"ls_inner": 8, "rs_outer": 12, "lt_front": 7},
            "features": {"INVERT_LEFT_X": True, "DPAD_DIAGONAL_LOCK": True},
            "vibration": {"left_grip": 50, "right_grip": 25},
            "light": {"home_rgb": [255, 40, 40], "effect": 1},
            "remap": {"A": ["B", "X"], "L4": ["A"]},
            "quick_trigger": {"left": True},
        })
        s = state["settings"]
        self.assertEqual(s["deadzones"]["ls_inner"], 8)
        self.assertEqual(s["deadzones"]["rs_outer"], 12)
        self.assertEqual(s["deadzones"]["lt_front"], 7)
        self.assertTrue(s["features"]["INVERT_LEFT_X"])
        self.assertTrue(s["features"]["DPAD_DIAGONAL_LOCK"])
        self.assertEqual(s["vibration"]["left_grip"], 50)
        self.assertEqual(s["vibration"]["right_grip"], 25)
        self.assertEqual(s["light"]["home_rgb"], [255, 40, 40])
        self.assertEqual(s["remap"]["A"], ["B", "X"])
        self.assertEqual(s["remap"]["L4"], ["A"])
        self.assertEqual(s["quick_trigger"], {"left": True, "right": False})
        # Reset remap back to default.
        s = session.apply({"remap": {"A": []}})["settings"]
        self.assertEqual(s["remap"]["A"], [])

    def test_readonly_feature_and_outer_deadzone_are_refused(self):
        session = usb_session()
        session.state()
        with self.assertRaises(DeviceError):
            session.apply({"features": {"SWAP_STICKS": True}})
        with self.assertRaises(DeviceError):
            session.apply({"deadzones": {"ls_outer": 30}})
        with self.assertRaises(DeviceError):
            session.apply({"deadzones": {"ls_inner": 101}})

    def test_vibration_test_and_live_state(self):
        session = usb_session()
        self.assertEqual(session.test_vibration(30, 60), {"ok": True, "left": 30, "right": 60})
        live = session.live()
        self.assertIsNotNone(live)
        self.assertIn("buttons", live)
        self.assertIn("sticks", live)
        self.assertEqual(live["firmware"], "8201")
        self.assertTrue(live["valid_checksum"])
        # Polling again keeps returning a state report.
        self.assertIsNotNone(session.live())

    def test_backup_restore_reset(self):
        session = usb_session()
        original = session.state()["settings"]
        backup = session.backup()
        self.assertEqual(backup["format"], BACKUP_FORMAT)
        session.apply({
            "deadzones": {"ls_inner": 15},
            "light": {"home_rgb": [1, 2, 3]},
            "remap": {"A": ["Y"]},
            "quick_trigger": {"right": True},
        })
        self.assertNotEqual(session.state()["settings"], original)
        result = session.restore(backup)
        restored = result["state"]["settings"]
        self.assertEqual(restored["deadzones"]["ls_inner"], 5)
        self.assertEqual(restored["light"]["home_rgb"], [255, 255, 255])
        self.assertEqual(restored["remap"]["A"], [])
        self.assertFalse(restored["quick_trigger"]["right"])
        # Factory reset also returns the defaults.
        session.apply({"light": {"home_rgb": [9, 9, 9]}})
        state = session.reset_defaults()
        self.assertEqual(state["settings"]["light"]["home_rgb"], [255, 255, 255])


class Nova2LiteBleTests(unittest.TestCase):
    def test_ble_capabilities_and_fields(self):
        s = ble_session()
        state = s.state()
        self.assertEqual(state["info"]["connection"], "bluetooth")
        self.assertIn("profiles", state["settings"])
        self.assertEqual(state["settings"]["profiles"]["total"], 4)
        self.assertEqual(state["settings"]["general"]["auto_sleep"], 10)
        self.assertEqual(set(state["settings"]["remap"]), {"L4", "R4"})
        # Features editable over Bluetooth.
        fields = {f["path"]: f for g in state["schema"]["groups"] if g["id"] == "features" for f in g["fields"]}
        self.assertFalse(fields["features.SWAP_STICKS"].get("disabled", False))

    def test_ble_apply_mapping_profiles_sleep(self):
        s = ble_session()
        s.state()
        state = s.apply({
            "deadzones": {"ls_anti": 20},
            "features": {"SWAP_STICKS": True},
            "remap": {"L4": ["B"], "R4": ["Disabled"]},
            "general": {"auto_sleep": 25},
        })
        st = state["settings"]
        self.assertEqual(st["deadzones"]["ls_anti"], 20)
        self.assertTrue(st["features"]["SWAP_STICKS"])
        self.assertEqual(st["remap"]["L4"], ["B"])
        self.assertEqual(st["remap"]["R4"], ["Disabled"])
        self.assertEqual(st["general"]["auto_sleep"], 25)
        state = s.switch_profile(2)
        self.assertEqual(state["settings"]["profiles"]["current"], 2)
        # Reset L4 back to default.
        state = s.apply({"remap": {"L4": []}})
        self.assertEqual(state["settings"]["remap"]["L4"], [])
        # Only L4/R4 can be remapped over BLE.
        with self.assertRaises(DeviceError):
            s.apply({"remap": {"A": ["B"]}})
        with self.assertRaises(DeviceError):
            s.switch_profile(1) if False else s.apply({"remap": {"R4": ["L4"]}})

    def test_ble_live_state(self):
        session = ble_session()
        live = session.live()
        self.assertIsNotNone(live)
        self.assertIn("sticks", live)
        self.assertTrue(live["valid_checksum"])


class SuperNovaBleTests(unittest.TestCase):
    def _session(self):
        t = SimGcmTransport("ble", supernova=True)
        s = Nova2LiteSession(t, kind="ble", connection="bluetooth", identity="CDC2AC91-TEST")
        s.display_name = "GameSir-Nova Pro"
        return s, t

    def test_info_firmware_and_battery_from_real_capture(self):
        s, _t = self._session()
        info = s.info()
        self.assertEqual(info["model"], "Super Nova")
        self.assertEqual(info["firmware"], "1.13")
        self.assertEqual(info["firmware_raw"], "0d01")
        self.assertEqual(info["hardware_version"], "1.0")
        self.assertEqual(info["radio_version"], "5.0")
        self.assertEqual(info["gcm_version"], "2.0")
        self.assertIsNone(info["battery"])

    def test_strip_lighting_read_write(self):
        s, t = self._session()
        state = s.state()
        light = state["settings"]["light"]
        self.assertEqual(light["left"], {"h": 0, "s": 0, "v": 0})
        self.assertEqual(light["center"], {"h": 170, "s": 100, "v": 50})
        self.assertEqual(light["effect"], 3)
        self.assertEqual(light["speed"], 50)
        self.assertNotIn("profiles", state["settings"])
        # Group uses HSV fields + effect/speed rather than a single Home RGB.
        grp = next(g for g in state["schema"]["groups"] if g["id"] == "light")
        types = {f["path"]: f["type"] for f in grp["fields"]}
        self.assertEqual(types["light.center"], "hsv")
        self.assertEqual(types["light.effect"], "select")
        state = s.apply({"light": {
            "left": {"h": 10, "s": 80, "v": 90},
            "center": {"h": 20, "s": 70, "v": 60},
            "right": {"h": 30, "s": 50, "v": 40},
            "effect": 1,
            "speed": 25,
        }})
        light = state["settings"]["light"]
        self.assertEqual(light["left"], {"h": 10, "s": 80, "v": 90})
        self.assertEqual(light["center"], {"h": 20, "s": 70, "v": 60})
        self.assertEqual(light["right"], {"h": 30, "s": 50, "v": 40})
        self.assertEqual(light["effect"], 1)
        self.assertEqual(light["speed"], 25)
        self.assertEqual(t.strip["center"], (20, 70, 60))

    def test_live_state_from_gcm_notifications(self):
        s, _t = self._session()
        live = s.live()
        self.assertIsNotNone(live)
        self.assertIn("sticks", live)
        self.assertTrue(live["valid_checksum"])
        self.assertIn("live_input", s.info()["capabilities"])


if __name__ == "__main__":
    unittest.main()

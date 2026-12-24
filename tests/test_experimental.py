import unittest
from unittest import mock

from gamesir_mac import manager as manager_mod
from gamesir_mac import registry
from gamesir_mac.devices.base import DeviceError
from gamesir_mac.devices.experimental import RegisterSession


class FakeRegisterTransport:
    def __init__(self):
        self.vibrations = []
        self.closed = False
        self.raw_state = None

    def read_fw_version(self):
        return {"firmware": "3.4.6", "dongle": "1.2.1", "raw": b""}

    def poll_state(self, timeout=0.0):
        return self.raw_state

    def vibrate(self, left, right):
        self.vibrations.append((left, right))

    def close(self):
        self.closed = True


class ExperimentalSessionTests(unittest.TestCase):
    def test_other_models_are_experimental(self):
        for mid in ("cyclone2", "g7pro8k", "g7pro_xbox", "tarantula_pro", "t3xs", "nova_vision", "g7se"):
            self.assertEqual(registry.MODEL_BY_ID[mid].config, "experimental", mid)
        self.assertEqual(registry.MODEL_BY_ID["supernova"].config, "full")
        self.assertEqual(registry.MODEL_BY_ID["nova2lite"].config, "full")

    def test_register_session_info_live_and_vibration(self):
        tr = FakeRegisterTransport()
        raw = bytearray(64)
        raw[0] = 0x12
        raw[36] = 55
        raw[1] = 128
        raw[2] = 128
        tr.raw_state = bytes(raw)
        model = registry.MODEL_BY_ID["cyclone2"]
        s = RegisterSession(tr, model, connection="wired", identity="3537:100B")
        self.assertTrue(s.probe())
        info = s.info()
        self.assertEqual(info["model_id"], "cyclone2")
        self.assertEqual(info["config"], "experimental")
        self.assertTrue(info["experimental"])
        self.assertEqual(info["firmware"], "3.4.6")
        self.assertEqual(info["battery"], 55)
        self.assertIn("vibration", info["capabilities"])
        self.assertIn("live_input", info["capabilities"])
        state = s.state()
        self.assertEqual(state["schema"]["groups"][0]["type"], "experimental")
        self.assertEqual(state["settings"], {})
        live = s.live()
        self.assertIsNotNone(live)
        self.assertEqual(live["battery"], 55)
        self.assertEqual(s.test_vibration(100, 50)["ok"], True)
        self.assertEqual(tr.vibrations[-1], (255, 128))
        with self.assertRaises(DeviceError):
            s.test_vibration(101, 50)
        with self.assertRaises(DeviceError):
            s.apply({"deadzones": {"x": 1}})
        s.close()
        self.assertTrue(tr.closed)


class ExperimentalDiscoveryTests(unittest.TestCase):
    def test_unknown_and_unsupported_models_listed_as_experimental(self):
        mgr = manager_mod.Manager()
        entries = [
            {"vendor_id": 0x3537, "product_id": 0x105A, "usage_page": 0xFF00, "path": b"p1", "path_str": "p1", "product_string": "GameSir T3XS"},
            {"vendor_id": 0x3537, "product_id": 0x9999, "usage_page": 0xFF00, "path": b"p2", "path_str": "p2", "product_string": "GameSir Mystery"},
        ]
        with mock.patch.object(manager_mod.hid_usb, "hidapi_installed", return_value=True), \
             mock.patch.object(manager_mod.hid_usb, "find_supernova_dongle_usb", return_value=[]), \
             mock.patch.object(manager_mod.hid_usb, "find_nova2lite_usb", return_value=[]), \
             mock.patch.object(manager_mod.hid_usb, "find_register_usb", return_value=[]), \
             mock.patch.object(manager_mod.hid_usb, "enumerate_hid", return_value=entries):
            devices = mgr.list_devices(force=True)
        by_model = {d["model_id"]: d for d in devices}
        self.assertIn("t3xs", by_model)
        self.assertTrue(by_model["t3xs"]["experimental"])
        self.assertTrue(by_model["t3xs"]["guide_only"])
        self.assertEqual(by_model["t3xs"]["config"], "experimental")
        self.assertIn("unknown_gamesir", by_model)
        self.assertTrue(by_model["unknown_gamesir"]["experimental"])
        guide = mgr.guide("unknown_gamesir")
        self.assertEqual(guide["model"]["config"], "experimental")

    def test_register_session_created_over_fff0(self):
        mgr = manager_mod.Manager()
        tr = FakeRegisterTransport()
        raw = bytearray(64); raw[0] = 0x12; raw[36] = 80; tr.raw_state = bytes(raw)
        entries = [{"vendor_id": 0x3537, "product_id": 0x100B, "usage_page": 0xFFF0, "path": b"p1", "path_str": "p1", "product_string": "GameSir Cyclone 2"}]
        with mock.patch.object(manager_mod.hid_usb, "hidapi_installed", return_value=True), \
             mock.patch.object(manager_mod.hid_usb, "find_supernova_dongle_usb", return_value=[]), \
             mock.patch.object(manager_mod.hid_usb, "find_nova2lite_usb", return_value=[]), \
             mock.patch.object(manager_mod.hid_usb, "find_register_usb", return_value=entries), \
             mock.patch.object(manager_mod.hid_usb, "enumerate_hid", return_value=entries), \
             mock.patch.object(manager_mod.RegisterHidTransport, "open", return_value=tr):
            devices = mgr.list_devices(force=True)
        d = next(d for d in devices if d["model_id"] == "cyclone2")
        self.assertFalse(d["guide_only"])
        self.assertTrue(d["experimental"])
        self.assertEqual(d["config"], "experimental")
        self.assertEqual(d["firmware"], "3.4.6")


if __name__ == "__main__":
    unittest.main()

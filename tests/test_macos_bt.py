import json
import unittest

from gamesir_mac import registry
from gamesir_mac.macos_bt import parse_system_profiler
from gamesir_mac.manager import Manager


SAMPLE = {
    "SPBluetoothDataType": [
        {
            "controller_properties": {"controller_address": "AA:BB:CC:DD:EE:FF"},
            "device_connected": [
                {
                    "Wireless Controller": {
                        "device_address": "11:22:33:44:55:66",
                        "device_connected": "Yes",
                        "device_minorType": "Gamepad",
                        "device_batteryLevel": "63%",
                        "device_paired": "Yes",
                    }
                },
                {
                    "Pro Controller": {
                        "device_address": "22:33:44:55:66:77",
                        "device_connected": "Yes",
                        "device_batteryLevelMain": "85%",
                    }
                },
                {
                    "AirPods Pro": {
                        "device_address": "33:44:55:66:77:88",
                        "device_connected": "Yes",
                        "device_minorType": "Headphones",
                        "device_batteryLevel": "90%",
                    }
                },
                {
                    "Magic Keyboard": {
                        "device_address": "44:55:66:77:88:99",
                        "device_connected": "Yes",
                        "device_minorType": "Keyboard",
                    }
                },
                {
                    "Xbox Wireless Controller": {
                        "device_address": "55:66:77:88:99:AA",
                        "device_connected": "No",
                        "device_minorType": "Gamepad",
                    }
                },
            ],
            "device_not_connected": [
                {
                    "GameSir-Nova Pro": {
                        "device_address": "A0:5A:59:BE:4A:92",
                        "device_firmwareVersion": "01.0D",
                        "device_productID": "0x100F",
                        "device_vendorID": "0x3537",
                    }
                },
                {
                    "Wireless Controller": {
                        "device_address": "66:77:88:99:AA:BB",
                        "device_minorType": "Gamepad",
                    }
                },
            ],
        }
    ]
}


class MacBluetoothParsingTests(unittest.TestCase):
    def test_parses_connected_gamepads_only(self):
        devices = parse_system_profiler(json.dumps(SAMPLE))
        names = [d["name"] for d in devices]
        self.assertEqual(names, ["Wireless Controller", "Pro Controller"])
        by_name = {d["name"]: d for d in devices}
        self.assertEqual(by_name["Wireless Controller"]["battery"], 63)
        self.assertEqual(by_name["Wireless Controller"]["address"], "11:22:33:44:55:66")
        self.assertEqual(by_name["Pro Controller"]["battery"], 85)
        # Paired-but-disconnected entries must never be reported as connected.
        self.assertNotIn("GameSir-Nova Pro", by_name)
        self.assertNotIn("66:77:88:99:AA:BB", [d["address"] for d in devices])

    def test_real_log_shape_only_connected_dualshock(self):
        # Shape from the macOS 27.3 debug log (GameSir-Nova Pro was in
        # device_not_connected and must be ignored).
        sample = {
            "SPBluetoothDataType": [
                {
                    "device_connected": [
                        {"DUALSHOCK 4 Wireless Controller": {
                            "device_address": "A0:5A:5E:B1:4A:92",
                            "device_minorType": "Gamepad",
                            "device_productID": "0x05C4",
                            "device_vendorID": "0x054C",
                        }}
                    ],
                    "device_not_connected": [
                        {"GameSir-Nova Pro": {
                            "device_address": "A0:5A:59:BE:4A:92",
                            "device_firmwareVersion": "01.0D",
                            "device_productID": "0x100F",
                            "device_vendorID": "0x3537",
                        }}
                    ],
                }
            ]
        }
        devices = parse_system_profiler(json.dumps(sample))
        self.assertEqual([d["name"] for d in devices], ["DUALSHOCK 4 Wireless Controller"])

    def test_bad_json_and_empty_output(self):
        self.assertEqual(parse_system_profiler(""), [])
        self.assertEqual(parse_system_profiler("not json"), [])
        self.assertEqual(parse_system_profiler("{}"), [])

    def test_ble_session_hides_duplicate_system_profiler_entry(self):
        mgr = Manager()

        class FakeBleSession:
            display_name = "GameSir-Nova Pro"
            identity = "CDC2AC91-TEST"

        mgr._sessions["nova2lite:ble:CDC2AC91-TEST"] = FakeBleSession()
        self.assertTrue(mgr._has_ble_session_for("GameSir-Nova Pro"))
        self.assertFalse(mgr._has_ble_session_for("DUALSHOCK 4 Wireless Controller"))

    def test_manager_bt_entries_and_guidance(self):
        mgr = Manager()
        generic = mgr._bt_device_item({
            "name": "Wireless Controller",
            "address": "11:22:33:44:55:66",
            "battery": 63,
        })
        self.assertEqual(generic["model_id"], "bluetooth_connected")
        self.assertTrue(generic["guide_only"])
        self.assertEqual(generic["connection"], "bluetooth")
        self.assertEqual(generic["battery"], 63)
        self.assertIn("input only", generic["note"].lower())
        self.assertIn("Pair over Bluetooth", generic["note"])

        nova = mgr._bt_device_item({"name": "GameSir-Nova 2 Lite", "address": "aa", "battery": None})
        self.assertEqual(nova["model_id"], "nova2lite")
        self.assertIn("input only", nova["note"].lower())
        sn = mgr._bt_device_item({"name": "GameSir-Nova Pro", "address": "bb", "battery": None})
        self.assertEqual(sn["model_id"], "supernova")
        self.assertTrue(sn["settings_channel"])
        self.assertIn("Connect settings", sn["note"])
        self.assertFalse(generic.get("settings_channel", False))
        xbox = mgr._bt_device_item({"name": "Xbox Wireless Controller", "address": "cc", "battery": None})
        self.assertEqual(xbox["model_id"], "g7pro_xbox")

        guide = mgr.guide("bluetooth_connected")
        self.assertEqual(guide["model"]["id"], "bluetooth_connected")
        notes = " ".join(guide["model"]["notes"])
        self.assertIn("input", notes.lower())
        self.assertIn("Test", notes)
        self.assertIn("bluetooth", guide["guide"])


if __name__ == "__main__":
    unittest.main()

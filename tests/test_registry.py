import unittest

from gamesir_mac import registry


class RegistryTests(unittest.TestCase):
    def test_known_full_support_models(self):
        self.assertEqual(registry.MODEL_BY_ID["supernova"].config, "full")
        self.assertEqual(registry.MODEL_BY_ID["nova2lite"].config, "full")
        self.assertTrue(all(m.guide for m in registry.MODELS))

    def test_usb_identify(self):
        r = registry.identify_usb(0x3537, 0x100F)
        self.assertEqual(r["models"], ["nova2lite"])
        self.assertFalse(r["ambiguous"])
        r = registry.identify_usb(0x3537, 0x100E)
        self.assertIn("supernova", r["models"])
        r = registry.identify_usb(0x3537, 0x103E)
        self.assertTrue(r["ambiguous"])
        self.assertEqual(set(r["models"]), {"supernova", "tarantula_pro"})
        r = registry.identify_usb(0x3537, 0x103E, "GameSir-Dongle")
        self.assertTrue(r["ambiguous"])
        r = registry.identify_usb(0x054C, 0x09CC)
        self.assertTrue(r["ambiguous"])
        self.assertTrue(registry.identify_usb(0x1234, 0x5678)["unknown"])

    def test_bluetooth_names(self):
        self.assertEqual(registry.find_models_for_bluetooth_name("GameSir-Nova 2 Lite_1234")[0].id, "nova2lite")
        self.assertEqual(registry.find_models_for_bluetooth_name("Wireless Controller")[0].id, "supernova")
        self.assertIn("nova_lite", [m.id for m in registry.find_models_for_bluetooth_name("Wireless Controller")])

    def test_guides_include_button_combos_and_mac_notes(self):
        sn_guide = registry.get_guide("supernova")
        self.assertIn("dongle", sn_guide)
        self.assertIn("bluetooth", sn_guide)
        self.assertTrue(any("Home + B" in s for s in sn_guide["bluetooth"]["steps"]))
        n2 = registry.get_guide("nova2lite")
        self.assertTrue(any("View + Menu" in s for s in n2["wired"]["steps"]))
        self.assertIn("DualShock 4", " ".join(n2["wired"]["steps"]))
        self.assertIn("bluetooth", registry.default_guide())


if __name__ == "__main__":
    unittest.main()

import unittest

from gamesir_mac.transports.gamesir_hid import parse_simple_report


class GameSirHidParserTests(unittest.TestCase):
    def test_simple_bt_report(self):
        # report id 0x07, payload: LX=0, LY=0xFF, RX=0x80, RY=0x80,
        # hat=0 (up) + R4, buttons1=A+Y+RB, buttons2=View+Home+Capture,
        # RT analog=0x50 (p[7]), LT analog=0xC8 (p[8])
        p = bytes([0x07, 0x00, 0xFF, 0x80, 0x80, 0x80, 0x91, 0x94, 0x50, 0xC8])
        st = parse_simple_report(p)
        self.assertIsNotNone(st)
        self.assertTrue(st["buttons"]["A"])
        self.assertTrue(st["buttons"]["Y"])
        self.assertTrue(st["buttons"]["RB"])
        self.assertTrue(st["buttons"]["View"])
        self.assertTrue(st["buttons"]["Home"])
        self.assertTrue(st["buttons"]["Capture"])
        self.assertTrue(st["buttons"]["R4"])
        self.assertFalse(st["buttons"]["B"])
        self.assertEqual(st["dpad"], {"up": True, "down": False, "left": False, "right": False})
        self.assertEqual(st["sticks"]["left"], {"x": -32767, "y": -32767})
        self.assertEqual(st["triggers"], {"LT": 200, "RT": 80})
        self.assertTrue(st["buttons"]["LT"])
        self.assertFalse(st["buttons"]["RT"])

    def test_dpad_and_rejects_other(self):
        p = bytes([0x02, 0x80, 0x80, 0x80, 0x80, 0x04, 0, 0, 0, 0])
        st = parse_simple_report(p)
        self.assertTrue(st["dpad"]["down"])
        self.assertIsNone(parse_simple_report(bytes([0x01, 0, 1, 2, 3, 4, 5, 6, 7, 8])))
        self.assertIsNone(parse_simple_report(b"\x07\x00"))


if __name__ == "__main__":
    unittest.main()

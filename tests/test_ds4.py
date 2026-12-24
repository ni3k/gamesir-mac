import unittest

from gamesir_mac.protocols.ds4 import parse_report


class Ds4ParserTests(unittest.TestCase):
    def test_usb_minimal_report_0x01(self):
        # id 0x01; LX=128 LY=128 RX=128 RY=128; face none, hat=8 (released), buttons none; triggers 0
        r = bytes([0x01, 128, 128, 128, 128, 0x08, 0x00, 0x00, 0x00, 0x00]) + bytes(54)
        st = parse_report(r)
        self.assertIsNotNone(st)
        self.assertEqual(st["sticks"]["left"], {"x": 0, "y": 0})
        self.assertEqual(st["triggers"], {"LT": 0, "RT": 0})
        self.assertFalse(any(st["dpad"].values()))
        self.assertFalse(st["buttons"]["A"])

    def test_buttons_and_triggers(self):
        # face high nibble: cross 0x2 => A, square 0x1 => X; buttons2: L1 0x01, R1 0x02, Share 0x10, Options 0x20
        r = bytes([0x01, 0, 255, 255, 0, 0x30, 0x33, 0x01, 200, 50]) + bytes(54)
        st = parse_report(r)
        self.assertTrue(st["buttons"]["A"])
        self.assertTrue(st["buttons"]["X"])
        self.assertFalse(st["buttons"]["B"])
        self.assertTrue(st["buttons"]["LB"])
        self.assertTrue(st["buttons"]["RB"])
        self.assertTrue(st["buttons"]["View"])
        self.assertTrue(st["buttons"]["Menu"])
        self.assertTrue(st["buttons"]["Home"])
        self.assertEqual(st["sticks"]["left"], {"x": -32767, "y": -32767})
        self.assertEqual(st["sticks"]["right"], {"x": 32767, "y": 32767})
        self.assertEqual(st["triggers"], {"LT": 200, "RT": 50})
        self.assertTrue(st["buttons"]["LT"])
        self.assertFalse(st["buttons"]["RT"])

    def test_dpad_hat(self):
        expected = {
            0: "up", 1: "up", 2: "right", 3: "down", 4: "down",
            5: "left", 6: "left", 7: "up", 8: None,
        }
        for hat, direction in expected.items():
            r = bytes([0x01, 128, 128, 128, 128, hat, 0, 0, 0, 0]) + bytes(54)
            st = parse_report(r)
            active = [k for k, v in st["dpad"].items() if v]
            if direction is None:
                self.assertEqual(active, [], hat)
            else:
                self.assertIn(direction, active, hat)

    def test_bluetooth_report_0x11(self):
        # id 0x11, flags 0xC0, 0x00, then sticks at offset 3; face: triangle 0x8 => Y
        r = bytes([0x11, 0xC0, 0x00, 128, 0, 128, 255, 0x80, 0x02, 0x00, 10, 20]) + bytes(66)
        st = parse_report(r)
        self.assertIsNotNone(st)
        self.assertTrue(st["buttons"]["Y"])
        self.assertTrue(st["buttons"]["RB"])
        self.assertEqual(st["triggers"], {"LT": 10, "RT": 20})
        self.assertEqual(st["sticks"]["left"]["x"], 0)
        self.assertEqual(st["sticks"]["left"]["y"], 32767)

    def test_rejects_other_reports(self):
        self.assertIsNone(parse_report(b"\x02" + bytes(20)))
        self.assertIsNone(parse_report(b"\x01\x00"))
        self.assertIsNone(parse_report(b""))


if __name__ == "__main__":
    unittest.main()

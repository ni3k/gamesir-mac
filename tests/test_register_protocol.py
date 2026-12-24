import unittest

from gamesir_mac.protocols import register as reg


class RegisterProtocolTests(unittest.TestCase):
    def test_packet_layout(self):
        p = reg.heartbeat()
        self.assertEqual(len(p), 64)
        self.assertEqual(p[:3], b"\x0f\xf2\x00")
        self.assertEqual(p[3:], b"\x00" * 61)
        self.assertEqual(reg.heartbeat(True)[:3], b"\x0f\xf2\x01")
        self.assertEqual(reg.read_fw_version()[:2], b"\x0f\x09")
        v = reg.vibrate(255, 128)
        self.assertEqual(v[:6], bytes([0x0F, 0x20, 0x66, 0x55, 255, 128]))
        r = reg.read_profile(1, 0x0123, 58)
        self.assertEqual(r[:6], bytes([0x0F, 0x04, 1, 0x01, 0x23, 58]))

    def test_parse_fw_version(self):
        raw = bytes.fromhex("10 0a 30 00 33 00 34 00 36 00 30 00 31 00 32 00 31 00")
        fw = reg.parse_fw_version(raw)
        self.assertEqual(fw["firmware"], "3.4.6")
        self.assertEqual(fw["dongle"], "1.2.1")

    def test_parse_state(self):
        raw = bytearray(64)
        raw[0] = 0x12
        raw[1] = 255       # left X max right
        raw[2] = 255       # left Y full down -> inverted in state
        raw[3] = 128
        raw[4] = 128
        raw[5] = 0x20 | 0x04  # A + dpad down (4)
        raw[6] = 0x01 | 0x04 | 0x20  # LB + LT + Menu
        raw[7] = 0x01  # Home
        raw[8] = 0x80
        raw[9] = 0
        raw[35] = 1    # charging
        raw[36] = 77   # battery
        raw[60] = 0x08 | 0x20  # L4 + M
        st = reg.parse_state(bytes(raw))
        self.assertIsNotNone(st)
        self.assertTrue(st["buttons"]["A"])
        self.assertTrue(st["buttons"]["LB"])
        self.assertTrue(st["buttons"]["LT"])
        self.assertTrue(st["buttons"]["Menu"])
        self.assertTrue(st["buttons"]["Home"])
        self.assertTrue(st["buttons"]["L4"])
        self.assertTrue(st["buttons"]["M"])
        self.assertFalse(st["buttons"]["B"])
        self.assertEqual(st["dpad"], {"up": False, "down": True, "left": False, "right": False})
        self.assertEqual(st["sticks"]["left"], {"x": 32767, "y": -32767})
        self.assertEqual(st["triggers"], {"LT": 128, "RT": 0})
        self.assertEqual(st["battery"], 77)
        self.assertTrue(st["charging"])
        self.assertIsNone(reg.parse_state(bytes([0x10, 0])))

    def test_parse_read_reply(self):
        raw = bytes([0x10, 0x05, 1, 0x00, 0x10, 3, 0xAA, 0xBB, 0xCC])
        self.assertEqual(reg.parse_read_reply(raw, profile=1, offset=0x10), b"\xaa\xbb\xcc")
        with self.assertRaises(ValueError):
            reg.parse_read_reply(raw, profile=2, offset=0x10)


if __name__ == "__main__":
    unittest.main()

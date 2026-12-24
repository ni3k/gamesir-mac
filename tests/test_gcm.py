import unittest

from gamesir_mac.protocols import gcm


class GcmFrameTests(unittest.TestCase):
    def test_deadzone_frames_match_known_examples(self):
        self.assertEqual(gcm.dead_zone_query(gcm.DeadZone.LEFT_STICK_INNER).hex(" "), "07 01 06 00 00 0e")
        self.assertEqual(gcm.dead_zone_set(gcm.DeadZone.LEFT_STICK_INNER, 5).hex(" "), "07 01 06 01 05 14")

    def test_trigger_quick_frames_match_examples(self):
        self.assertEqual(gcm.trigger_quick_query().hex(" "), "21 00 01 01 23")
        self.assertEqual(gcm.trigger_quick_set(True, False).hex(" "), "21 01 01 02 25")
        q = gcm.trigger_quick_query()
        reply = gcm.seal(bytes([0x21, 0, 1, 2, 0]))
        self.assertEqual(gcm.trigger_quick_parse(q, reply), (True, False))

    def test_query_lengths_and_checksums(self):
        for frame in [
            gcm.host_info_query(),
            gcm.vibration_query(),
            gcm.restore_all(),
            gcm.light_query(),
            gcm.light_set((1, 2, 3)),
            gcm.remap_query(gcm.Key.A),
            gcm.remap_set(gcm.Key.A, [gcm.Key.B]),
            gcm.mapping_query(gcm.Key.L4),
            gcm.mapping_set(gcm.Key.L4, gcm.Key.A),
            gcm.trigger_quick_set(True, True),
            gcm.slot_query(),
            gcm.slot_switch(1),
            gcm.state_report_set(gcm.StateReportMode.MAPPED),
        ]:
            self.assertEqual(frame[-1], gcm.checksum(frame[:-1]), frame.hex())
        # Length-bearing frames must agree with their own length byte (0x1F/0x01 have none).
        for frame in [gcm.host_info_query(), gcm.dead_zone_query(gcm.DeadZone.LEFT_STICK_INNER),
                      gcm.vibration_query(), gcm.light_query(), gcm.light_set((1, 2, 3)),
                      gcm.restore_all()]:
            self.assertEqual(frame[2], len(frame), frame.hex())

    def test_basic_info_from_usb_capture(self):
        raw = bytes.fromhex("01 df 25 f1 38 8d 01 00 00 00 77 01 00 00 00 00 04 02 ff") + bytes(45)
        info = gcm.basic_info_parse(raw)
        self.assertEqual(info.mac, "01:DF:25:F1:38:8D")
        self.assertEqual(info.firmware_version, "7701")
        self.assertEqual(info.gcm_version, "2.4")
        self.assertEqual(info.battery_raw, 0xFF)
        self.assertTrue(info.charging)
        self.assertIsNone(info.battery)

    def test_basic_info_with_c9_prefix(self):
        payload = bytes.fromhex("000102030405 01 00 00 00 82 01 00 00 00 00 04 02 64")
        info = gcm.basic_info_parse(b"\xc9" + payload)
        self.assertEqual(info.firmware_version, "8201")
        self.assertEqual(info.battery, 100)
        self.assertFalse(info.charging)

    def test_host_info_battery(self):
        req = gcm.host_info_query()
        reply = gcm.seal(bytes([0x24, 0x01, 5, 0x52, 0]))
        self.assertEqual(gcm.host_info_parse(req, reply).level, 0x52)
        self.assertFalse(gcm.host_info_parse(req, reply).charging)
        reply2 = gcm.seal(bytes([0x24, 0x01, 5, 0xD2, 0]))
        self.assertTrue(gcm.host_info_parse(req, reply2).charging)
        self.assertEqual(gcm.host_info_parse(req, reply2).level, 82)

    def test_trim_report_shapes(self):
        # Normal framed reply.
        frame = bytes([0x24, 0x01, 0x05, 0x52, 0x7C])
        self.assertEqual(gcm.trim_report(frame + bytes(59)), frame)
        # Echo with checksum over the whole 64-byte report.
        report = bytearray(64)
        report[:6] = bytes([0x07, 0x01, 6, 0, 5, 0x0E])
        report[63] = gcm.checksum(report[:63])
        trimmed = gcm.trim_report(bytes(report))
        self.assertEqual(trimmed, bytes(report))
        self.assertEqual(gcm.verify(bytes([0x07, 1, 6, 0, 0, 0x0E]), trimmed, min_len=6)[4], 5)

    def test_remap_parse(self):
        req = gcm.remap_query(gcm.Key.A)
        reply = gcm.seal(bytes([0xF1, 0, 9, gcm.scan_code(gcm.Key.A), 2,
                                gcm.scan_code(gcm.Key.B), gcm.scan_code(gcm.Key.X), 0, 0]))
        self.assertEqual(gcm.remap_parse(req, reply), (gcm.Key.B, gcm.Key.X))
        reset = gcm.remap_reset(gcm.Key.A)
        self.assertEqual(gcm.remap_parse(reset, gcm.seal(bytes([0xF1, 2, 9, gcm.scan_code(gcm.Key.A), 0, 0, 0, 0, 0]))), ())
        self.assertEqual(gcm.remap_set(gcm.Key.A, [gcm.Key.B, gcm.Key.X, gcm.Key.Y])[4], 3)
        with self.assertRaises(ValueError):
            gcm.remap_set(gcm.Key.A, [gcm.Key.B] * 4)

    def test_mapping_parse(self):
        req = gcm.mapping_query(gcm.Key.L4)
        self.assertEqual(len(req), 6)
        reply = gcm.seal(bytes([0x1F, 0, 1, gcm.scan_code(gcm.Key.B), 0, 0]))
        m = gcm.mapping_parse(req, reply)
        self.assertEqual((m.kind, m.targets), ("key", (gcm.Key.B,)))
        dis = gcm.mapping_parse(req, gcm.seal(bytes([0x1F, 0, 1, 0, 0xFF, 0])))
        self.assertEqual(dis.kind, "disabled")
        kb = gcm.mapping_parse(req, gcm.seal(bytes([0x1F, 0, 1, 0x04, 0x01, 0])))
        self.assertEqual(kb.kind, "keyboard")

    def test_light_v2_strip_frames(self):
        q = gcm.light_v2_strip_query()
        self.assertEqual(len(q), 19)
        self.assertEqual(q.hex(" "), "05 04 13 " + "00 " * 15 + "1c")
        f = gcm.light_v2_strip_set((170, 100, 50), (0, 0, 0), (0, 0, 0), 3, 50)
        self.assertEqual(len(f), 16)
        self.assertEqual(f[:4], bytes([5, 4, 16, 1]))
        self.assertEqual(f.hex(" "), "05 04 10 01 aa 64 32 00 00 00 00 00 00 03 32 8f")
        reply = bytearray(16)
        reply[0:4] = bytes([5, 4, 16, 0])
        reply[7:10] = bytes([170, 100, 50])
        reply[13] = 3
        reply[14] = 50
        reply[15] = gcm.checksum(reply[:15])
        parsed = gcm.light_v2_strip_parse(bytes(reply))
        self.assertEqual(parsed["center"], (170, 100, 50))
        self.assertEqual((parsed["effect"], parsed["speed"]), (3, 50))

    def test_state_report(self):
        body = bytearray(23)
        body[0] = 0xF4
        body[2] = 0x17
        body[4] = 0x41  # A + LB
        body[5] = 0x10  # Home
        body[6] = 0x05  # up + left
        body[8:10] = (1000).to_bytes(2, "little", signed=True)
        body[10:12] = (-2000).to_bytes(2, "little", signed=True)
        body[16] = 12
        body[17] = 200
        body[19] = 0xFF
        body[20] = 0x82
        body[21] = 0x01
        body[22] = sum(body[:22]) & 0xFF
        state = gcm.state_report_parse(bytes(body))
        self.assertTrue(state["buttons"]["A"])
        self.assertTrue(state["buttons"]["LB"])
        self.assertFalse(state["buttons"]["B"])
        self.assertTrue(state["dpad"]["up"])
        self.assertTrue(state["dpad"]["left"])
        self.assertEqual(state["sticks"]["left"], {"x": 1000, "y": -2000})
        self.assertEqual(state["triggers"], {"LT": 12, "RT": 200})
        self.assertEqual(state["firmware"], "8201")
        self.assertTrue(state["valid_checksum"])


if __name__ == "__main__":
    unittest.main()

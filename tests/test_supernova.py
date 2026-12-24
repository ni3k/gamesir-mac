import unittest

from gamesir_mac.devices.base import DeviceError
from gamesir_mac.devices.supernova import BACKUP_FORMAT, SuperNovaSession
from gamesir_mac.protocols import supernova as sn
from gamesir_mac.simulator import SimSuperNovaLink


def h(s: str) -> bytes:
    return bytes.fromhex(s)


class SuperNovaFramingTests(unittest.TestCase):
    def test_requests_match_capture_byte_for_byte(self):
        cases = {
            "get_device_info": ((), "07 03 0a 01"),
            "get_key_mapping": ((0x00, 0x24), "07 05 05 02 00 24"),
            "get_stick_curve": ((0x01, 0x00), "07 05 02 02 01 00"),
            "get_trigger_param": ((0x01,), "07 04 03 02 01"),
            "get_vibrate_param": ((), "07 03 06 02"),
            "get_version": ((0x02,), "07 04 84 01 02"),
            "save_config_page": ((), "07 03 08 03"),
            "set_vibrate_param": ((0x32, 0x4B, 0, 0, 0, 0), "07 09 06 01 32 4b 00 00 00 00"),
        }
        for name, (payload, wire) in cases.items():
            self.assertEqual(sn.encode_request(*sn.COMMANDS[name], bytes(payload)), h(wire), name)

    def test_unknown_command_is_refused(self):
        with self.assertRaises(ValueError):
            sn.encode_request(0x99, 0x99)

    def test_get_and_set_replies(self):
        reply = h("06 09 06 02 4b 4b 00 00 4b 4b") + bytes(54)
        self.assertEqual(sn.decode_reply(reply), (0x06, 0x02, h("4b 4b 00 00 4b 4b")))
        g, op, body = sn.decode_reply(h("06 04 08 03 00") + bytes(59))
        self.assertEqual((g, op), (0x08, 0x03))
        self.assertTrue(sn.set_succeeded(body))
        self.assertFalse(sn.set_succeeded(b"\x03"))
        self.assertIsNone(sn.decode_reply(h("07 03 0a 01")))
        self.assertIsNone(sn.decode_reply(bytes(64)))

    def test_device_info_and_battery(self):
        body = h("03 01 06 11 22 33 44 55 66 64 00")
        self.assertEqual(sn.device_type_from_info(body), sn.DEVICE_TYPE_ID)
        self.assertEqual(sn.battery_from_info(body), (100, False))
        self.assertEqual(sn.battery_from_info(h("03 01 06 11 22 33 44 55 66 5e 00")), (94, False))
        self.assertEqual(sn.battery_from_info(h("03 01 06 11 22 33 44 55 66 ff 00")), (None, True))
        self.assertEqual(sn.battery_from_info(h("03 01 06 11 22 33 44 55 66 65 00")), (None, False))

    def test_vibrate_test_frame(self):
        self.assertEqual(
            sn.encode_request(*sn.COMMANDS["set_vibrate_test"], bytes((0x40, 0x80, 0, 0))),
            bytes((7, 7, 0x0A, 0x04, 0x40, 0x80, 0, 0)),
        )


class SuperNovaLayoutTests(unittest.TestCase):
    STICK_READ = h("00 00 00 00 00 00 00 01 32 05 00 14 10 35 32 55 54 64 64 00 32")
    TRIG_READ = h("01 00 0a 14 05 00 13 10 32 32 51 54 5f 64 00 32")

    def test_stick_deadzone_writes_reproduce_capture_04(self):
        for dz, wire in (
            (3, "00 00 00 00 00 00 00 01 32 03 00 12 10 34 32 55 54 64 64 00 32"),
            (10, "00 00 00 00 00 00 00 01 32 0a 00 18 10 37 32 56 54 64 64 00 32"),
        ):
            self.assertEqual(sn.with_begin_deadzone(self.STICK_READ, sn.STICK_POINTS, dz), h(wire))

    def test_trigger_deadzone_writes_reproduce_capture_05(self):
        for dz, wire in (
            (4, "01 00 0a 14 04 00 12 10 32 32 51 54 5f 64 00 32"),
            (7, "01 00 0a 14 07 00 15 10 33 32 51 54 5f 64 00 32"),
            (10, "01 00 0a 14 0a 00 17 10 35 32 52 54 5f 64 00 32"),
        ):
            self.assertEqual(sn.with_begin_deadzone(self.TRIG_READ, sn.TRIG_POINTS, dz), h(wire))

    def test_factory_round_trip_and_shaped_curve(self):
        cur = self.STICK_READ
        for dz in (30, 10, 49, 3, 17, 5):
            cur = sn.with_begin_deadzone(cur, sn.STICK_POINTS, dz)
        self.assertEqual(cur, self.STICK_READ)
        shaped = bytearray(self.STICK_READ)
        shaped[sn.STICK_POINTS + 5] = 30
        self.assertFalse(sn.has_factory_shape(bytes(shaped), sn.STICK_POINTS))
        out = sn.with_begin_deadzone(bytes(shaped), sn.STICK_POINTS, 10)
        self.assertEqual(out[sn.STICK_POINTS + sn.P_DZ_BEGIN], 10)
        with self.assertRaises(ValueError):
            sn.with_begin_deadzone(self.TRIG_READ, sn.TRIG_POINTS, 95)

    def test_remap_matches_capture_03(self):
        read_a = h("00 00 00 00 00 00 01 00 00 00 01 01 01 00 00 00")
        key = dict(sn.REMAP_SOURCES)
        self.assertEqual(
            sn.with_key_target(read_a, key["B"]),
            h("00 00 00 00 00 00 01 00 00 01 01 01 00 00 00 00"),
        )
        self.assertEqual(sn.decode_remap(sn.with_key_target(read_a, key["B"])), key["B"])
        self.assertEqual(sn.decode_remap(read_a), -1)
        self.assertEqual(sn.decode_remap(h("00 00 00 00 00 00 01 00 00 01 02 01 04 00 00 00")), sn.REMAP_FOREIGN)

    def test_light_color_layout(self):
        block = h("05556406006406aa64062a6406")
        colors = sn.parse_light_color(block)
        self.assertEqual((colors[0].h, colors[0].s, colors[0].v), (0x55, 100, 6))
        self.assertEqual((colors[3].h, colors[3].s, colors[3].v), (0x2A, 100, 6))
        out = sn.with_light_color(block, 0, sn.HSV(1, 2, 3))
        self.assertEqual(sn.parse_light_color(out)[0], sn.HSV(1, 2, 3))
        with self.assertRaises(Exception):
            sn.with_light_color(block, 4, sn.HSV(1, 2, 3))


class SuperNovaSessionTests(unittest.TestCase):
    def test_refuses_shared_dongle_when_not_a_super_nova(self):
        session = SuperNovaSession(SimSuperNovaLink(device_type=0))
        with self.assertRaises(DeviceError):
            session.state()

    def test_reads_captured_defaults(self):
        session = SuperNovaSession(SimSuperNovaLink())
        state = session.state()
        s = state["settings"]
        self.assertEqual(s["vibration"], {"left": 75, "right": 75})
        self.assertEqual((s["deadzones"]["left_stick"], s["deadzones"]["left_trigger"]), (5, 5))
        self.assertEqual((s["deadzones_max"]["left_stick"], s["deadzones_max"]["left_trigger"]), (100, 95))
        self.assertEqual(s["remap"]["A"], "Default")
        self.assertEqual(s["light"]["brightness"], 42)
        self.assertEqual((s["light"]["colors"]["5"][0]["h"], s["light"]["colors"]["5"][0]["v"]), (0x55, 6))
        self.assertEqual(state["info"]["battery"], 100)
        self.assertEqual(state["info"]["device_type"], 3)

    def test_apply_changes_and_persists(self):
        link = SimSuperNovaLink()
        session = SuperNovaSession(link)
        session.state()
        state = session.apply({
            "deadzones": {"left_stick": 10, "right_trigger": 10},
            "vibration": {"left": 25, "right": 50},
            "remap": {"A": "B"},
            "light": {"brightness": 79, "mode": 2},
        })
        s = state["settings"]
        self.assertEqual(s["deadzones"]["left_stick"], 10)
        self.assertEqual(s["deadzones"]["right_trigger"], 10)
        self.assertEqual(s["vibration"], {"left": 25, "right": 50})
        self.assertEqual(s["remap"]["A"], "B")
        self.assertEqual(s["light"]["brightness"], 79)
        self.assertEqual(s["light"]["mode"], 2)
        self.assertGreaterEqual(link.saves, 1)
        self.assertEqual(link.writes.count("save_config_page"), 0)  # save handled separately
        # Reset a remap back to default.
        state = session.apply({"remap": {"A": "Default"}})
        self.assertEqual(state["settings"]["remap"]["A"], "Default")

    def test_light_colors_apply(self):
        session = SuperNovaSession(SimSuperNovaLink())
        state = session.state()
        colors = state["settings"]["light"]["colors"]
        colors["5"][0] = {"h": 12, "s": 80, "v": 90}
        state = session.apply({"light": {"colors": {"5": colors["5"]}}})
        self.assertEqual(state["settings"]["light"]["colors"]["5"][0], {"h": 12, "s": 80, "v": 90})

    def test_write_failure_rolls_back_and_never_saves(self):
        link = SimSuperNovaLink(ignore_writes=True)
        session = SuperNovaSession(link)
        before = session.state()["settings"]
        with self.assertRaises(DeviceError):
            session.apply({"vibration": {"left": 10, "right": 20}})
        self.assertEqual(link.saves, 0)
        self.assertEqual(session.state()["settings"], before)

    def test_backup_and_restore(self):
        session = SuperNovaSession(SimSuperNovaLink())
        original = session.state()["settings"]
        backup = session.backup()
        self.assertEqual(backup["format"], BACKUP_FORMAT)
        self.assertEqual(backup["blocks"]["vibrate_param"], "4b4b00004b4b")
        session.apply({"vibration": {"left": 10}, "deadzones": {"left_stick": 20}, "remap": {"A": "X"}})
        changed = session.state()["settings"]
        self.assertNotEqual(changed, original)
        result = session.restore(backup)
        self.assertTrue(result["ok"])
        self.assertEqual(result["remaining_diff"], {})
        restored = result["state"]["settings"]
        self.assertEqual(restored["vibration"], original["vibration"])
        self.assertEqual(restored["deadzones"], original["deadzones"])
        self.assertEqual(restored["remap"], original["remap"])

    def test_bad_backup_is_rejected(self):
        session = SuperNovaSession(SimSuperNovaLink())
        with self.assertRaises(DeviceError):
            session.restore({"format": "nope"})

    def test_vibration_test(self):
        link = SimSuperNovaLink()
        session = SuperNovaSession(link)
        self.assertEqual(session.test_vibration(40, 60), {"ok": True, "left": 40, "right": 60})
        self.assertIn(("set_vibrate_test", bytes((40, 60, 0, 0))), link.sent)
        with self.assertRaises(DeviceError):
            session.test_vibration(101, 0)


if __name__ == "__main__":
    unittest.main()

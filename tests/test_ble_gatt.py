import asyncio
import unittest
from types import SimpleNamespace

from gamesir_mac.transports.ble import (
    COMMAND_UUID,
    DATA_UUID,
    BleError,
    BleGcmTransport,
)


class FakeChar(SimpleNamespace):
    pass


class FakeService(SimpleNamespace):
    pass


class FakeClient:
    is_connected = True

    def __init__(self, chars, write_failures=None, notify_reply=None):
        self.services = [FakeService(uuid="00008650-0000-1000-8000-00805f9b34fb", characteristics=chars)]
        self.write_failures = dict(write_failures or {})
        self.notify_reply = notify_reply
        self.writes = []
        self.reads = []
        self.notifications = []

    async def write_gatt_char(self, uuid, data, response=False):
        self.writes.append((uuid, bytes(data), response))
        err = self.write_failures.get((uuid, response))
        if err:
            raise Exception(err)

    async def read_gatt_char(self, uuid):
        self.reads.append(uuid)
        return b""

    async def start_notify(self, uuid, callback):
        self.notifications.append(uuid)
        self._cb = callback

    async def disconnect(self):
        pass


def make_transport(client):
    t = BleGcmTransport("AA:BB:CC:DD:EE:FF")
    t._client = client
    return t


class BleGattTests(unittest.TestCase):
    def tearDown(self):
        pass

    def _stop(self, t):
        t.closed = True
        t._loop.call_soon_threadsafe(t._loop.stop)
        t._thread.join(timeout=2)
        t._loop.close()

    def test_picks_writable_data_char_when_command_is_notify_only(self):
        chars = [
            FakeChar(uuid=COMMAND_UUID, properties=["read", "notify"], handle=1, description="cmd"),
            FakeChar(uuid=DATA_UUID, properties=["write-without-response"], handle=2, description="data"),
        ]
        client = FakeClient(chars, notify_reply=b"\x01" + bytes(18))
        t = make_transport(client)
        try:
            t._run(t._discover_gatt())
            self.assertEqual(t._write_candidates, [(DATA_UUID, False)])
            self.assertEqual(t._read_chars, [COMMAND_UUID])
            self.assertEqual(t._notify_chars, [COMMAND_UUID])

            async def fake_write_read():
                # Deliver a notification shortly after the write, as the real pad does.
                async def later():
                    await asyncio.sleep(0.01)
                    t._on_notify(SimpleNamespace(uuid=COMMAND_UUID), b"\x01" + bytes(18))
                asyncio.get_running_loop().create_task(later())
                return await t._write_read(bytes([0x01, 0x01]), lambda r: len(r) >= 18, attempts=3)

            reply = t._run(fake_write_read())
            self.assertEqual(len(reply), 19)
            self.assertEqual(client.writes[0][0], DATA_UUID)
            self.assertEqual(client.writes[0][2], False)
        finally:
            self._stop(t)

    def test_falls_back_to_no_response_when_write_is_not_permitted(self):
        chars = [
            FakeChar(uuid=COMMAND_UUID, properties=["write", "write-without-response", "notify"], handle=1, description="cmd"),
        ]
        client = FakeClient(
            chars,
            write_failures={(COMMAND_UUID, True): "(3, 'GATT Protocol Error: Write Not Permitted')"},
        )
        t = make_transport(client)
        try:
            t._run(t._discover_gatt())
            self.assertEqual(t._write_candidates, [(COMMAND_UUID, True), (COMMAND_UUID, False)])
            t._run(t._write_payload(b"\x01\x01"))
            self.assertEqual(client.writes[0][2], True)
            self.assertEqual(client.writes[1][2], False)
            # The working mode is remembered for the next write.
            t._run(t._write_payload(b"\x01\x01"))
            self.assertEqual(t._write_pref, 1)
            self.assertEqual(len(client.writes), 3)
            self.assertFalse(client.writes[2][2])
        finally:
            self._stop(t)

    def test_all_writes_rejected_gives_clear_error(self):
        chars = [
            FakeChar(uuid=COMMAND_UUID, properties=["write"], handle=1, description="cmd"),
        ]
        client = FakeClient(chars, write_failures={(COMMAND_UUID, True): "Write Not Permitted"})
        t = make_transport(client)
        try:
            t._run(t._discover_gatt())
            with self.assertRaises(BleError) as ctx:
                t._run(t._write_payload(b"\x01\x01"))
            self.assertIn("Write Not Permitted", str(ctx.exception))
        finally:
            self._stop(t)

    def test_read_fallback_when_no_notifications(self):
        chars = [
            FakeChar(uuid=COMMAND_UUID, properties=["write", "notify"], handle=1, description="cmd"),
            FakeChar(uuid=DATA_UUID, properties=["read"], handle=2, description="data"),
        ]
        client = FakeClient(chars)

        async def get_reply(uuid):
            client.reads.append(uuid)
            return b"\x07\x01\x06\x00\x09\x11"

        client.read_gatt_char = get_reply
        t = make_transport(client)
        try:
            t._run(t._discover_gatt())
            self.assertEqual(t._read_chars, [DATA_UUID])
            reply = t._run(t._write_read(bytes([0x07, 0x01, 0x06, 0x00, 0x00, 0x0E]), lambda r: r[:1] == b"\x07", attempts=2))
            self.assertEqual(reply[:5], b"\x07\x01\x06\x00\x09")
        finally:
            self._stop(t)


if __name__ == "__main__":
    unittest.main()

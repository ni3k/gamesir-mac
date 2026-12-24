import http.client
import json
import threading
import unittest

from gamesir_mac.manager import Manager
from gamesir_mac.server import create_server, launch_url


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mgr = Manager()
        cls.mgr.start_demo()
        cls.server = create_server(manager=cls.mgr, token="test-token", port=0, allow_demo=True)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.mgr.stop_demo()

    def req(self, method, path, body=None, token="test-token"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": f"127.0.0.1:{self.port}"}
        if token:
            headers["X-GameSir-Token"] = token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        ctype = res.getheader("Content-Type", "")
        conn.close()
        if "application/json" in ctype:
            return res.status, json.loads(raw), res
        return res.status, raw, res

    def test_ping_and_auth(self):
        status, data, _ = self.req("GET", "/api/ping")
        self.assertEqual(status, 200)
        self.assertEqual(data["app"], "GameSir Mac")
        status, data, _ = self.req("GET", "/api/ping", token=None)
        self.assertEqual(status, 403)
        status, _, _ = self.req("GET", "/api/ping", token="wrong")
        self.assertEqual(status, 403)

    def test_static_index_sets_cookie_and_rejects_without_token(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/?token=test-token", headers={"Host": f"127.0.0.1:{self.port}"})
        res = conn.getresponse()
        body = res.read()
        self.assertEqual(res.status, 200)
        self.assertIn(b"GameSir", body)
        self.assertIn("gm_token=test-token", res.getheader("Set-Cookie", ""))
        conn.close()
        status, _, _ = self.req("GET", "/", token=None)
        self.assertEqual(status, 403)

    def test_demo_devices_state_apply_live_backup_restore(self):
        status, data, _ = self.req("GET", "/api/devices?force=1")
        self.assertEqual(status, 200)
        devices = data["devices"]
        self.assertGreaterEqual(len(devices), 2)
        models = {d["model_id"] for d in devices}
        self.assertEqual(models, {"supernova", "nova2lite"})
        active = next(d for d in devices if d["active"])
        self.assertEqual(active["model_id"], "supernova")

        status, state, _ = self.req("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["info"]["model_id"], "supernova")
        self.assertEqual(state["settings"]["vibration"]["left"], 75)

        # Apply vibration patch.
        status, state, _ = self.req("POST", "/api/apply", {"patch": {"vibration": {"left": 30, "right": 40}}})
        self.assertEqual(status, 200)
        self.assertEqual(state["settings"]["vibration"], {"left": 30, "right": 40})

        # Vibration test.
        status, data, _ = self.req("POST", "/api/test-vibration", {"left": 30, "right": 40})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

        # Backup / restore.
        status, data, _ = self.req("GET", "/api/backup")
        self.assertEqual(status, 200)
        backup = data["backup"]
        self.req("POST", "/api/apply", {"patch": {"vibration": {"left": 10}}})
        status, data, _ = self.req("POST", "/api/restore", {"backup": backup})
        self.assertEqual(status, 200)
        self.assertEqual(data["state"]["settings"]["vibration"]["left"], 30)

        # Select Nova 2 Lite and check live input + multi-target remap.
        sid = next(d["session_id"] for d in devices if d["model_id"] == "nova2lite")
        status, data, _ = self.req("POST", "/api/select", {"id": sid})
        self.assertEqual(status, 200)
        status, state, _ = self.req("GET", "/api/state")
        self.assertEqual(state["info"]["model_id"], "nova2lite")
        status, live, _ = self.req("GET", "/api/live")
        self.assertEqual(status, 200)
        self.assertTrue(live["available"])
        self.assertIn("sticks", live["state"])
        status, test_live, _ = self.req("GET", "/api/test-live")
        self.assertEqual(status, 200)
        self.assertTrue(test_live["available"])
        self.assertIn("sticks", test_live["state"])
        status, state, _ = self.req("POST", "/api/apply", {"patch": {"remap": {"A": ["B", "X"]}, "deadzones": {"ls_inner": 9}}})
        self.assertEqual(status, 200)
        self.assertEqual(state["settings"]["remap"]["A"], ["B", "X"])
        self.assertEqual(state["settings"]["deadzones"]["ls_inner"], 9)

    def test_errors_return_json_400(self):
        status, data, _ = self.req("POST", "/api/apply", {"patch": "nope"})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        status, data, _ = self.req("POST", "/api/reset", {})
        self.assertEqual(status, 400)
        status, data, _ = self.req("GET", "/api/guide?model=supernova")
        self.assertEqual(status, 200)
        self.assertIn("bluetooth", data["guide"])
        status, data, _ = self.req("GET", "/api/models")
        self.assertEqual(status, 200)
        self.assertGreater(len(data["models"]), 10)


class GatingAndDebugTests(unittest.TestCase):
    def _start(self, manager=None, **kwargs):
        mgr = manager or Manager()
        server = create_server(manager=mgr, token="test-token", port=0, **kwargs)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return mgr, server, port

    def _call(self, port, method, path, body=None, token="test-token"):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        headers = {"Host": f"127.0.0.1:{port}"}
        if token:
            headers["X-GameSir-Token"] = token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        ctype = res.getheader("Content-Type", "")
        conn.close()
        if "application/json" in ctype:
            return res.status, json.loads(raw)
        return res.status, raw

    def test_demo_is_disabled_without_flag(self):
        mgr, server, port = self._start(allow_demo=False)
        try:
            status, data = self._call(port, "GET", "/api/ping")
            self.assertEqual(status, 200)
            self.assertFalse(data["demo_allowed"])
            self.assertFalse(data["debug"])
            status, data = self._call(port, "POST", "/api/demo", {"enabled": True})
            self.assertEqual(status, 400)
            self.assertIn("--demo", data["error"])
            status, data = self._call(port, "POST", "/api/demo", {"enabled": False})
            self.assertEqual(status, 400)
            status, data = self._call(port, "GET", "/api/debug-log")
            self.assertEqual(status, 400)
            self.assertIn("--debug", data["error"])
        finally:
            server.shutdown()
            server.server_close()
            mgr.stop_demo()

    def test_debug_log_records_and_redacts_token(self):
        import tempfile
        from pathlib import Path
        from gamesir_mac import debuglog

        tmp = tempfile.TemporaryDirectory()
        log_file = Path(tmp.name) / "debug-test.log"
        mgr, server, port = self._start(allow_demo=True, debug=True, debug_log=str(log_file))
        try:
            status, data = self._call(port, "GET", "/api/ping")
            self.assertEqual(status, 200)
            self.assertTrue(data["debug"])
            self.assertEqual(data["debug_log"], str(log_file))
            # Use the query-string token path to verify it is redacted in the log.
            status, data = self._call(port, "GET", "/api/ping?token=test-token", token=None)
            self.assertEqual(status, 200)
            status, data = self._call(port, "GET", "/api/debug-log")
            self.assertEqual(status, 200)
            content = data["content"]
            self.assertIn("GET /api/ping", content)
            self.assertIn("token=REDACTED", content)
            self.assertNotIn("token=test-token", content)
            self.assertIn("redacted", content.lower())
            # The file itself exists and holds the same sanitized content.
            on_disk = log_file.read_text()
            self.assertIn("GET /api/ping", on_disk)
            self.assertNotIn("test-token", on_disk)
            self.assertIn("token=REDACTED", on_disk)
        finally:
            server.shutdown()
            server.server_close()
            mgr.stop_demo()
            debuglog.setup(False)
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()

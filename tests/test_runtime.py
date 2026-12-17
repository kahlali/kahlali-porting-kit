# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""cel_port on Linux (no Android): dirs and the CelShell client against a local fake server."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "template" / "python-chaquopy" / "runtime"))
import cel_port  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/v1/status/summary":
            return self._json(200, {"state": "ok", "serial": "S1"})
        if self.path == "/api/v1/status":
            if self.headers.get("Authorization") != "Bearer T":
                return self._json(401, {"error": "unauthorized"})
            return self._json(200, {"temp_c": 40.5})
        self._json(404, {"error": "nf"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n))
        if self.path == "/api/v1/auth/login" and body == {"user": "app", "pass": "pw"}:
            return self._json(200, {"token": "T", "expires_in": 43200, "user": "app", "role": "user"})
        self._json(401, {"error": "bad"})

    def _json(self, code, o):
        b = json.dumps(o).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_not_android(self):
        self.assertFalse(cel_port.is_android())
        self.assertIsNone(cel_port.android_context())
        self.assertIsNone(cel_port.battery_temp_c())
        self.assertIsNone(cel_port.bind_cel_service("x"))
        self.assertIsNone(cel_port.restart_info())
        self.assertIsNone(cel_port.last_exit_info())

    def test_restart_info(self):
        try:
            cel_port._set_restart_info("relaunch", 2)          # what MainActivity calls
            r = cel_port.restart_info()
            self.assertEqual((r["reason"], r["count"]), ("relaunch", 2))
            self.assertGreater(r["at"], 0)
            r["reason"] = "changed"                            # callers get a copy
            self.assertEqual(cel_port.restart_info()["reason"], "relaunch")
            cel_port._set_restart_info("start", -1)            # extra missing
            self.assertIsNone(cel_port.restart_info()["count"])
        finally:
            cel_port._state["restart"] = None
        self.assertIsNone(cel_port.restart_info())

    def test_last_exit_info(self):
        sandbox = mock.Mock()                                  # WebView renderer, always newer than our own record
        sandbox.getProcessName.return_value = "com.google.android.webview:sandboxed_process0:x"
        sandbox.getReason.return_value = 13
        rec = mock.Mock()
        rec.getProcessName.return_value = "com.example.app"
        rec.getReason.return_value, rec.getStatus.return_value = 2, 9
        rec.getTimestamp.return_value, rec.getDescription.return_value = 1700000000500, None
        records = mock.Mock()
        have = [sandbox, rec]
        records.size.side_effect, records.get.side_effect = lambda: len(have), lambda i: have[i]
        ctx = mock.Mock()
        ctx.getPackageName.return_value = "com.example.app"
        ctx.getSystemService.return_value.getHistoricalProcessExitReasons.return_value = records
        with mock.patch.object(cel_port, "android_context", return_value=ctx):
            self.assertEqual(cel_port.last_exit_info(), {"reason": "SIGNALED", "reason_code": 2, "status": 9,
                                                         "at": 1700000000.5, "description": None})
            rec.getReason.return_value = 99
            self.assertEqual(cel_port.last_exit_info()["reason"], "REASON_99")
            have[:] = [sandbox]                                # only somebody else's records: no record
            self.assertIsNone(cel_port.last_exit_info())
            have[:] = []
            self.assertIsNone(cel_port.last_exit_info())

    def test_template_calls_the_runtime_hook(self):
        java = (REPO / "template/python-chaquopy/app/src/main/java/_package_/MainActivity.java").read_text()
        for s in ('"_set_restart_info"', '"cel.restart_reason"', '"cel.restart_count"', "@RUNTIME_MODULE@"):
            self.assertIn(s, java)

    def test_app_dir_env_and_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.pop("CEL_APP_DIR", None)
            try:
                self.assertEqual(cel_port.app_dir(fallback=os.path.join(d, "fb")), os.path.join(d, "fb"))
                os.environ["CEL_APP_DIR"] = os.path.join(d, "env")
                self.assertEqual(cel_port.app_dir(fallback="/nope"), os.path.join(d, "env"))
                self.assertTrue(os.path.isdir(os.path.join(d, "env")))
            finally:
                os.environ.pop("CEL_APP_DIR", None)
                if old is not None:
                    os.environ["CEL_APP_DIR"] = old

    def test_celshell_public_and_login(self):
        c = cel_port.celshell(base=self.url)
        self.assertEqual(c.status_summary()["serial"], "S1")
        with self.assertRaises(cel_port.CelShellError) as e:
            c.status()
        self.assertEqual(e.exception.status, 401)
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("pw\n")
        try:
            c.login_from_file("app", f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(c.status()["temp_c"], 40.5)


if __name__ == "__main__":
    unittest.main()

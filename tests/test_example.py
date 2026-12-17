# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""examples/cpu-temp-dash (Kahlali version): what the page says on Kahlali, off Kahlali and after a relaunch; the saved history."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "examples" / "cpu-temp-dash" / "kahlali" / "src"
RUNTIME = REPO / "template" / "python-chaquopy" / "runtime"
sys.path[:0] = [str(RUNTIME), str(SRC)]
_tmp = tempfile.TemporaryDirectory()
with mock.patch.dict(os.environ, {"CEL_APP_DIR": _tmp.name}):   # read once, at import
    import cputemp_dash  # noqa: E402
from cputemp_dash import page  # noqa: E402
from cputemp_dash.history import History  # noqa: E402

ON = {"serial": "S1", "state": "ok"}
OFF = {"error": "nothing is listening at that address"}
EXIT = {"reason": "SIGNALED", "reason_code": 2, "status": 9, "at": 1000.0, "description": None}


def st(**kw):
    s = {"now": 2000.0, "started": 1990.0, "uptime_s": 10, "temp_c": 41.25, "source": "sysfs thermal", "temp_at": 1999.0,
         "kahlali": ON, "android": True, "restart": None, "last_exit": None, "crashes": 0, "last_crash_at": None, "runs": [],
         "sent": 0, "failed": 0, "last_error": ""}
    s.update(kw)
    return s


class PageTests(unittest.TestCase):
    def test_relaunch_and_android_exit_are_separate(self):
        v = page.view(st(restart={"reason": "relaunch", "count": 2, "at": 1990.0}, last_exit=EXIT))
        self.assertEqual(v["cel_message"], "Kahlali brought this app back.")
        self.assertIn("cel.restart_reason = relaunch", v["cel_detail"])
        self.assertIn("cel.restart_count = 2", v["cel_detail"])
        self.assertIn("killed by signal 9", v["exit_message"])
        self.assertNotIn("Kahlali", v["exit_message"])
        html = page.render(st(), {"report_url": ""})
        self.assertIn("from Kahlali", html)
        self.assertIn("standard Android, not Kahlali", html)

    def test_start_no_message_and_not_on_kahlali(self):
        self.assertIn("Kahlali started this app", page.view(st(restart={"reason": "start", "count": 0, "at": 1}))["cel_message"])
        self.assertIn("opened by hand", page.view(st())["cel_message"])
        for android in (True, False):
            v = page.view(st(kahlali=OFF, android=android))
            self.assertIn("Not on Kahlali", v["cel_message"])
            self.assertIn("Not on Kahlali", v["cel_state"])
        self.assertIn("Android apps only", page.view(st(android=False))["cel_message"])
        self.assertEqual(page.view(st(kahlali=None))["cel_message"], "checking...")
        # Kahlali said it started us, but its REST status is not reachable: still on Kahlali
        v = page.view(st(kahlali=OFF, restart={"reason": "relaunch", "count": None, "at": 1}))
        self.assertIn("On Kahlali, but", v["cel_state"])
        self.assertIn("cel.restart_count = -", v["cel_detail"])

    def test_exit_texts(self):
        self.assertIn("No record yet", page.exit_message(st()))
        self.assertIn("Not on Android", page.exit_message(st(android=False)))
        self.assertIn("the app crashed", page.exit_message(st(last_exit=dict(EXIT, reason="CRASH"))))
        self.assertIn("Last time: ended,", page.exit_message(st(last_exit=dict(EXIT, reason="REASON_99"))))

    def test_crash_counter_and_runs(self):
        run = {"at": 1002.5, "reason": "relaunch", "count": 1, "crash": 3, "crash_at": 1000.0}
        v = page.view(st(crashes=3, last_crash_at=1000.0, runs=[run]))
        self.assertIn("Pressed 3 times", v["crash_message"])
        self.assertEqual(v["crash_button"], "Simulate crash #4")
        self.assertIn("brought back by Kahlali, count 1; after crash #3 (2.5 s later)", v["runs"])
        self.assertNotIn("later", page.run_line(dict(run, at=900.0)))        # clock went backwards
        self.assertIn("no message from Kahlali", page.run_line(dict(run, reason=None, crash=None)))

    def test_page_escapes_and_is_self_contained(self):
        h = page.render(st(source="<b>$x"), {"report_url": '"><script>'})
        self.assertNotIn('"><script>', h)
        self.assertIn("&lt;b&gt;$x", h)
        self.assertNotIn("http://", h)
        self.assertNotIn("https://", h)
        for k in page.view(st()):                                            # every text has a place on the page
            self.assertIn('id="%s"' % k, h)

    def test_duration(self):
        self.assertEqual([page.duration(x) for x in (0, 59, 61, 3700, 90061)],
                         ["0 s", "59 s", "1 min 1 s", "1 h 1 min", "1 d 1 h 1 min"])


class NetworkWordsTests(unittest.TestCase):
    def test_no_errno_reaches_the_page(self):
        refused = urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
        self.assertEqual(cputemp_dash.explain(refused), "nothing is listening at that address")
        self.assertEqual(cputemp_dash.explain(urllib.error.URLError(TimeoutError())), "no answer in time")
        self.assertEqual(cputemp_dash.explain(ValueError("unknown url type")), "that is not a valid URL")
        self.assertEqual(cputemp_dash.explain(OSError(65, "No route to host")), "the network request failed")
        client = mock.Mock()
        for exc, words in ((refused, "nothing is listening"), (cputemp_dash.cel_port.CelShellError(404, "x"), "HTTP 404"),
                           (ValueError("bad json"), "not Kahlali")):
            client.status_summary.side_effect = exc
            with mock.patch.object(cputemp_dash.cel_port, "celshell", return_value=client):
                e = cputemp_dash.cel_status()["error"]
            self.assertIn(words, e)
            self.assertNotIn("Errno", e)
        client.status_summary.side_effect = None
        client.status_summary.return_value = {"hello": 1}                    # some other JSON service on that port
        with mock.patch.object(cputemp_dash.cel_port, "celshell", return_value=client):
            self.assertIn("not Kahlali", cputemp_dash.cel_status()["error"])


class HistoryTests(unittest.TestCase):
    def test_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "history.json")
            h = History(f)
            h.start_run(100.0)
            self.assertEqual(h.note_crash(150.0), 1)
            h = History(f)                                                   # the next process
            self.assertEqual((h.crashes, h.last_crash_at), (1, 150.0))
            h.note_restart({"reason": "relaunch", "count": 1})               # before start_run: not this run's record
            self.assertIsNone(h.runs[0]["reason"])
            h.start_run(152.0)
            h.note_restart(None)
            h.note_restart({"reason": "relaunch", "count": 1})
            r = History(f).runs
            self.assertEqual((r[0]["reason"], r[0]["count"], r[0]["crash"], r[0]["crash_at"]), ("relaunch", 1, 1, 150.0))
            self.assertEqual((r[1]["at"], r[1]["reason"], r[1]["crash"]), (100.0, None, None))
            h = History(f)
            h.start_run(300.0)                                               # a later start is not "after crash #1"
            self.assertIsNone(h.runs[0]["crash"])
            for i in range(10):
                h.start_run(400.0 + i)
            self.assertEqual(len(History(f).runs), 5)

    def test_bad_file_and_unwritable_dir(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "history.json")
            for bad in ("", "[]", '{"crashes": 1}', '{"crashes":"x","last_crash_at":0,"pending":null,"runs":[]}'):
                Path(f).write_text(bad)
                self.assertEqual(History(f).crashes, 0)
            h = History(os.path.join(d, "no", "such", "dir.json"))
            with self.assertLogs("cputemp", "WARNING"):
                self.assertEqual(h.note_crash(1.0), 1)


class ServerTests(unittest.TestCase):
    def test_state_and_page(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), cputemp_dash.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d" % srv.server_address[1]
        try:
            s = json.load(urllib.request.urlopen(url + "/api/state"))
            self.assertIsNone(s["restart"])                                  # Linux
            self.assertIsNone(s["last_exit"])
            for k in ("temp_c", "source", "sent", "failed", "last_error", "started", "kahlali"):
                self.assertIn(k, s)
            with mock.patch.object(cputemp_dash.cel_port, "restart_info",
                                   return_value={"reason": "relaunch", "count": 1, "at": 1.0}):
                s = json.load(urllib.request.urlopen(url + "/api/state"))
                self.assertEqual(s["view"]["cel_message"], "Kahlali brought this app back.")
                self.assertIn(b"Kahlali brought this app back.", urllib.request.urlopen(url + "/").read())
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url + "/nope")
            e.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_crash_button_then_restart(self):
        """The real program in its own process: it ends with an uncaught error, starts again, knows about the crash."""
        run = textwrap.dedent("""
            import http.server, cel_port, cputemp_dash
            cel_port._set_restart_info("start", 0)
            class S(http.server.ThreadingHTTPServer):
                def __init__(self, addr, h):
                    super().__init__(("127.0.0.1", 0), h)
                    print(self.server_address[1], flush=True)
            cputemp_dash.ThreadingHTTPServer = S
            cputemp_dash.main()
            """)
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, CEL_APP_DIR=d, CEL_URL="http://127.0.0.1:9", PYTHONPATH="%s:%s" % (SRC, RUNTIME))

            def start():
                p = subprocess.Popen([sys.executable, "-c", run], env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True)
                return p, "http://127.0.0.1:%s" % p.stdout.readline().strip()

            p, url = start()
            try:
                urllib.request.urlopen(url + "/crash", data=b"", timeout=10).read()
                self.assertEqual(p.wait(10), 1)
                self.assertIn("RuntimeError: simulated crash #1", p.stderr.read())
            finally:
                p.kill(), p.wait(), p.stdout.close(), p.stderr.close()
            time.sleep(0.1)
            p, url = start()
            try:
                s = json.load(urllib.request.urlopen(url + "/api/state", timeout=10))
                self.assertEqual(s["crashes"], 1)
                self.assertEqual(s["runs"][0]["crash"], 1)
                self.assertIn("after crash #1", s["view"]["runs"])
                self.assertEqual(s["runs"][1]["reason"], "start")            # noted although nobody opened the page
                self.assertEqual(s["view"]["crash_button"], "Simulate crash #2")
            finally:
                p.kill(), p.wait(), p.stdout.close(), p.stderr.close()


if __name__ == "__main__":
    unittest.main()

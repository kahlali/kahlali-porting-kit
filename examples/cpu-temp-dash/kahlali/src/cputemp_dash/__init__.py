# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""cpu-temp-dash, ported to Kahlali. Same program as ../../linux/cputemp.py; every change needed to move it is marked
"PORT:". The page also shows what happens when Kahlali brings the app back; those parts are marked "KAHLALI:".

Runs on both:
  Linux:   PYTHONPATH=src:../../../template/python-chaquopy/runtime python3 -m cputemp_dash
  Kahlali:  ../../../kahlali-build .   ->  dist/*.apk  ->  upload in the console, lock
"""
import glob
import json
import logging
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import cel_port                                 # PORT: app_dir()/celshell() work on Linux and Android
from . import page
from .history import History

log = logging.getLogger("cputemp")                 # PORT: log to stdout (-> logcat on Android) instead of /var/log

# PORT: state lives in the app's private dir (Android: Context.getFilesDir(); Linux: the old /var/lib path).
DATA_DIR = cel_port.app_dir(fallback="/var/lib/cpu-temp-dash")  # kahlali-port-check: ignore (Linux fallback only)
STATE_FILE = os.path.join(DATA_DIR, "state.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
# PORT: high port, local only (the app's own WebView shows it; adb forward / docker -p if you need it outside).
LISTEN = ("127.0.0.1", 8000)
# PORT: the collector URL is a setting, not a constant; empty = reporting off.
# The LED (GPIO) is gone: GPIO is not in the Kahlali community edition.
DEFAULTS = {"report_url": "", "interval_s": 30}

state = {"temp_c": None, "source": "", "sent": 0, "failed": 0, "last_error": "", "started": time.time(),
         "temp_at": None, "kahlali": None}
_started_mono = time.monotonic()
# KAHLALI: starts and simulated crashes, kept in app_dir() so the page still knows them after a restart.
history = History(os.path.join(DATA_DIR, "history.json"))
_crash = []                                        # number of the simulated crash, once the button was pressed


def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return dict(DEFAULTS, **json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(s):
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f)
    os.replace(tmp, SETTINGS_FILE)


def read_temp_c():
    """PORT: sysfs thermal zones are often not readable by Android apps (SELinux). Fall back to the battery
    temperature broadcast; containers usually have neither, which is reported honestly as 'unavailable'."""
    temps = []
    for p in glob.glob("/sys/class/thermal/thermal_zone*/temp"):  # kahlali-port-check: ignore (tried first, may be denied)
        try:
            with open(p) as f:
                temps.append(int(f.read().strip()) / 1000.0)
        except (OSError, ValueError):
            pass
    if temps:
        return max(temps), "sysfs thermal"
    t = cel_port.battery_temp_c()
    if t is not None:
        return t, "android battery"
    return None, "unavailable"


def explain(e):
    """A network error in words for the page (the exception itself goes to the log)."""
    if isinstance(e, urllib.error.HTTPError):
        return "the server answered HTTP %d" % e.code
    cause = e.reason if isinstance(e, urllib.error.URLError) else e
    if isinstance(cause, ConnectionRefusedError):
        return "nothing is listening at that address"
    if isinstance(cause, (socket.timeout, TimeoutError)):
        return "no answer in time"
    if isinstance(cause, socket.gaierror):
        return "host name not found"
    if isinstance(cause, ValueError):
        return "that is not a valid URL"
    return "the network request failed"


def cel_status():
    """PORT: ask the Kahlali supervisor (CelShell) for a coarse status - public endpoint, no login needed."""
    try:
        s = cel_port.celshell().status_summary()
        if isinstance(s, dict) and "serial" in s:
            return s
        why = "what answered is not Kahlali"
    except cel_port.CelShellError as e:
        why = "what answered is not Kahlali (HTTP %d)" % e.status
    except ValueError as e:                         # some other web server on that port
        log.debug("kahlali status: %s", e)
        why = "what answered is not Kahlali"
    except Exception as e:                          # not on Kahlali (plain Linux, plain Android), or CelShell not reachable
        log.debug("kahlali status: %s", e)
        why = explain(e)
    return {"error": why}


def report_loop():
    while True:
        cel_port.alive()                            # KAHLALI: still working (what sd_notify WATCHDOG=1 is for systemd)
        s = load_settings()
        state["temp_c"], state["source"] = read_temp_c()
        state["temp_at"] = time.time()
        state["kahlali"] = cel_status()
        cel_port.alive()
        history.note_restart(cel_port.restart_info())   # KAHLALI: recorded even if nobody opens the page
        serial = state["kahlali"].get("serial") or os.uname().nodename
        if s["report_url"]:
            body = json.dumps({"device": serial, "temp_c": state["temp_c"], "source": state["source"],
                               "ts": int(time.time())}).encode()
            try:
                req = urllib.request.Request(s["report_url"], data=body, headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=5).read()
                state["sent"] += 1
                state["last_error"] = ""
            except Exception as e:
                state["failed"] += 1
                state["last_error"] = explain(e)
                log.warning("report failed: %s", e)
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
        wait(max(5, int(s["interval_s"])))


def wait(seconds):
    """KAHLALI: sleep in short pieces, so a long interval is not taken for a program that is stuck."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        cel_port.alive()
        time.sleep(min(left, 10))


def exit_info():
    """KAHLALI: standard Android, shown next to the Kahlali message for comparison."""
    try:
        return cel_port.last_exit_info()
    except Exception as e:                          # a missing record must never take the page down
        log.warning("last exit info: %s", e)
        return None


def snapshot():
    """Everything the page shows; /api/state returns the same thing, so the page can update itself in place."""
    restart = cel_port.restart_info()               # KAHLALI: what Kahlali said when it started this run (None on Linux)
    history.note_restart(restart)
    now = time.time()
    out = dict(state, now=now, uptime_s=int(time.monotonic() - _started_mono), android=cel_port.is_android(),
               restart=restart, last_exit=exit_info(), crashes=history.crashes, last_crash_at=history.last_crash_at,
               runs=history.runs)
    out["view"] = page.view(out)
    return out


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            return self._send(200, json.dumps(snapshot()).encode(), "application/json")
        if path != "/":
            return self._send(404, b"not found", "text/plain")
        self._send(200, page.render(snapshot(), load_settings()).encode())

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if self.path == "/settings":
            s = load_settings()
            s["report_url"] = parse_qs(raw.decode()).get("report_url", [""])[0].strip()
            save_settings(s)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
        elif self.path == "/ingest":                # tiny collector, handy for a self-test (report_url = this)
            log.info("ingest %s", raw.decode(errors="replace"))
            self._send(200, b"{}", "application/json")
        elif self.path == "/crash":                 # KAHLALI: demo of Kahlali self-healing - main() raises, see there
            history.note_restart(cel_port.restart_info())
            n = history.note_crash(time.time())     # written to disk first: the next process reads it
            log.warning("simulated crash #%d requested", n)
            self._send(200, b"{}", "application/json")
            _crash.append(n)
            self.server.shutdown()
        else:
            self._send(404, b"not found", "text/plain")

    def log_message(self, fmt, *args):
        log.debug(fmt, *args)


def main():
    # PORT: no root check, no daemonizing; Kahlali (CelShell) starts and restarts us, like systemd Restart=always.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    log.info("starting; data dir %s; android=%s", DATA_DIR, cel_port.is_android())
    history.start_run(state["started"])
    threading.Thread(target=report_loop, daemon=True, name="report").start()
    server = ThreadingHTTPServer(LISTEN, Handler)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    if _crash:                                      # KAHLALI: an exception nobody catches. In the APK, on_exit = "crash"
        raise RuntimeError("simulated crash #%d" % _crash[0])   # turns it into a real app crash (REASON_CRASH)

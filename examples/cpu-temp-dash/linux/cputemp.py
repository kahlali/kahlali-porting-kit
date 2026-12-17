#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""cpu-temp-dash (Linux original): read the CPU temperature, report it over HTTP every 30 s, and serve a small
status page. Written the way small Linux device apps usually are - on purpose, so the porting checker has
something to find. The ported version is in ../kahlali/.

Install: copy to /opt/cpu-temp-dash/, enable cpu-temp-dash.service, runs as root.
"""
import glob
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPORT_URL = "http://192.168.10.50:9000/report"   # collector on the plant network
STATE_FILE = "/var/lib/cpu-temp-dash/state.json"
LOG_FILE = "/var/log/cpu-temp-dash.log"
LED = "/sys/class/gpio/gpio17/value"              # status LED blinks on every report
PORT = 80
INTERVAL = 30

state = {"temp_c": None, "sent": 0, "failed": 0, "last_error": "", "started": time.time()}


def log(msg):
    with open(LOG_FILE, "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def read_temp_c():
    temps = []
    for p in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try:
            with open(p) as f:
                temps.append(int(f.read().strip()) / 1000.0)
        except (OSError, ValueError):
            pass
    return max(temps) if temps else None


def blink():
    try:
        with open(LED, "w") as f:
            f.write("1")
        time.sleep(0.1)
        with open(LED, "w") as f:
            f.write("0")
    except OSError:
        pass


def report_loop():
    while True:
        state["temp_c"] = read_temp_c()
        body = json.dumps({"host": os.uname().nodename, "temp_c": state["temp_c"], "ts": int(time.time())}).encode()
        try:
            req = urllib.request.Request(REPORT_URL, data=body, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=5).read()
            state["sent"] += 1
            blink()
        except Exception as e:
            state["failed"] += 1
            state["last_error"] = str(e)
            log("report failed: %s" % e)
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
        time.sleep(INTERVAL)


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>CPU temperature</title><style>body{font:16px system-ui;margin:2em}b{font-size:3em}</style>
<h1>CPU temperature</h1><p><b>%s</b> &deg;C</p><p>reports sent %d, failed %d</p><p>%s</p>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        t = state["temp_c"]
        out = (PAGE % ("-" if t is None else "%.1f" % t, state["sent"], state["failed"], state["last_error"])).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(out)


def main():
    if os.geteuid() != 0:
        sys.exit("must run as root (port 80, /var/log)")
    log("starting")
    threading.Thread(target=report_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()

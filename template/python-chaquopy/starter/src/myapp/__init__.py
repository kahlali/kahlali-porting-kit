# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Starter app: a tiny web page that shows the Kahlali status. Replace with your code.

Run on Linux:   PYTHONPATH=src:<kit>/template/python-chaquopy/runtime python3 -m myapp   (then open http://127.0.0.1:8000/)
                (after `./kahlali-build --init myapp` in the kit folder: cd myapp; <kit> is then ..)
On Kahlali:      kahlali-build . ; upload dist/*.apk in the console and lock it.
"""
import html
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cel_port
from cel_port import celshell, is_android

log = logging.getLogger("myapp")
PORT = 8000


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            st = celshell().status_summary()
        except Exception as e:  # not on Kahlali, or CelShell not reachable
            st = {"error": str(e)}
        body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                "<title>My App</title><h1>My App</h1><p>Android: %s</p><pre>%s</pre>"
                % (is_android(), html.escape(json.dumps(st, indent=1, ensure_ascii=False)))).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        log.info(fmt, *args)


class Server(ThreadingHTTPServer):
    def service_actions(self):                      # called by serve_forever() every half second
        cel_port.alive()                            # put this in your own work loop (see alive_timeout_s)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    log.info("serving on 127.0.0.1:%d", PORT)
    Server(("127.0.0.1", PORT), Handler).serve_forever()

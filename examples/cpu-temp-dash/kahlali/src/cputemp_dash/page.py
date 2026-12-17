# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""The web page. view() turns the program's state into short texts; the page fetches /api/state once a second and
puts those texts in place, so it updates without reloading. Plain HTML/CSS/JS, nothing from outside."""
import html
import time
from string import Template


def clock(t):
    return "-" if t is None else time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def duration(s):
    s = max(0, int(s))
    d, h, m = s // 86400, s // 3600 % 24, s // 60 % 60
    if d:
        return "%d d %d h %d min" % (d, h, m)
    if h:
        return "%d h %d min" % (h, m)
    return "%d min %d s" % (m, s % 60) if m else "%d s" % s


def on_kahlali(s):
    """True / False / None (not asked yet)."""
    if s["restart"]:
        return True
    return None if s["kahlali"] is None else "serial" in s["kahlali"]


def cel_state(s):
    h = s["kahlali"]
    if h is None:
        return "checking..."
    if "serial" in h:
        return "On Kahlali, serial %s" % h["serial"] + (" (%s)" % h["state"] if h.get("state") else "")
    if s["restart"]:
        return "On Kahlali, but its status could not be read: %s" % h["error"]
    return "Not on Kahlali (local Kahlali service: %s)" % h["error"]


def cel_message(s):
    """What Kahlali itself said about this start (cel_port.restart_info())."""
    r = s["restart"]
    if r:
        if r["reason"] == "relaunch":
            return "Kahlali brought this app back."
        if r["reason"] == "start":
            return "Kahlali started this app (first start since Kahlali came up or since this became the managed app)."
        return "Kahlali started this app."
    where = on_kahlali(s)
    if where is None:
        return "checking..."
    if not where:
        return "Not on Kahlali, so there is no message from it."
    if not s["android"]:
        return "Kahlali is here, but it sends this message to Android apps only."
    return "No message: opened by hand, or not the managed app in front."


def cel_detail(s):
    r = s["restart"]
    if not r:
        return ""
    return "cel.restart_reason = %s\ncel.restart_count = %s" % (r["reason"], "-" if r["count"] is None else r["count"])


EXIT_TEXT = {"EXIT_SELF": "the app exited by itself", "LOW_MEMORY": "the system was low on memory",
             "CRASH": "the app crashed", "CRASH_NATIVE": "native code crashed", "ANR": "the app stopped responding",
             "USER_REQUESTED": "stopped by the user or the system", "USER_STOPPED": "the user was stopped",
             "PACKAGE_UPDATED": "the app was updated", "PERMISSION_CHANGE": "a permission changed"}


def exit_message(s):
    """Standard Android, on any device: why the process ended last time (cel_port.last_exit_info())."""
    e = s["last_exit"]
    if not e:
        return "No record yet." if s["android"] else "Not on Android, so there is no record."
    what = "killed by signal %d" % e["status"] if e["reason"] == "SIGNALED" else EXIT_TEXT.get(e["reason"], "ended")
    return "Last time: %s, at %s." % (what, clock(e["at"]))


def exit_detail(s):
    e = s["last_exit"]
    if not e:
        return ""
    return "reason = %s (%d), status = %d" % (e["reason"], e["reason_code"], e["status"]) + \
        ("\n%s" % e["description"] if e["description"] else "")


def crash_message(s):
    if not s["crashes"]:
        return "Never pressed."
    return "Pressed %d time%s, last at %s." % (s["crashes"], "" if s["crashes"] == 1 else "s", clock(s["last_crash_at"]))


def run_line(r):
    if r["reason"]:
        what = {"relaunch": "brought back by Kahlali", "start": "started by Kahlali"}.get(r["reason"], "Kahlali: " + r["reason"])
        what += "" if r["count"] is None else ", count %d" % r["count"]
    else:
        what = "no message from Kahlali"
    if r["crash"]:
        what += "; after crash #%d" % r["crash"]
        s = r["at"] - r["crash_at"]
        if 0 <= s < 86400:                          # a clock change in between would make it nonsense
            what += " (%.1f s later)" % s
    return "%s\n  %s" % (clock(r["at"]), what)


def view(s):
    """Text for each element id of the page."""
    return {
        "now": clock(s["now"]), "started": clock(s["started"]), "uptime": duration(s["uptime_s"]),
        "temp": "-" if s["temp_c"] is None else "%.1f" % s["temp_c"],
        "source": s["source"] + (", read at %s" % clock(s["temp_at"])[11:] if s["temp_at"] else ""),
        "cel_state": cel_state(s), "cel_message": cel_message(s), "cel_detail": cel_detail(s),
        "exit_message": exit_message(s), "exit_detail": exit_detail(s), "crash_message": crash_message(s),
        "crash_button": "Simulate crash #%d" % (s["crashes"] + 1),
        "runs": "\n".join(run_line(r) for r in s["runs"]) or "-",
        "reports": "%d sent, %d failed" % (s["sent"], s["failed"]) + (" (%s)" % s["last_error"] if s["last_error"] else ""),
    }


PAGE = Template("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><title>CPU temperature</title>
<noscript><meta http-equiv="refresh" content="10"></noscript>
<style>
:root{--bg:#f6f7f8;--card:#fff;--fg:#1b1f23;--dim:#57606a;--line:#d8dee4;--kahlali:#1a6b4f;--btn:#b42318}
@media(prefers-color-scheme:dark){:root{--bg:#14171a;--card:#1d2125;--fg:#e8eaed;--dim:#a2abb4;--line:#343a40;
--kahlali:#6fcfa8;--btn:#c9372c}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:44rem;padding:1rem;background:var(--bg);color:var(--fg);font:16px/1.45 system-ui,sans-serif}
h1{font-size:1.25rem;margin:.25rem 0 .75rem}
h2{font-size:1rem;margin:0 0 .5rem}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.9rem 1rem;margin:0 0 .75rem}
p{margin:.25rem 0}
.dim,dt{color:var(--dim);font-size:.875rem}
.big{font-size:3rem;font-weight:600;line-height:1.1}
dl{display:grid;grid-template-columns:6.5rem 1fr;align-items:baseline;gap:.25rem .5rem;margin:.75rem 0 0}
dd{margin:0}
dd,.big{font-variant-numeric:tabular-nums}
.tag{display:inline-block;border:1px solid var(--dim);color:var(--dim);border-radius:999px;font-size:.75rem;
font-weight:400;padding:0 .5rem;margin-left:.4rem}
.tag.kahlali{border-color:var(--kahlali);color:var(--kahlali)}
pre{margin:.35rem 0 0;font:.8125rem/1.5 ui-monospace,monospace;color:var(--dim);white-space:pre-wrap;overflow-wrap:anywhere}
pre:empty{display:none}
button{font:inherit;min-height:44px;padding:.4rem 1rem;border-radius:6px;border:1px solid var(--line);
background:var(--bg);color:var(--fg)}
button.crash{background:var(--btn);border-color:var(--btn);color:#fff;margin-top:.5rem}
label{display:block}
input{font:inherit;width:100%;min-height:44px;padding:.4rem .6rem;margin:.25rem 0 .5rem;border:1px solid var(--line);
border-radius:6px;background:var(--bg);color:var(--fg)}
#offline{border-color:var(--btn)}
[hidden]{display:none}
</style></head><body>
<h1>CPU temperature</h1>
<section id="offline" hidden>The program is not answering. It may be restarting; this page keeps trying.</section>
<section><p><span class="big" id="temp">$temp</span> &deg;C</p><p class="dim" id="source">$source</p>
<dl><dt>Time now</dt><dd id="now">$now</dd><dt>Started at</dt><dd id="started">$started</dd>
<dt>Running for</dt><dd id="uptime">$uptime</dd><dt>Platform</dt><dd id="cel_state">$cel_state</dd></dl></section>
<section><h2>This start <span class="tag kahlali">from Kahlali</span></h2>
<p id="cel_message">$cel_message</p><pre id="cel_detail">$cel_detail</pre></section>
<section><h2>Last exit <span class="tag">standard Android, not Kahlali</span></h2>
<p id="exit_message">$exit_message</p><pre id="exit_detail">$exit_detail</pre></section>
<section><h2>Simulated crash</h2>
<p class="dim">The program raises an error that nothing catches, so the app crashes. Kahlali brings the managed app back:
when locked, after a crash or a kill; when unlocked (default setting), only after a crash or when it stops responding.</p>
<p id="crash_message">$crash_message</p>
<form method="post" action="/crash" id="crash"><button class="crash" id="crash_button">$crash_button</button></form></section>
<section><h2>Latest starts</h2><pre id="runs">$runs</pre></section>
<section><h2>Reports</h2><p id="reports">$reports</p>
<form method="post" action="/settings"><label class="dim" for="report_url">Report URL (empty = off)</label>
<input name="report_url" id="report_url" value="$report_url" inputmode="url" autocapitalize="off"><button>Save</button></form></section>
<script>
(function () {
  var offline = document.getElementById("offline");
  function put(view) {
    for (var id in view) {
      var e = document.getElementById(id);
      if (e && e.textContent !== view[id]) e.textContent = view[id];
    }
  }
  function tick() {
    var abort = new AbortController(), timer = setTimeout(function () { abort.abort(); }, 4000);
    fetch("/api/state", {cache: "no-store", signal: abort.signal}).then(function (r) { return r.json(); })
      .then(function (s) { put(s.view); offline.hidden = true; }, function () { offline.hidden = false; })
      .then(function () { clearTimeout(timer); setTimeout(tick, 1000); });
  }
  document.getElementById("crash").addEventListener("submit", function (ev) {
    ev.preventDefault();                            // stay on this page; it shows "not answering" until we are back
    fetch("/crash", {method: "POST"}).catch(function () {});
  });
  tick();
})();
</script></body></html>
""")


def render(s, settings):
    values = dict(view(s), report_url=settings["report_url"])
    return PAGE.substitute({k: html.escape(str(v)) for k, v in values.items()})

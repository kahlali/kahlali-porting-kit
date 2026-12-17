# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""cel_port: small helpers so the same Python code runs on Linux and inside a Kahlali APK.

  from cel_port import is_android, app_dir, cache_dir, celshell

  app_dir()          writable private dir (Android: Context.getFilesDir(); Linux: $CEL_APP_DIR or the fallback)
  cache_dir()        temp dir (Android: Context.getCacheDir(); Linux: $CEL_CACHE_DIR or /tmp/<name>)
  celshell()         client for the Kahlali CelShell local REST API (http://127.0.0.1:8080/api/v1/)
  alive()            call it in your work loop: in the APK a program that stops calling it is restarted
  battery_temp_c()   Android battery temperature (no permission needed), None if unknown
  restart_info()     what Kahlali said when it started this run (relaunch / start + count), None if it did not
  last_exit_info()   why this app ended last time (standard Android, any device), None if unknown
  bind_cel_service(action)   IBinder of a Kahlali AIDL service (needs cel-api-stubs.jar to use it)

Only the standard library is used. Copy this file into your Linux project if you want the same import there.
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

__all__ = ["is_android", "app_dir", "cache_dir", "native_lib_dir", "package_name", "celshell", "CelShell",
           "CelShellError", "alive", "battery_temp_c", "bind_cel_service", "android_context", "restart_info", "last_exit_info"]

_state = {"android": False, "files": None, "cache": None, "native": None, "pkg": None, "restart": None,
          "alive_at": None, "watchdog": None}


def _init_android(files_dir, cache_dir_, native_dir, pkg):
    """Called once by the APK's Application.onCreate (CelPortApp.java). Not for app code."""
    _state.update(android=True, files=files_dir, cache=cache_dir_, native=native_dir, pkg=pkg)
    os.environ.setdefault("CEL_APP_DIR", files_dir)
    os.environ.setdefault("CEL_CACHE_DIR", cache_dir_)
    os.environ.setdefault("CEL_NATIVE_LIB_DIR", native_dir)
    os.environ.setdefault("HOME", files_dir)


def _set_restart_info(reason, count):
    """Called by the APK's MainActivity with the extras of the intent that opened it. Not for app code."""
    count = int(count)
    _state["restart"] = {"reason": str(reason), "count": count if count >= 0 else None, "at": time.time()}


def _java(name):
    """A class of the APK's Java shell."""
    from java import jclass  # noqa: Chaquopy
    return jclass("com.coreedgelab.cel.port." + name)


def _crash_on_thread_error():
    """Called by the APK's Application.onCreate when cel-app.toml has on_thread_error = "crash". Not for app code."""
    previous = threading.excepthook

    def hook(args):
        previous(args)                              # the usual traceback first
        if args.exc_type is None or issubclass(args.exc_type, SystemExit):
            return
        _java("PyRunner").crash("Python thread %s raised %s: %s" % (
            args.thread.name if args.thread else "?", args.exc_type.__name__, args.exc_value))

    threading.excepthook = hook


def is_android():
    return _state["android"] or hasattr(sys, "getandroidapilevel")


def app_dir(fallback=None, create=True):
    """Writable private directory. On Linux: $CEL_APP_DIR, else `fallback`, else ~/.local/share/kahlali-app."""
    d = _state["files"] or os.environ.get("CEL_APP_DIR") or fallback or \
        os.path.join(os.path.expanduser("~"), ".local", "share", "kahlali-app")
    if create:
        os.makedirs(d, exist_ok=True)
    return d


def cache_dir(fallback=None, create=True):
    d = _state["cache"] or os.environ.get("CEL_CACHE_DIR") or fallback or "/tmp/kahlali-app"  # kahlali-port-check: ignore
    if create:
        os.makedirs(d, exist_ok=True)
    return d


def native_lib_dir():
    """Where the APK's .so files are extracted - the only place an Android app may execute files from."""
    return _state["native"] or os.environ.get("CEL_NATIVE_LIB_DIR")


def package_name():
    return _state["pkg"]


def android_context():
    """android.app.Application (Chaquopy Java object), or None when not on Android."""
    if not is_android():
        return None
    from com.chaquo.python import Python  # noqa: provided by Chaquopy at runtime
    return Python.getPlatform().getApplication()


def alive():
    """Say "I am still working". Call it from the loop that does the work, once per round and after every step that
    may take long. The first call turns the check on; from then on, if no call comes for [android].alive_timeout_s
    seconds (cel-app.toml, default 60, 0 = never), the APK's watchdog crashes the process and Kahlali brings the app
    back. A program that never calls it is not checked. Does nothing on Linux. Cheap: call it as often as you like.

    It must come from the code that has to keep going. A timer thread that only calls alive() would keep saying
    "fine" while the real work is stuck."""
    if not is_android():
        return
    now = time.monotonic()
    if _state["alive_at"] is not None and 0 <= now - _state["alive_at"] < 0.5:
        return
    _state["alive_at"] = now
    if _state["watchdog"] is None:
        try:
            _state["watchdog"] = _java("Watchdog")
        except Exception as e:                      # packaged with an older template: no watchdog in this APK
            _state["watchdog"] = False
            print("cel_port.alive(): no watchdog in this APK (%s)" % e, file=sys.stderr)
    if _state["watchdog"]:
        _state["watchdog"].alive()


def battery_temp_c():
    """Battery temperature from the sticky ACTION_BATTERY_CHANGED broadcast (no permission). None if unavailable
    (containers and boards without a battery usually report nothing)."""
    ctx = android_context()
    if ctx is None:
        return None
    from java import jclass  # noqa: Chaquopy
    Intent, IntentFilter = jclass("android.content.Intent"), jclass("android.content.IntentFilter")
    i = ctx.registerReceiver(None, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    if i is None:
        return None
    t = i.getIntExtra("temperature", -10000)
    return None if t <= -1000 else t / 10.0


def restart_info():
    """What Kahlali put in the intent when it started this run of the managed app, or None.

    {"reason": "relaunch" | "start", "count": int or None, "at": epoch seconds}
      reason  cel.restart_reason. "relaunch": Kahlali had started this app before and brought it back.
              "start": the first start since the Kahlali supervisor came up, or since this became the managed app.
      count   cel.restart_count. Crashes in a row; Kahlali resets it after the app has stayed up for a while, and an
              app update is not a crash (so "relaunch" with 0 is normal).

    None: Linux; opened by hand; not on Kahlali, or not the managed app; a managed app in the background role (Kahlali
    binds its service instead of opening the screen). The foreground service can be running a moment before the
    screen is opened, so ask when you need it, not once at import. Any app can put these extras in an intent: show
    and log them, do not base a security decision on them."""
    return dict(_state["restart"]) if _state["restart"] else None


_EXIT_REASONS = {0: "UNKNOWN", 1: "EXIT_SELF", 2: "SIGNALED", 3: "LOW_MEMORY", 4: "CRASH", 5: "CRASH_NATIVE", 6: "ANR",
                 7: "INITIALIZATION_FAILURE", 8: "PERMISSION_CHANGE", 9: "EXCESSIVE_RESOURCE_USAGE",
                 10: "USER_REQUESTED", 11: "USER_STOPPED", 12: "DEPENDENCY_DIED", 13: "OTHER", 14: "FREEZER",
                 15: "PACKAGE_STATE_CHANGE", 16: "PACKAGE_UPDATED"}   # android.app.ApplicationExitInfo.REASON_*


def last_exit_info():
    """Why this app's own process ended last time: the newest android.app.ApplicationExitInfo of the process named
    like the package (a WebView's sandboxed processes leave records too). Standard Android (no permission, not a Kahlali
    feature). {"reason": "SIGNALED", "reason_code": 2, "status": 9, "at": epoch seconds,
    "description": str or None}. None on Linux, or when Android has no record (yet)."""
    ctx = android_context()
    if ctx is None:
        return None
    pkg = str(ctx.getPackageName())
    records = ctx.getSystemService("activity").getHistoricalProcessExitReasons(pkg, 0, 0)   # 0 = all kept, newest first
    r = next((x for x in (records.get(i) for i in range(records.size())) if str(x.getProcessName()) == pkg), None)
    if r is None:
        return None
    code, description = int(r.getReason()), r.getDescription()
    return {"reason": _EXIT_REASONS.get(code, "REASON_%d" % code), "reason_code": code, "status": int(r.getStatus()),
            "at": r.getTimestamp() / 1000.0, "description": None if description is None else str(description)}


def bind_cel_service(action, timeout_ms=3000):
    """IBinder for a Kahlali AIDL service, e.g. 'com.coreedgelab.cel.net.ICelNetwork'. With the SDK stub jar in
    your project: jclass('com.coreedgelab.cel.net.ICelNetwork$Stub').asInterface(binder). None if unavailable."""
    ctx = android_context()
    if ctx is None:
        return None
    return _java("CelBinder").bind(ctx, action, timeout_ms)


# ---------------------------------------------------------------- CelShell REST client
# Same /api/v1 on Kahlali Android and Kahlali Linux. Contract: cel/data/shell-contract/openapi.json in the Kahlali
# platform repo (endpoints marked x-cel-customer are for customer apps and are only ever added, never removed).

class CelShellError(Exception):
    def __init__(self, status, body):
        super().__init__("HTTP %s: %s" % (status, body))
        self.status, self.body = status, body


class CelShell:
    """Minimal client. Public endpoints work without login: status_summary(). Others need login(); give the app
    its own account with the `user` role and keep the password in a file in app_dir(), not in the source."""

    def __init__(self, base=None, token=None, timeout=5):
        self.base = (base or os.environ.get("CEL_URL", "http://127.0.0.1:8080")).rstrip("/") + "/api/v1/"
        self.token, self.timeout = token, timeout

    def call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path.lstrip("/"), method=method,
                                     data=None if body is None else json.dumps(body).encode())
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                b = json.loads(raw) if raw else None
            except ValueError:
                b = raw.decode(errors="replace")
            raise CelShellError(e.code, b)

    def get(self, path):
        return self.call("GET", path)

    # -- public (no login)
    def status_summary(self):
        """{state, serial, transport_active, ...} - coarse status, no login, no sensitive data."""
        return self.get("status/summary")

    # -- needs a token
    def login(self, user, password):
        o = self.call("POST", "auth/login", {"user": user, "pass": password})
        self.token = o["token"]
        return o

    def login_from_file(self, user, password_file):
        with open(password_file) as f:
            return self.login(user, f.read().strip())

    def status(self):
        """CPU %, temperature, uptime... (roles admin/engineer/hw/user)."""
        return self.get("status")


def celshell(**kw):
    return CelShell(**kw)

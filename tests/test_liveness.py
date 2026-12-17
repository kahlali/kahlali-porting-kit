# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Stuck programs are noticed, and the background role runs the program: cel_port.alive(), on_thread_error, the
cel-app.toml keys, and (with a JDK on PATH; skipped without) the template's Java watchdog on a desktop JVM."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = REPO / "template" / "python-chaquopy"
JAVA = TEMPLATE / "app" / "src" / "main" / "java" / "_package_"
sys.path[:0] = [str(TEMPLATE / "runtime"), str(REPO / "builder"), str(REPO / "tools")]
import cel_port  # noqa: E402

PKG = "com.example.shell"


class AliveTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(cel_port._state.update, android=False, alive_at=None, watchdog=None)

    def test_linux_is_a_no_op(self):
        with mock.patch.object(cel_port, "_java", side_effect=AssertionError("no Java on Linux")):
            self.assertIsNone(cel_port.alive())

    def test_android_calls_java_and_not_too_often(self):
        java, now = mock.Mock(), [100.0]
        cel_port._state.update(android=True)
        with mock.patch.object(cel_port, "_java", return_value=java) as get, \
                mock.patch.object(cel_port.time, "monotonic", lambda: now[0]):
            for step, calls in ((0, 1), (0.1, 1), (0.3, 1), (0.2, 2), (10, 3), (0, 3)):
                now[0] += step
                cel_port.alive()
                self.assertEqual(java.alive.call_count, calls)
        get.assert_called_once_with("Watchdog")

    def test_older_template_without_watchdog(self):
        cel_port._state.update(android=True)
        now = [0.0]
        with mock.patch.object(cel_port, "_java", side_effect=RuntimeError("NoClassDefFoundError")) as get, \
                mock.patch.object(cel_port.time, "monotonic", lambda: now[0]), \
                mock.patch.object(sys, "stderr") as err:
            for _ in range(3):
                now[0] += 1
                cel_port.alive()                    # must not take the program down
        self.assertEqual(get.call_count, 1)
        self.assertTrue(err.write.called)


class ThreadErrorTests(unittest.TestCase):
    def run_hook(self, target):
        shown, java, before = [], mock.Mock(), threading.excepthook
        threading.excepthook = lambda args: shown.append(args.exc_type)
        try:
            with mock.patch.object(cel_port, "_java", return_value=java):
                cel_port._crash_on_thread_error()
                t = threading.Thread(target=target, name="worker")
                t.start()
                t.join()
        finally:
            threading.excepthook = before
        return shown, java.crash

    def test_exception_in_a_thread_crashes(self):
        def bad():
            raise ValueError("boom")
        shown, crash = self.run_hook(bad)
        self.assertEqual(shown, [ValueError])       # the traceback is still printed
        crash.assert_called_once_with("Python thread worker raised ValueError: boom")

    def test_system_exit_and_normal_end_do_not(self):
        for f in (lambda: sys.exit(3), lambda: None):
            self.assertFalse(self.run_hook(f)[1].called)

    def test_pool_exceptions_do_not(self):          # they are kept in the future, as documented
        def pool():
            with ThreadPoolExecutor(1) as p:
                p.submit(lambda: 1 / 0).exception()
        self.assertFalse(self.run_hook(pool)[1].called)

    def test_web_request_exceptions_do_not(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import urllib.request

        class Bad(BaseHTTPRequestHandler):
            def do_GET(self):
                raise ValueError("boom")

        def serve_one():
            with ThreadingHTTPServer(("127.0.0.1", 0), Bad) as s:
                s.handle_error = lambda *a: None    # keep the test output quiet
                t = threading.Thread(target=s.handle_request)
                t.start()
                with self.assertRaises(OSError):
                    urllib.request.urlopen("http://127.0.0.1:%d/" % s.server_address[1], timeout=5)
                t.join()
        shown, crash = self.run_hook(serve_one)
        self.assertEqual((shown, crash.called), ([], False))

    def test_nothing_is_installed_by_default(self):
        before = threading.excepthook
        cel_port._init_android("/f", "/c", "/n", "p")
        self.addCleanup(cel_port._state.update, android=False, files=None, cache=None, native=None, pkg=None)
        for k in ("CEL_APP_DIR", "CEL_CACHE_DIR", "CEL_NATIVE_LIB_DIR"):
            self.addCleanup(os.environ.pop, k, None)
        self.assertIs(threading.excepthook, before)


class ConfigTests(unittest.TestCase):
    """cel-app.toml -> the generated project."""
    @classmethod
    def setUpClass(cls):
        try:
            import cel_build
        except ImportError as e:                    # no tomllib/tomli
            raise unittest.SkipTest(str(e))
        cls.hb = cel_build

    def render(self, android="", **files):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        proj = tmp / "p"
        (proj / "src" / "m").mkdir(parents=True)
        (proj / "src" / "m" / "__init__.py").write_text("def main():\n    pass\n")
        (proj / self.hb.CONFIG).write_text('[app]\nid = "com.example.x"\nname = "x"\n[python]\nentry = "m:main"\n'
                                           '[android]\n' + android)
        with mock.patch.object(self.hb, "TEMPLATE", TEMPLATE):
            cfg = self.hb.load_config(proj)
            self.hb.render(cfg, self.hb.versions(), proj, tmp / "w")
        return (tmp / "w" / "app" / "build.gradle").read_text()

    def field(self, gradle, name):
        return re.search(r"buildConfigField '\w+', '%s', '([^']*)'" % name, gradle).group(1)

    def test_defaults(self):
        g = self.render()
        self.assertEqual([self.field(g, n) for n in ("ALIVE_TIMEOUT_S", "UI_WATCHDOG_S", "ON_THREAD_ERROR", "ON_EXIT")],
                         ["60", "0", '"log"', '"crash"'])

    def test_set(self):
        g = self.render('ui_port = 8000\nalive_timeout_s = 10\nui_watchdog_s = 86400\non_thread_error = "crash"\n')
        self.assertEqual([self.field(g, n) for n in ("ALIVE_TIMEOUT_S", "UI_WATCHDOG_S", "ON_THREAD_ERROR")],
                         ["10", "86400", '"crash"'])
        self.assertEqual(self.field(self.render("alive_timeout_s = 0\n"), "ALIVE_TIMEOUT_S"), "0")

    def test_refused(self):
        for bad in ("alive_timeout_s = 9", "alive_timeout_s = -1", "alive_timeout_s = 86401", "alive_timeout_s = 1.5",
                    "alive_timeout_s = true", 'alive_timeout_s = "60"', "ui_port = 1\nui_watchdog_s = 9",
                    "ui_watchdog_s = 30",           # no ui_port
                    'on_thread_error = "stop"'):
            with self.subTest(bad=bad), mock.patch("sys.stderr"), self.assertRaises(SystemExit):
                self.render(bad + "\n")

    def test_starter_and_example_configs_are_valid(self):
        for d in (TEMPLATE / "starter", REPO / "examples" / "cpu-temp-dash" / "kahlali"):
            cfg = self.hb.load_config(d)
            self.assertGreater(cfg["alive_timeout_s"], 0)
            self.assertIn("cel_port.alive()", "".join(p.read_text() for p in (d / "src").rglob("*.py")))


class WiringTests(unittest.TestCase):
    """What the JVM tests cannot reach (or all there is without a JDK)."""
    def test_every_way_in_starts_the_program(self):
        for f, call in (("AppService", "PyRunner.ensure(this, true)"), ("AppService", "PyRunner.ensure(this, false)"),
                        ("KeepAliveService", "PyRunner.ensure(this, false)"), ("PyRunner", "Watchdog.startUi()"),
                        ("CelPortApp", '"_crash_on_thread_error"')):
            self.assertIn(call, (JAVA / (f + ".java")).read_text(), f)
        manifest = (TEMPLATE / "app/src/main/AndroidManifest.xml").read_text()
        self.assertNotIn("android:process", manifest)           # the runner is a singleton of one process
        self.assertNotIn("directBootAware", manifest)

    def test_names_used_from_python_exist_in_java(self):
        py = (TEMPLATE / "runtime" / "cel_port" / "__init__.py").read_text()
        for cls, method in (("Watchdog", "alive"), ("PyRunner", "crash")):
            self.assertIn('_java("%s")' % cls, py)
            self.assertRegex((JAVA / (cls + ".java")).read_text(), r"public static void %s\(" % method)

    def test_no_new_permissions(self):
        perms = re.findall(r'uses-permission android:name="android.permission.(\w+)"',
                           (TEMPLATE / "app/src/main/AndroidManifest.xml").read_text())
        self.assertEqual(sorted(perms), ["ACCESS_NETWORK_STATE", "FOREGROUND_SERVICE",
                                         "FOREGROUND_SERVICE_SPECIAL_USE", "INTERNET", "POST_NOTIFICATIONS"])


def have_jdk():
    try:                                            # macOS has a javac that only says that there is none
        return subprocess.run(["javac", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


STUBS = {
    "android.content.Context": "public class Context { public static volatile int stopped; "
        "public Context getApplicationContext() { return this; } "
        "public boolean stopService(Intent i) { stopped++; return true; } }",
    "android.content.Intent": "public class Intent { public Intent() {} public Intent(Context c, Class<?> k) {} }",
    "android.app.Service": "public abstract class Service extends android.content.Context { "
        "public abstract android.os.IBinder onBind(android.content.Intent i); }",
    "android.os.IBinder": "public interface IBinder {}",
    "android.os.Binder": "public class Binder implements IBinder {}",
    "android.os.Debug": "public class Debug { public static volatile boolean connected; "
        "public static boolean isDebuggerConnected() { return connected; } "
        "public static boolean waitingForDebugger() { return false; } }",
    "android.os.Process": "public class Process { public static int myPid() { return 1; } public static void "
        "killProcess(int p) { System.out.println(\"KILLED\"); System.out.flush(); Runtime.getRuntime().halt(9); } }",
    "android.util.Log": "public class Log { static int p(String l, String m) { System.out.println(l + \" \" + m); return 0; } "
        "public static int i(String t, String m) { return p(\"I\", m); } public static int w(String t, String m) { return p(\"W\", m); } "
        "public static int e(String t, String m) { return p(\"E\", m); } "
        "public static int e(String t, String m, Throwable x) { return p(\"E\", m); } }",
    "com.chaquo.python.PyException": "public class PyException extends RuntimeException { "
        "public PyException(String m) { super(m); } }",
    "com.chaquo.python.Python": "public class Python { public static final java.util.concurrent.atomic.AtomicInteger runs = "
        "new java.util.concurrent.atomic.AtomicInteger(); public static Runnable entry = () -> { try { Thread.sleep(60000); } "
        "catch (InterruptedException e) { } }; public static Python getInstance() { return new Python(); } "
        "public Python getModule(String m) { return this; } "
        "public Object callAttr(String f) { runs.incrementAndGet(); entry.run(); return null; } }",
    PKG + ".AppService": "class AppService {}",
    PKG + ".BuildConfig": "class BuildConfig { static final String ENTRY_MODULE = \"m\", ENTRY_FUNC = \"main\", "
        "ON_EXIT = System.getProperty(\"ON_EXIT\", \"crash\"); static final int ALIVE_TIMEOUT_S = Integer.getInteger(\"ALIVE\", 60), "
        "UI_WATCHDOG_S = Integer.getInteger(\"UI\", 0), UI_PORT = Integer.getInteger(\"PORT\", 0); }",
}


@unittest.skipUnless(have_jdk(), "no JDK on PATH")
class JvmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        src = cls.tmp / "src"
        sources = [(PKG + "." + f, (JAVA / (f + ".java")).read_text())
                   for f in ("Heartbeat", "UiProbe", "Watchdog", "PyRunner", "KeepAliveService")]
        sources.append((PKG + ".LivenessHarness", (REPO / "tests" / "java" / "LivenessHarness.java").read_text()))
        sources += [(n, "package %s;\n%s\n" % (n.rpartition(".")[0], body)) for n, body in STUBS.items()]
        for name, text in sources:
            f = src / (name.replace(".", "/") + ".java")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text.replace("@JAVA_PACKAGE@", PKG))
        r = subprocess.run(["javac", "-encoding", "UTF-8", "-Werror", "-Xlint:all,-serial,-try", "-d", str(cls.tmp / "out")]
                           + [str(f) for f in src.rglob("*.java")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert r.returncode == 0, r.stdout

    def go(self, case, **props):
        r = subprocess.run(["java", "-cp", str(self.tmp / "out")] + ["-D%s=%s" % kv for kv in props.items()]
                           + [PKG + ".LivenessHarness", case], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           timeout=90)
        return r.returncode, r.stdout

    def ok(self, case, **props):
        rc, out = self.go(case, **props)
        self.assertEqual((rc, "OK " + case in out), (0, True), out)

    def crashes(self, case, text, **props):
        rc, out = self.go(case, **props)
        self.assertEqual(rc, 10, out)
        self.assertIn("CRASH kahlali-crash: java.lang.RuntimeException: " + text, out)

    def test_heartbeat_rule(self):
        self.ok("heartbeat")

    def test_probe(self):
        self.ok("probe")

    def test_alive_then_stuck_crashes(self):
        self.crashes("alive-hang", "Python has not reported for", ALIVE=3)

    def test_alive_then_stuck_is_off_with_0(self):
        self.ok("alive-hang", ALIVE=0)

    def test_still_reporting(self):
        self.ok("alive-ok", ALIVE=3)

    def test_never_called_means_never_checked(self):
        self.ok("never-alive", ALIVE=2)

    def test_java_debugger_pauses(self):
        self.ok("debugger", ALIVE=2)

    def test_ui(self):
        import socket
        ports = []
        for _ in range(4):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                ports.append(s.getsockname()[1])
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(self.crashes, "ui-gone", "no answer from the app's web page http://127.0.0.1:%d/ for"
                                % ports[0], UI=3, PORT=ports[0])]
            jobs += [pool.submit(self.ok, c, UI=3, PORT=p) for c, p in zip(("ui-ok", "ui-slow", "ui-never"), ports[1:])]
            for j in jobs:
                j.result()

    def test_runs_once(self):
        self.ok("once")

    def test_binding_alone_starts_the_program(self):
        self.ok("bound")

    def test_entry_point_ends(self):
        self.crashes("raise", "Python entry point raised: ValueError: boom")
        self.crashes("return", "Python entry point returned")

    def test_on_exit_stop(self):
        self.ok("stop", ON_EXIT="stop", ALIVE=2, UI=0)

    def test_ui_port_taken_by_another_app(self):
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.ok("port-busy", PORT=port)
        self.ok("port-free", PORT=port)

    def test_crash_report_gets_stuck(self):
        rc, out = self.go("stuck-report", BROKEN_HANDLER="true")
        self.assertEqual(rc, 9, out)
        self.assertIn("KILLED", out)


if __name__ == "__main__":
    unittest.main()

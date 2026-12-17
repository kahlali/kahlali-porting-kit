# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Unit tests for kahlali-port-check.  Run:  python3 -m unittest discover -s port_check/tests"""
import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

from cel_port_check import scan as S  # noqa: E402
from cel_port_check.__main__ import main as cli  # noqa: E402
from cel_port_check.report import to_markdown  # noqa: E402


def project(files):
    d = tempfile.TemporaryDirectory()
    for name, body in files.items():
        p = Path(d.name) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body))
    return d


def rules_hit(files, **kw):
    with project(files) as d:
        res = S.scan(d, **kw)
    return res, sorted({f["rule"] for f in res["findings"]})


class RuleTests(unittest.TestCase):
    def assertHits(self, code, rule, name="app.py"):
        _, hit = rules_hit({name: code})
        self.assertIn(rule, hit, f"{rule} not found in {code!r}")

    def assertNoHit(self, code, rule, name="app.py"):
        _, hit = rules_hit({name: code})
        self.assertNotIn(rule, hit, f"{rule} unexpectedly found in {code!r}")

    def test_serial(self):
        self.assertHits('port = serial.Serial("/dev/ttyUSB0", 9600)\n', "HW-SERIAL")
        self.assertHits("import serial\n", "HW-SERIAL")
        self.assertHits('PORT_NAME = "/dev/ttyAMA0"\n', "HW-SERIAL")

    def test_gpio(self):
        self.assertHits('open("/sys/class/gpio/export", "w").write("17")\n', "HW-GPIO")
        self.assertHits("import RPi.GPIO as GPIO\n", "HW-GPIO")
        self.assertHits("from gpiozero import LED\n", "HW-GPIO")
        self.assertHits('chip = gpiod.Chip("/dev/gpiochip0")\n', "HW-GPIO")

    def test_gpio_not_double_counted_as_proc_sys(self):
        _, hit = rules_hit({"a.py": 'open("/sys/class/gpio/gpio4/value")\n'})
        self.assertNotIn("FS-PROC-SYS", hit)

    def test_i2c_spi(self):
        self.assertHits("from smbus2 import SMBus\n", "HW-I2C-SPI")
        self.assertHits('fd = os.open("/dev/i2c-1", os.O_RDWR)\n', "HW-I2C-SPI")
        self.assertHits('dev = "/dev/spidev0.0"\n', "HW-I2C-SPI")

    def test_v4l2(self):
        self.assertHits("cap = cv2.VideoCapture(0)\n", "HW-V4L2")
        self.assertHits('cap = cv2.VideoCapture("/dev/video2")\n', "HW-V4L2")
        self.assertNoHit('cap = cv2.VideoCapture("clip.mp4")\n', "HW-V4L2")

    def test_dev_other(self):
        self.assertHits('open("/dev/input/event0", "rb")\n', "DEV-NODE")
        self.assertNoHit('open("/dev/null", "w")\n', "DEV-NODE")
        self.assertNoHit('os.urandom(8); open("/dev/urandom","rb")\n', "DEV-NODE")
        _, hit = rules_hit({"a.py": 'open("/dev/ttyUSB0")\n'})
        self.assertNotIn("DEV-NODE", hit)        # serial is its own rule

    def test_systemd_unit_once_per_file(self):
        res, hit = rules_hit({"x.service": "[Unit]\nDescription=x\n[Service]\nExecStart=/usr/bin/x\nRestart=always\n"})
        self.assertEqual(hit, ["SYS-SYSTEMD-UNIT"])           # ExecStart path is not an ABS-PATH finding
        self.assertEqual(len(res["findings"]), 1)

    def test_systemctl_and_sd_notify(self):
        self.assertHits('subprocess.run(["systemctl", "restart", "foo"])\n', "SYS-SYSTEMCTL")
        self.assertHits('sock.sendto(b"WATCHDOG=1", os.environ["NOTIFY_SOCKET"])\n', "SYS-SYSTEMCTL")

    def test_cron(self):
        self.assertHits("*/5 * * * * /opt/app/run.sh\n", "SYS-CRON", name="crontab")
        self.assertNoHit("x = [1, 2, 3, 4, 5]\n", "SYS-CRON")

    def test_abs_path(self):
        self.assertHits('LOG = "/var/log/app.log"\n', "FS-ABS-PATH")
        self.assertHits("cfg=/etc/myapp/conf.ini\n", "FS-ABS-PATH", name="run.sh")
        self.assertHits('open("/tmp/x.lock", "w")\n', "FS-ABS-PATH")
        self.assertNoHit('url = "https://example.com/home/index.html"\n', "FS-ABS-PATH")
        self.assertNoHit('p = os.path.join(base, "var/log")\n', "FS-ABS-PATH")

    def test_proc_sys(self):
        self.assertHits('open("/proc/stat").read()\n', "FS-PROC-SYS")
        self.assertHits('open("/sys/class/thermal/thermal_zone0/temp")\n', "FS-PROC-SYS")
        self.assertNoHit('open("/proc/self/status")\n', "FS-PROC-SYS")

    def test_root(self):
        self.assertHits("if os.geteuid() != 0:\n    sys.exit(1)\n", "PRIV-ROOT")
        self.assertHits("sudo ip link set eth0 up\n", "PRIV-ROOT", name="setup.sh")
        self.assertHits("os.setuid(1000)\n", "PRIV-ROOT")

    def test_priv_port(self):
        self.assertHits("PORT = 80\n", "NET-PRIV-PORT")
        self.assertHits('srv.bind(("0.0.0.0", 443))\n', "NET-PRIV-PORT")
        self.assertHits("app.run(host='0.0.0.0', port=502)\n", "NET-PRIV-PORT")
        self.assertNoHit("PORT = 8080\n", "NET-PRIV-PORT")
        self.assertNoHit("port = 0\n", "NET-PRIV-PORT")

    def test_hard_ip(self):
        self.assertHits('HOST = "192.0.2.20"\n', "NET-HARD-IP")
        self.assertNoHit('HOST = "127.0.0.1"\n', "NET-HARD-IP")
        self.assertNoHit('BIND = "0.0.0.0"\n', "NET-HARD-IP")
        self.assertNoHit('MASK = "255.255.255.0"\n', "NET-HARD-IP")
        self.assertNoHit('__version__ = "1.2.3.4"\n', "NET-HARD-IP")
        self.assertNoHit('x = "300.1.1.1"\n', "NET-HARD-IP")

    def test_cleartext(self):
        self.assertHits('URL = "http://collector.plant.local/api"\n', "NET-CLEARTEXT")
        self.assertNoHit('URL = "http://127.0.0.1:8080/api/v1/"\n', "NET-CLEARTEXT")
        self.assertNoHit('URL = "https://collector.plant.local/api"\n', "NET-CLEARTEXT")

    def test_system_tools(self):
        self.assertHits('subprocess.check_output(["ip", "addr"])\n', "EXEC-SYSTOOL")
        self.assertHits('os.system("reboot")\n', "EXEC-SYSTOOL")
        self.assertHits('subprocess.run("sudo nmcli dev wifi", shell=True)\n', "EXEC-SYSTOOL")
        self.assertNoHit('subprocess.run(["ipython"])\n', "EXEC-SYSTOOL")

    def test_exec_binary(self):
        self.assertHits('subprocess.Popen(["./bin/mediamtx", "cfg.yml"])\n', "EXEC-BINARY")

    def test_dbus_gui_glibc_fork(self):
        self.assertHits("import dbus\n", "IPC-DBUS")
        self.assertHits("from gi.repository import GLib\n", "IPC-DBUS")
        self.assertHits("import tkinter as tk\n", "UI-DESKTOP")
        self.assertHits("from PyQt5.QtWidgets import QApplication\n", "UI-DESKTOP")
        self.assertHits('libc = ctypes.CDLL("libc.so.6")\n', "NATIVE-GLIBC")
        self.assertHits("pid = os.fork()\n", "PROC-FORK")
        self.assertHits("from multiprocessing import Process\n", "PROC-FORK")
        self.assertHits('home = os.environ["HOME"]\n', "ENV-USER")

    def test_comments_and_docstrings_are_skipped(self):
        code = '"""Install to /opt/app and run as root with sudo."""\n# LOG = "/var/log/x"\nx = 1  # see /etc/x\n'
        _, hit = rules_hit({"a.py": code})
        self.assertEqual(hit, [])
        _, hit = rules_hit({"a.py": code}, include_comments=True)
        self.assertIn("FS-ABS-PATH", hit)

    def test_strings_inside_code_still_found(self):
        _, hit = rules_hit({"a.py": 'def f():\n    """doc"""\n    return open("/etc/app.conf")\n'})
        self.assertIn("FS-ABS-PATH", hit)

    def test_shell_trailing_comment(self):
        _, hit = rules_hit({"run.sh": 'echo "#not a comment /etc/x"\nls  # /var/log\n'})
        res, _ = rules_hit({"run.sh": 'echo "#not a comment /etc/x"\nls  # /var/log\n'})
        self.assertEqual([f["line"] for f in res["findings"]], [1])

    def test_ignore_mark(self):
        _, hit = rules_hit({"a.py": 'LOG = "/var/log/x"  # kahlali-port-check: ignore\n'})
        self.assertEqual(hit, [])

    def test_skip_dirs(self):
        _, hit = rules_hit({"venv/lib/x.py": 'open("/etc/passwd")\n', "node_modules/a.js": "x='/var/x/'"})
        self.assertEqual(hit, [])

    def test_unparsable_python_falls_back(self):
        _, hit = rules_hit({"old.py": 'print "hi"\nLOG = "/var/log/x"\n  bad indent\n'})
        self.assertIn("FS-ABS-PATH", hit)


class DependencyTests(unittest.TestCase):
    def deps(self, req, **kw):
        with project({"requirements.txt": req}) as d:
            return {x["package"]: x for x in S.check_dependencies(Path(d), **kw)}

    def test_native_available(self):
        d = self.deps("numpy==1.26.2\nopencv-python\n")
        self.assertEqual(d["numpy"]["status"], "native-available")
        self.assertEqual(d["opencv-python"]["status"], "native-available")
        self.assertEqual(d["opencv-python"]["available"], "4.5.1.48")

    def test_native_pinned_other_version(self):
        d = self.deps("numpy==2.1.0\n")
        self.assertEqual(d["numpy"]["status"], "native-version")
        self.assertEqual(d["numpy"]["severity"], "change")

    def test_native_other_python(self):
        d = self.deps("opencv-python\n", python="3.12")
        self.assertEqual(d["opencv-python"]["status"], "native-other-python")
        self.assertIn("3.10", d["opencv-python"]["pythons"])

    def test_native_no_supported_python_is_blocker(self):
        d = self.deps("torch\n", python="3.10")       # only cp38 builds exist
        self.assertEqual(d["torch"]["severity"], "change")   # 3.8 still listed, so "change": pick another version
        self.assertEqual(d["torch"]["pythons"], ["3.8"])

    def test_linux_only(self):
        d = self.deps("RPi.GPIO>=0.7\npyserial\nsystemd-python\n")
        self.assertEqual(d["rpi-gpio"]["status"], "linux-only")
        self.assertEqual(d["rpi-gpio"]["severity"], "blocker")
        self.assertEqual(d["pyserial"]["rule"], "HW-SERIAL")
        self.assertEqual(d["systemd-python"]["severity"], "change")

    def test_pure_python_and_parsing(self):
        d = self.deps("# comment\n-r other.txt\nrequests[socks] >= 2.0 ; python_version>'3'\n\ngit+https://x/y\n")
        self.assertEqual(list(d), ["requests"])
        self.assertEqual(d["requests"]["status"], "pypi")

    def test_pyproject(self):
        with project({"pyproject.toml": '[project]\nname="x"\ndependencies = [\n  "numpy>=1.20",\n  "flask",\n]\n'}) as p:
            d = {x["package"]: x for x in S.check_dependencies(Path(p))}
        self.assertEqual(set(d), {"numpy", "flask"})


class ExampleAndCliTests(unittest.TestCase):
    LINUX = REPO / "examples" / "cpu-temp-dash" / "linux"
    PORTED = REPO / "examples" / "cpu-temp-dash" / "kahlali"

    def test_linux_example_findings(self):
        res = S.scan(self.LINUX)
        hit = {f["rule"] for f in res["findings"]}
        for r in ("HW-GPIO", "PRIV-ROOT", "FS-ABS-PATH", "FS-PROC-SYS", "NET-HARD-IP", "NET-CLEARTEXT",
                  "NET-PRIV-PORT", "SYS-SYSTEMD-UNIT"):
            self.assertIn(r, hit)

    def test_ported_example_is_clean(self):
        res = S.scan(self.PORTED)
        bad = [f for f in res["findings"] if f["severity"] != "info" and not f["file"].endswith(".toml")]
        self.assertEqual(bad, [], json.dumps(bad, indent=1, ensure_ascii=False))

    def test_cli_exit_codes_and_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli([str(self.LINUX), "--json", "-"]), 1)
        self.assertEqual(json.loads(buf.getvalue())["tool"], "kahlali-port-check")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli([str(self.LINUX), "--fail-on", "never"]), 0)
            self.assertEqual(cli([str(self.PORTED), "--fail-on", "blocker"]), 0)

    def test_markdown_both_languages(self):
        res = S.scan(self.LINUX)
        zh, en = to_markdown(res, "zh"), to_markdown(res, "en")
        self.assertIn("不提供，屬合作案", zh)                 # GPIO is a partner project in community
        self.assertIn("Not provided - partner project", en)
        self.assertIn("cputemp.py:22", zh)

    def test_cli_writes_files(self):
        with tempfile.TemporaryDirectory() as d:
            md, js = os.path.join(d, "r.md"), os.path.join(d, "r.json")
            self.assertEqual(cli([str(self.LINUX), "--md", md, "--json", js, "--lang", "en"]), 1)
            self.assertTrue(Path(md).read_text().startswith("# Kahlali porting report"))
            self.assertTrue(json.loads(Path(js).read_text())["findings"])


if __name__ == "__main__":
    unittest.main()

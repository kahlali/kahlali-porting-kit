# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Proxy shim (builder/cel_proxy.py): env -> Gradle systemProp, sdkmanager args, pip env; credentials masked.
Plus: the builder writes the Gradle lines into the rendered copy in /work, never into the user's project."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "builder"), str(REPO / "tools")]
import cel_proxy as hp  # noqa: E402


def props(lines):
    return dict(l.split("=", 1) for l in lines if not l.startswith("#"))


class ParseTests(unittest.TestCase):
    def test_parse_forms(self):
        self.assertEqual(hp.parse("http://proxy.corp:3128"),
                         {"scheme": "http", "host": "proxy.corp", "port": 3128, "user": "", "password": ""})
        self.assertEqual(hp.parse("proxy.corp:8080")["port"], 8080)          # no scheme = http
        self.assertEqual(hp.parse("http://proxy.corp")["port"], 80)
        self.assertEqual(hp.parse("http://proxy.corp/")["host"], "proxy.corp")
        p = hp.parse("http://bob%40corp:p%3Ass@10.0.0.1:3128")
        self.assertEqual((p["user"], p["password"], p["host"]), ("bob@corp", "p:ss", "10.0.0.1"))
        self.assertEqual(hp.parse("http://[fd00::1]:3128")["host"], "fd00::1")
        self.assertIsNone(hp.parse(""))
        self.assertIsNone(hp.parse("http://h:notaport"))

    def test_mask(self):
        self.assertEqual(hp.mask("http://bob:secret@p:3128"), "http://***@p:3128")
        self.assertEqual(hp.mask("http://p:3128"), "http://p:3128")

    def test_lower_and_upper_case(self):
        for env in ({"https_proxy": "http://p:1"}, {"HTTPS_PROXY": "http://p:1"}):
            with self.subTest(env=env):
                c = hp.load(env)
                self.assertEqual(c["https"]["port"], 1)
                self.assertEqual(hp.env_vars(env), {"HTTPS_PROXY": "http://p:1", "https_proxy": "http://p:1"})
        c = hp.load({"http_proxy": "http://a:1", "NO_PROXY": "x.corp"})
        self.assertEqual(c["no_proxy"], ["x.corp"])
        self.assertIsNone(hp.load({}))
        self.assertIsNone(hp.load({"HTTPS_PROXY": "http://p:1", "no_proxy": "*"}))

    def test_bypass(self):
        npl = ["localhost", ".corp.example", "intra.lan", "10.0.0.0/8"]
        self.assertTrue(hp.bypass("a.corp.example", npl))
        self.assertTrue(hp.bypass("corp.example", npl))
        self.assertTrue(hp.bypass("x.intra.lan", npl))
        self.assertFalse(hp.bypass("dl.google.com", npl))
        self.assertTrue(hp.bypass("dl.google.com", ["*"]))


class ToolSettingsTests(unittest.TestCase):
    ENV = {"HTTPS_PROXY": "http://bob:s3cr3t@192.0.2.2:3128", "http_proxy": "http://192.0.2.2:3128",
           "no_proxy": "localhost,.corp.example,10.0.0.0/8,intra:8080"}

    def test_gradle(self):
        c = hp.load(self.ENV)
        p = props(hp.gradle_properties(c))
        self.assertEqual(p["systemProp.https.proxyHost"], "192.0.2.2")
        self.assertEqual(p["systemProp.https.proxyPort"], "3128")
        self.assertEqual(p["systemProp.https.proxyUser"], "bob")
        self.assertEqual(p["systemProp.https.proxyPassword"], "s3cr3t")
        self.assertEqual(p["systemProp.http.proxyHost"], "192.0.2.2")
        self.assertNotIn("systemProp.http.proxyUser", p)                 # http_proxy had no credentials
        self.assertEqual(p["systemProp.jdk.http.auth.tunneling.disabledSchemes"], "")
        nph = p["systemProp.http.nonProxyHosts"].split("|")
        for want in ("localhost", "corp.example", "*.corp.example", "intra", "127.*"):
            self.assertIn(want, nph)
        self.assertNotIn("10.0.0.0/8", nph)

    def test_gradle_only_http_proxy_covers_https(self):
        p = props(hp.gradle_properties(hp.load({"HTTP_PROXY": "http://p:3128"})))
        self.assertEqual(p["systemProp.https.proxyHost"], "p")
        self.assertNotIn("systemProp.jdk.http.auth.tunneling.disabledSchemes", p)

    def test_gradle_escaping(self):
        p = hp.gradle_properties(hp.load({"HTTPS_PROXY": "http://u:a%5Cb%C3%A9@p:1"}))
        self.assertIn("systemProp.https.proxyPassword=a\\\\b\\u00e9", p)

    def test_sdkmanager(self):
        c = hp.load(self.ENV)
        self.assertEqual(hp.sdkmanager_args(c), ["--proxy=http", "--proxy_host=192.0.2.2", "--proxy_port=3128"])
        self.assertEqual(hp.sdkmanager_args(hp.load({"HTTPS_PROXY": "http://p:1", "NO_PROXY": "google.com"})), [])
        self.assertEqual(hp.sdkmanager_args(None), [])

    def test_pip_env(self):
        e = hp.env_vars(self.ENV)
        for n in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "NO_PROXY", "no_proxy"):
            self.assertIn(n, e)
        self.assertEqual(e["http_proxy"], e["HTTP_PROXY"])

    def test_describe_masks(self):
        d = hp.describe(hp.load(self.ENV))
        self.assertNotIn("s3cr3t", d)
        self.assertNotIn("bob", d)
        self.assertIn("192.0.2.2:3128", d)
        self.assertIn("10.0.0.0/8", d)       # CIDR skipped for Gradle, said so


class RenderTests(unittest.TestCase):
    """render() appends the systemProp lines to the container's work copy only."""

    def test_written_to_work_copy_not_project(self):
        os.environ["CEL_TEMPLATE"] = str(REPO / "template" / "python-chaquopy")
        import importlib
        import cel_build
        importlib.reload(cel_build)
        proj = REPO / "examples" / "cpu-temp-dash" / "kahlali"
        before = {p: p.read_bytes() for p in proj.rglob("*") if p.is_file()}
        with tempfile.TemporaryDirectory() as d:
            cel_build.PROXY = hp.load(ToolSettingsTests.ENV)
            cfg = cel_build.load_config(proj)
            v = cel_build.versions()
            work = Path(d) / "work"
            cel_build.render(cfg, v, proj, work)
            gp = (work / "gradle.properties").read_text()
        self.assertIn("systemProp.https.proxyHost=192.0.2.2", gp)
        self.assertIn("android.builder.sdkDownload=false", gp)
        after = {p: p.read_bytes() for p in proj.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        tmpl = (REPO / "template" / "python-chaquopy" / "gradle.properties").read_text()
        self.assertNotIn("proxyHost", tmpl)


if __name__ == "__main__":
    unittest.main()

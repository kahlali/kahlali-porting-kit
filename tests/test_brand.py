# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""brand.toml is the single place for the Java package, runtime module and config file names.
Renames a copy of the kit end to end and renders the APK project from it (no Docker, no network)."""
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NEW = {"java_package": "org.example.kahlali.port", "runtime_module": "kahlali_port", "app_config": "kahlali-app.toml"}

RENDER = textwrap.dedent("""
    import sys, os
    from pathlib import Path
    sys.argv = ["x"]
    sys.path.insert(0, os.environ["KIT"] + "/builder")
    import cel_build as hb
    proj = Path(os.environ["PROJ"])
    cfg = hb.load_config(proj)
    hb.render(cfg, hb.versions(), proj, Path(os.environ["WORKDIR"]))
    print("RENDERED")
""")


def run(*a, **kw):
    return subprocess.run([sys.executable, *a], capture_output=True, text=True, **kw)


class BrandTests(unittest.TestCase):
    def test_tree_matches_brand(self):
        r = run(str(REPO / "tools" / "apply-brand.py"), "--check")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_rename_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            kit = Path(d) / "kit"
            shutil.copytree(REPO, kit, ignore=shutil.ignore_patterns(".git", "dist", ".kahlali-build", "__pycache__"))
            old = {k: v for k, v in re.findall(r'^(\w+)\s*=\s*"([^"]*)"', (kit / "brand.toml").read_text(), re.M)}
            t = (kit / "brand.toml").read_text()
            for k, v in NEW.items():
                t = re.sub(r'^(%s\s*=\s*)"[^"]*"' % k, r'\1"%s"' % v, t, flags=re.M)
            (kit / "brand.toml").write_text(t)
            self.assertEqual(run(str(kit / "tools" / "apply-brand.py"), "--check").returncode, 1)   # stale
            r = run(str(kit / "tools" / "apply-brand.py"))
            self.assertEqual(r.returncode, 0, r.stderr)
            r = run(str(kit / "tools" / "apply-brand.py"), "--check")
            self.assertEqual(r.returncode, 0, r.stderr)
            # no old names left anywhere (except brand history and the checker package name)
            pat = re.compile(r"\b%s\b|%s|(?<![\w.-])%s" % (old["runtime_module"], re.escape(old["java_package"]),
                                                           re.escape(old["app_config"])))
            left = []
            for p in kit.rglob("*"):
                if p.is_file() and p.name not in ("brand.applied",) and p.suffix != ".json":
                    for i, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
                        if pat.search(line) and "DEFAULTS" not in line and 'APP_CONFIG:-' not in line:
                            left.append(f"{p.relative_to(kit)}:{i}: {line.strip()}")
            self.assertEqual(left, [])
            self.assertTrue((kit / "template/python-chaquopy/runtime/kahlali_port/__init__.py").is_file())
            self.assertTrue((kit / "examples/cpu-temp-dash/kahlali/kahlali-app.toml").is_file())
            # the renamed checker and runtime still work
            r = run("-m", "unittest", "discover", "-s", str(kit / "port_check" / "tests"))
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            r = run("-m", "unittest", "discover", "-s", str(kit / "tests"), "-p", "test_runtime.py")
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            # the builder renders an APK project with the new names and no unfilled tokens
            work = Path(d) / "work"
            env = {"KIT": str(kit), "PROJ": str(kit / "examples/cpu-temp-dash/kahlali"), "WORKDIR": str(work),
                   "CEL_TEMPLATE": str(kit / "template/python-chaquopy"), "PATH": "/usr/bin:/bin"}
            r = subprocess.run([sys.executable, "-c", RENDER], capture_output=True, text=True, env=env)
            self.assertIn("RENDERED", r.stdout, r.stderr[-2000:])
            jdir = work / "app/src/main/java/org/example/kahlali/port"
            self.assertTrue((jdir / "CelPortApp.java").is_file())
            src = (jdir / "CelPortApp.java").read_text()
            self.assertIn("package org.example.kahlali.port;", src)
            self.assertIn('getModule("kahlali_port")', src)
            self.assertIn("namespace 'org.example.kahlali.port'", (work / "app/build.gradle").read_text())
            self.assertTrue((work / "app/src/main/python/kahlali_port/__init__.py").is_file())
            for p in work.rglob("*"):
                if p.is_file() and p.suffix in (".java", ".gradle", ".xml"):
                    self.assertNotRegex(p.read_text(), r"@[A-Z_]{3,}@", str(p))


if __name__ == "__main__":
    unittest.main()

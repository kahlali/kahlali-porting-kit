# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""kahlali-build notices that the local builder image was built from other kit files (git pull) and rebuilds it.
Fake docker (test_doctor.py's shim): nothing is built or pulled, no network."""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_doctor import BASH, EXAMPLE, REPO, Sandbox, inputs_id  # noqa: E402

LABEL = "kahlali.port.builder-inputs"
SKIP = shutil.ignore_patterns(".git", "dist", ".kahlali-build", "__pycache__")


class Base(unittest.TestCase):
    def build(self, *args, kit=REPO, docker=True, **env):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d, docker=docker)
            r = subprocess.run([BASH, str(Path(kit) / "kahlali-build"), *args], capture_output=True, text=True,
                               env=sb.env(**env), cwd=d)
            log = sb.log.read_text().splitlines()
        builds = [x for x in log if x.startswith("build ")]
        runs = [x for x in log if x.startswith("run ") and "kahlali-port-builder" in x]
        self.assertFalse([x for x in log if x.startswith("pull") and "busybox" not in x], log)
        return r, builds, runs


class StaleImageTests(Base):
    def test_label_matches_no_rebuild(self):
        r, builds, runs = self.build(str(EXAMPLE), FAKE_IMAGE=1)
        self.assertEqual((r.returncode, builds, len(runs)), (0, [], 1), r.stderr)
        self.assertEqual(r.stdout + r.stderr, "")
        self.assertNotIn("/opt/kahlali", runs[0])

    def test_label_differs_rebuilds_with_one_line(self):
        r, builds, runs = self.build(str(EXAMPLE), FAKE_IMAGE=1, FAKE_LABEL="0" * 64)
        self.assertEqual((r.returncode, len(builds), len(runs)), (0, 1, 1), r.stderr)
        why = [x for x in r.stdout.splitlines() if "rebuilding it" in x]
        self.assertEqual(len(why), 1)
        self.assertIn("different kit files", why[0])
        self.assertIn("--label %s=%s" % (LABEL, inputs_id()), builds[0])       # next run matches
        self.assertNotIn("--pull", builds[0])
        self.assertNotIn("/opt/kahlali", runs[0])

    def test_old_image_without_label_rebuilds(self):
        for label in ("none", "null"):
            r, builds, runs = self.build(str(EXAMPLE), FAKE_IMAGE=1, FAKE_LABEL=label)
            self.assertEqual((r.returncode, len(builds), len(runs)), (0, 1, 1), r.stderr)
            self.assertIn("older kit): rebuilding it", r.stdout)

    def test_init_uses_the_current_template_too(self):
        r, builds, runs = self.build("--init", "x", FAKE_IMAGE=1, FAKE_LABEL="none")
        self.assertEqual(len(builds), 1)
        self.assertIn(" init x", runs[0])

    def test_no_image_first_build_is_labelled(self):
        r, builds, runs = self.build("--skip-doctor", str(EXAMPLE))
        self.assertEqual((r.returncode, len(builds), len(runs)), (0, 1, 1), r.stderr)
        self.assertNotIn("rebuilding", r.stdout)
        self.assertIn("--label %s=%s" % (LABEL, inputs_id()), builds[0])

    def test_rebuild_image_still_forces(self):
        r, builds, _ = self.build("--rebuild-image", str(EXAMPLE), FAKE_IMAGE=1)
        self.assertEqual(len(builds), 1)
        self.assertNotIn("rebuilding it", r.stdout)

    def test_no_docker_command(self):
        r, builds, runs = self.build(str(EXAMPLE), docker=False)
        self.assertEqual((r.returncode, builds, runs), (2, [], []))
        self.assertIn("not ready", r.stderr)

    def test_keep_image(self):
        r, builds, runs = self.build("--keep-image", str(EXAMPLE), FAKE_IMAGE=1, FAKE_LABEL="none")
        self.assertEqual((r.returncode, builds, len(runs)), (0, [], 1), r.stderr)
        self.assertIn("not rebuilt", r.stdout)
        for src, dst in (("template", "template"), ("builder/cel_build.py", "cel_build.py"),
                         ("builder/cel_proxy.py", "cel_proxy.py"), ("builder/versions.env", "versions.env"),
                         ("brand.toml", "brand.toml"), ("tools/brand.py", "brand.py")):
            self.assertIn("type=bind,src=%s/%s,dst=/opt/kahlali/%s,readonly" % (REPO, src, dst), runs[0])
        r, builds, runs = self.build("--keep-image", str(EXAMPLE), FAKE_IMAGE=1)      # current: nothing to do
        self.assertNotIn("/opt/kahlali", runs[0])
        r, builds, runs = self.build("--keep-image", str(EXAMPLE))                    # nothing to keep
        self.assertEqual((r.returncode, builds, runs), (2, [], []))
        r, builds, runs = self.build("--keep-image", "--rebuild-image", str(EXAMPLE), FAKE_IMAGE=1)
        self.assertEqual((r.returncode, builds, runs), (2, [], []))

    def test_offline_prints_a_next_step_that_works(self):
        r, builds, runs = self.build("--verbose", str(EXAMPLE), FAKE_IMAGE=1, FAKE_LABEL="none", FAKE_BUILD="offline")
        self.assertEqual((r.returncode, len(builds), runs), (17, 1, []))             # docker's exit code, no stale build
        step = [x.strip() for x in r.stderr.splitlines() if "--keep-image" in x]
        self.assertEqual(len(step), 1, r.stderr)
        argv = shlex.split(step[0])
        self.assertEqual(argv, ["./kahlali-build", "--keep-image", "--verbose", str(EXAMPLE)])
        r, builds, runs = self.build(*argv[1:], FAKE_IMAGE=1, FAKE_LABEL="none", FAKE_BUILD="offline")
        self.assertEqual((r.returncode, builds, len(runs)), (0, [], 1), r.stderr)

    def test_offline_without_any_image(self):
        r, builds, runs = self.build("--skip-doctor", str(EXAMPLE), FAKE_BUILD="offline")
        self.assertEqual((r.returncode, runs), (17, []))
        self.assertIn("docker load -i kahlali-builder.tar", r.stderr)
        self.assertNotIn("--keep-image", r.stderr)

    def test_usage_text(self):
        r, _, _ = self.build("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--keep-image", r.stdout)
        self.assertTrue(r.stdout.rstrip().endswith("kahlali-port-cache."), r.stdout[-200:])


class InputsTests(Base):
    """The hash covers what goes into the image, and nothing else."""

    def files(self, kit):
        out = subprocess.run([BASH, "-c", '. "$1/tools/builder-inputs.sh"; builder_input_files "$1"', "x", str(kit)],
                             capture_output=True, text=True, check=True).stdout
        return out.splitlines()

    def test_dockerfile_copy_lines_stay_parseable(self):
        for i, line in enumerate((REPO / "builder" / "Dockerfile").read_text().splitlines(), 1):
            self.assertFalse(line.startswith("ADD "), i)
            if line.upper().lstrip().startswith("COPY"):
                w = line.split()
                self.assertTrue(line.startswith("COPY ") and not line.endswith("\\"), (i, line))
                self.assertFalse([x for x in w if x.startswith(("--", "[")) or "*" in x], (i, line))
                for src in w[1:-1]:
                    self.assertTrue((REPO / src).exists(), src)
                if (REPO / w[1]).is_dir():
                    self.assertEqual(len(w), 3, line)                # a directory COPY names one source

    def test_dockerignore_names_are_the_skipped_ones(self):
        ig = {x[3:] for x in (REPO / ".dockerignore").read_text().split() if x.startswith("**/")}
        self.assertEqual(ig, {"dist", ".kahlali-build", "__pycache__", ".DS_Store"})

    def test_content_decides(self):
        with tempfile.TemporaryDirectory() as d:
            kit = Path(d) / "kit"
            shutil.copytree(REPO, kit, ignore=SKIP)
            base = inputs_id(kit)
            self.assertEqual(base, inputs_id(REPO))                  # location does not matter
            self.assertRegex(base, r"^[0-9a-f]{64}$")
            files = self.files(kit)
            for f in ("builder/Dockerfile", ".dockerignore", "builder/versions.env", "brand.toml", "tools/brand.py",
                      "builder/cel_build.py", "builder/cel_proxy.py",
                      "template/python-chaquopy/runtime/cel_port/__init__.py"):
                self.assertIn(f, files)
            for f in files:                                          # each input counts
                p = kit / f
                old = p.read_bytes()
                p.write_bytes(old + b"\n")
                self.assertNotEqual(inputs_id(kit), base, f)
                p.write_bytes(old)
            t = kit / "template" / "python-chaquopy"
            (t / "new file.txt").write_text("x")                     # added file
            self.assertNotEqual(inputs_id(kit), base)
            (t / "new file.txt").unlink()
            (t / "__pycache__").mkdir()
            (t / "__pycache__" / "a.pyc").write_text("x")
            (t / ".DS_Store").write_text("x")
            for f in ("README.md", "kahlali-build", "examples/cpu-temp-dash/README.md", "tools/doctor.sh"):
                (kit / f).write_bytes((kit / f).read_bytes() + b"\n")
            self.assertEqual(inputs_id(kit), base)                   # not in the image: no rebuild

    def test_kit_update_triggers_rebuild(self):
        with tempfile.TemporaryDirectory() as d:
            kit = Path(d) / "kit"
            shutil.copytree(REPO, kit, ignore=SKIP)
            before = inputs_id(kit)
            rt = kit / "template/python-chaquopy/runtime/cel_port/__init__.py"
            rt.write_text(rt.read_text() + "\n# new function\n")     # what git pull does
            r, builds, _ = self.build(str(EXAMPLE), kit=kit, FAKE_IMAGE=1, FAKE_LABEL=before)
            self.assertEqual(len(builds), 1, r.stdout + r.stderr)
            r, builds, _ = self.build(str(EXAMPLE), kit=kit, FAKE_IMAGE=1, FAKE_LABEL=inputs_id(kit))
            self.assertEqual(builds, [])

    def test_same_hash_without_sha256sum(self):
        with tempfile.TemporaryDirectory() as d:
            for t in ("bash", "sort", "find", "grep", "shasum", "perl"):
                p = shutil.which(t)
                if p:
                    os.symlink(p, Path(d) / t)
            if not shutil.which("shasum"):
                self.skipTest("no shasum here")
            got = inputs_id(path=d)
        self.assertEqual(got, inputs_id())


if __name__ == "__main__":
    unittest.main()

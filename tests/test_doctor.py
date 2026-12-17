# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""kahlali-build doctor against a fake PATH: a docker shim and a curl shim simulate each failure (no real Docker,
no network). Also checks doctor stays read-only (no privileged run, no volume create, cache mounted :ro) and
that kahlali-build runs doctor before the first image build."""
import functools
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCTOR = REPO / "tools" / "doctor.sh"
EXAMPLE = REPO / "examples" / "cpu-temp-dash" / "kahlali"
BASH = shutil.which("bash")
# Only these host tools are visible to doctor; docker/curl/systemctl/git/adb/python3 are shims or left out.
BASE_TOOLS = ["bash", "sh", "sed", "awk", "grep", "tr", "cut", "head", "tail", "cat", "uname", "id", "mktemp", "rm",
              "sleep", "dirname", "getconf", "df", "env", "wc", "sort", "ls", "mkdir", "cp", "find", "sha256sum", "shasum", "cksum"]

DOCKER_SHIM = r'''#!@BASH@
echo "$*" >> "$FAKE_LOG"
m=" ${FAKE_DOCKER:-} "
case "$m" in *" wslstub "*)
  echo "The command 'docker' could not be found in this WSL 2 distro. We recommend to activate the WSL integration in Docker Desktop settings." >&2; exit 1 ;; esac
down() {
  case "$m" in
    *" down "*) echo "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?" >&2; return 0 ;;
    *" perm "*) echo "permission denied while trying to connect to the Docker daemon socket at unix:///var/run/docker.sock: Get \"http://%2Fvar%2Frun%2Fdocker.sock/v1.47/version\": dial unix /var/run/docker.sock: connect: permission denied" >&2; return 0 ;;
  esac
  return 1
}
native="${FAKE_NATIVE:-x86_64}"
nplat=amd64; [ "$native" = x86_64 ] || nplat=arm64
REF="busybox:1.37.0@sha256:a7dbc319b1438115a207e11930dc4bb3e643dcb3ec0bdd694bb36cd8fad289ec"
TAG="kahlali-port-doctor-probe:1.37.0"
S="$FAKE_LOG.d"                       # local image store: one file per reference, content = platform
f() { printf '%s/%s' "$S" "$(printf '%s' "$1" | tr '/:@' '___')"; }
if [ ! -d "$S" ]; then
  mkdir -p "$S"
  if [ "${FAKE_PROBE_PRESENT:-0}" = 1 ]; then echo "$nplat" > "$(f "$TAG")"; echo amd64 > "$(f "$TAG-amd64")"; fi
  [ "${FAKE_USER_REF:-0}" = 1 ] && echo "$nplat" > "$(f "$REF")"
fi
case "$1" in
  context) echo "${FAKE_CTX:-default}" ;;
  version) if down; then echo "29.0.0||"; exit 1; fi; echo "29.0.0|29.0.0|amd64" ;;
  info) if down; then exit 1; fi; echo "/var/lib/docker|${FAKE_OSNAME:-Ubuntu 24.04 LTS}|$native|||${FAKE_MEM:-16000000000}|8" ;;
  buildx) case "$m" in *" nobuildx "*) exit 1 ;; esac; echo "github.com/docker/buildx v0.30.0" ;;
  volume) [ "${FAKE_VOL:-none}" != none ] || exit 1 ;;
  pull)
    shift; plat="$nplat"
    while [ $# -gt 1 ]; do case "$1" in --platform) plat="${2#linux/}"; shift ;; esac; shift; done
    case "$m" in *" pullfail "*)
      echo "Error response from daemon: Get \"https://registry-1.docker.io/v2/\": dial tcp: lookup registry-1.docker.io: no such host" >&2; exit 1 ;; esac
    case "$m" in *" classic "*)       # classic image store: one platform per reference
      if [ -e "$(f "$1")" ] && [ "$(cat "$(f "$1")")" != "$plat" ]; then
        echo "cannot overwrite digest sha256:a7dbc319b1438115a207e11930dc4bb3e643dcb3ec0bdd694bb36cd8fad289ec" >&2; exit 1
      fi ;; esac
    echo "$plat" > "$(f "$1")"; echo "$1" ;;
  tag) [ -e "$(f "$2")" ] || exit 1; cp "$(f "$2")" "$(f "$3")" ;;
  image)
    case "$2" in
      inspect) if down; then exit 1; fi
               case "$3 $4" in "kahlali-port-builder"*" --format")
                 [ "${FAKE_IMAGE:-0}" = 1 ] || exit 1
                 case "${FAKE_LABEL:-current}" in    # FAKE_LABEL: current | none | null | any other value
                   current) printf '{"maintainer":"x","%s":"%s"}\n' kahlali.port.builder-inputs "$FAKE_INPUTS" ;;
                   none) echo '{"maintainer":"x"}' ;; null) echo null ;;
                   *) printf '{"kahlali.port.builder-inputs":"%s"}\n' "$FAKE_LABEL" ;;
                 esac; exit 0 ;; esac
               case "$3" in kahlali-port-builder*) [ "${FAKE_IMAGE:-0}" = 1 ]; exit $? ;; *) [ -e "$(f "$3")" ]; exit $? ;; esac ;;
      rm) rm -f "$(f "$3")"; exit 0 ;;
    esac ;;
  build) if [ "${FAKE_BUILD:-ok}" = offline ]; then
           echo "ERROR: failed to solve: ubuntu:22.04: failed to resolve source metadata: dial tcp: lookup registry-1.docker.io: no such host" >&2; exit 17
         fi; exit 0 ;;
  run)
    if down; then exit 125; fi
    amd=0 vol=0 img="" wget=0
    for a in "$@"; do
      case "$a" in linux/amd64) amd=1 ;; *:/x:ro) vol=1 ;; busybox*|kahlali-port-doctor-probe*) img="$a" ;; wget) wget=1 ;; esac
    done
    [ -n "$img" ] || exit 0
    [ -e "$(f "$img")" ] || { echo "Unable to find image '$img' locally" >&2; exit 125; }
    case " $* " in *" type=bind,src="*",dst=/p,readonly "*)
      if [ "${FAKE_MOUNT:-ok}" = missing ]; then
        echo "docker: Error response from daemon: invalid mount config for type \"bind\": bind source path does not exist: /private/tmp/x" >&2; exit 125
      fi
      echo SEEN; exit 0 ;; esac
    if [ "$wget" = 1 ]; then
      case "${FAKE_PROXY_C:-ok}" in
        ok) exit 0 ;;
        refused) echo "wget: can't connect to remote host (127.0.0.1): Connection refused" >&2; exit 1 ;;
        407) echo "wget: server returned error: HTTP/1.1 407 Proxy Authentication Required" >&2; exit 1 ;;
        403) echo "wget: server returned error: HTTP/1.1 403 Forbidden" >&2; exit 1 ;;
      esac
    fi
    if [ "$amd" = 1 ]; then
      if [ "$native" != x86_64 ]; then
        case "$m" in *" noamd64 "*) echo "exec /bin/uname: exec format error" >&2; exit 255 ;; esac
      fi
      echo x86_64; exit 0
    fi
    echo "$native"
    echo "ROOT overlay 100000000 50000000 ${FAKE_FREE_KB:-50000000} 50% /"
    if [ "$vol" = 1 ]; then
      echo "VOL /dev/sda1 100000000 50000000 ${FAKE_FREE_KB:-50000000} 50% /x"
      echo "DU ${FAKE_CACHE_KB:-1300000} /x"
      [ "$FAKE_VOL" = full ] && echo "HAS android-sdk/licenses/android-sdk-license"
      echo "HAS android-sdk/cmdline-tools/latest/bin/sdkmanager"
      echo "HAS android-sdk/platforms/android-36"
      echo "HAS android-sdk/build-tools/36.0.0"
      echo "HAS gradle/caches"
    fi ;;
esac
exit 0
'''



def inputs_id(kit=REPO, path=None):
    """The builder-inputs hash as kahlali-build computes it."""
    return subprocess.run([BASH, "-c", '. "$1/tools/builder-inputs.sh"; builder_inputs_id "$1"', "x", str(kit)],
                          capture_output=True, text=True, check=True,
                          env={"PATH": path or os.environ["PATH"]}).stdout.strip()


THIS_KIT = functools.lru_cache(None)(inputs_id)          # the repo's own hash, computed once per run

CURL_SHIM = r'''#!@BASH@
for a in "$@"; do
  if [ "$a" = -x ] && [ "${FAKE_PROXY_H:-ok}" = fail ]; then
    echo "curl: (7) Failed to connect to proxy" >&2; printf 000; exit 7
  fi
done
case "${FAKE_NET:-ok}" in
  offline) echo "curl: (6) Could not resolve host" >&2; printf 000; exit 6 ;;
  slow) echo "curl: (28) Operation timed out" >&2; printf 000; exit 28 ;;
esac
printf 200
'''


def write_exec(path, text):
    path.write_text(text.replace("@BASH@", BASH))
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class Sandbox:
    def __init__(self, d, docker=True, curl=True, python=True, tools=("git", "adb"), systemctl=None):
        self.bin = Path(d) / "bin"
        self.bin.mkdir()
        self.log = Path(d) / "docker.log"
        self.log.write_text("")
        for t in BASE_TOOLS:
            p = shutil.which(t)
            if p:
                os.symlink(p, self.bin / t)
        if docker:
            write_exec(self.bin / "docker", DOCKER_SHIM)
        if curl:
            write_exec(self.bin / "curl", CURL_SHIM)
        if python:
            os.symlink(sys.executable, self.bin / "python3")
        for t in tools:
            write_exec(self.bin / t, "#!@BASH@\necho \"%s version 1.0\"\n" % t)
        if systemctl:
            write_exec(self.bin / "systemctl", "#!@BASH@\necho %s\n" % systemctl)

    def env(self, **kw):
        e = {"PATH": str(self.bin), "HOME": str(self.bin.parent), "FAKE_LOG": str(self.log),
             "TMPDIR": str(self.bin.parent), "CEL_DOCTOR_OS": "debian", "FAKE_INPUTS": THIS_KIT()}
        e.update({k: str(v) for k, v in kw.items()})
        e.setdefault("CEL_DOCTOR_ARCH", "x86_64" if e.get("FAKE_NATIVE", "x86_64") == "x86_64" else "arm64")
        return e


class DoctorTests(unittest.TestCase):
    def run_doctor(self, *args, sandbox_kw=None, **env):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d, **(sandbox_kw or {}))
            r = subprocess.run([BASH, str(DOCTOR), "--json", *args], capture_output=True, text=True,
                               env=sb.env(**env), timeout=120)
            log = sb.log.read_text()
        self.assertIn(r.returncode, (0, 1, 2), r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["exit_code"], r.returncode)
        checks = {c["id"]: c for c in out["checks"]}
        self.assert_read_only(log)
        return r.returncode, checks, out, log

    PROBE_REF = "busybox:1.37.0@sha256:"

    def assert_read_only(self, log):
        for line in log.splitlines():
            self.assertNotIn("--privileged", line)
            self.assertFalse(line.startswith(("volume create", "volume rm", "system ", "build ", "rmi")), line)
            if line.startswith("pull"):              # only the pinned probe image, by digest
                self.assertIn(self.PROBE_REF, line)
            if line.startswith("tag"):               # busybox@digest -> our kept name
                self.assertRegex(line, r"^tag busybox:1\.37\.0@sha256:\S+ kahlali-port-doctor-probe:1\.37\.0(-amd64)?$")
            if line.startswith("image rm"):          # only ever the busybox@digest name doctor itself created
                self.assertIn(self.PROBE_REF, line)
            if line.startswith("run "):
                self.assertIn("--rm", line)
                if " wget " not in line:             # the proxy reachability probe needs a network
                    self.assertIn("--network none", line)
                for part in line.split():
                    if part.endswith(":/x"):
                        self.fail("cache volume mounted read-write: " + line)

    def assert_config_read(self, c):
        # Python 3.11+ (tomllib) or tomli: ok; older python3 without tomli: the simple fallback reader, a reminder
        st = c["project.config"]
        if sys.version_info < (3, 11) and st["status"] == "warn":
            self.assertIn("simple parser", st["detail"])
        else:
            self.assertEqual(st["status"], "ok", st)

    GOOD = dict(FAKE_IMAGE=1, FAKE_VOL="full", FAKE_PROBE_PRESENT=1)

    def test_all_good_x86(self):
        rc, c, out, _ = self.run_doctor(**self.GOOD)
        self.assertEqual(rc, 0, [x for x in c.values() if x["status"] != "ok"])
        self.assertEqual(out["verdict"], "ready")
        self.assertEqual(c["amd64.run"]["status"], "ok")
        self.assertIn("native", c["amd64.run"]["detail"])
        self.assertEqual(c["licenses.sdk"]["status"], "ok")

    def test_docker_not_installed(self):
        rc, c, _, _ = self.run_doctor(sandbox_kw={"docker": False})
        self.assertEqual(rc, 2)
        self.assertEqual(c["docker.cli"]["status"], "fail")
        self.assertIn("apt-get install -y docker.io", c["docker.cli"]["fix"])
        self.assertEqual(c["amd64.run"]["status"], "skip")

    def test_docker_not_installed_fix_per_os(self):
        for os_key, want in (("macos-arm64", "Apple silicon"), ("macos-intel", "Intel chip"),
                             ("wsl2", "WSL integration"), ("linux", "docs.docker.com/engine")):
            with self.subTest(os=os_key):
                _, c, out, _ = self.run_doctor(sandbox_kw={"docker": False}, CEL_DOCTOR_OS=os_key)
                self.assertEqual(out["host"]["os"], os_key)
                self.assertIn(want, c["docker.cli"]["fix"])

    def test_wsl_stub(self):
        rc, c, _, _ = self.run_doctor(FAKE_DOCKER="wslstub", CEL_DOCTOR_OS="wsl2")
        self.assertEqual(rc, 2)
        self.assertIn("WSL integration", c["docker.cli"]["detail"])

    def test_daemon_down(self):
        rc, c, _, _ = self.run_doctor(FAKE_DOCKER="down")
        self.assertEqual(rc, 2)
        self.assertEqual(c["docker.daemon"]["status"], "fail")
        self.assertIn("systemctl start docker", c["docker.daemon"]["fix"])
        self.assertEqual(c["docker.access"]["status"], "skip")

    def test_daemon_down_colima_profile(self):
        _, c, _, _ = self.run_doctor(FAKE_DOCKER="down", CEL_DOCTOR_OS="macos-arm64", FAKE_CTX="colima-uefi")
        self.assertIn("colima start -p uefi", c["docker.daemon"]["fix"])

    def test_permission_denied(self):
        rc, c, _, _ = self.run_doctor(FAKE_DOCKER="perm", sandbox_kw={"systemctl": "active"})
        self.assertEqual(rc, 2)
        self.assertEqual(c["docker.daemon"]["status"], "ok")          # daemon runs, we just may not use it
        self.assertEqual(c["docker.access"]["status"], "fail")
        self.assertIn("usermod -aG docker", c["docker.access"]["fix"])

    def test_no_amd64(self):
        rc, c, _, log = self.run_doctor(FAKE_NATIVE="aarch64", FAKE_DOCKER="noamd64", CEL_DOCTOR_OS="debian",
                                        **self.GOOD)
        self.assertEqual(rc, 2)
        a = c["amd64.run"]
        self.assertEqual(a["status"], "fail")
        self.assertIn("exec format error", a["detail"])
        self.assertIn("qemu-user-static", a["fix"])
        self.assertIn("tonistiigi/binfmt --install amd64", a["fix"])     # printed, never run (assert_read_only)
        self.assertIn("--platform linux/amd64", log)

    def test_classic_store_drops_own_native_copy_first(self):
        rc, c, _, log = self.run_doctor("--pull-probe", FAKE_NATIVE="aarch64", FAKE_DOCKER="classic noamd64", CEL_DOCTOR_OS="debian",
                                        FAKE_IMAGE=1, FAKE_VOL="full", FAKE_PROBE_PRESENT=0)
        self.assertEqual(c["amd64.run"]["status"], "fail")
        self.assertIn("exec format error", c["amd64.run"]["detail"])
        lines = log.splitlines()
        rm = [i for i, l in enumerate(lines) if l.startswith("image rm busybox")]
        amd = [i for i, l in enumerate(lines) if l.startswith("pull") and "--platform linux/amd64" in l]
        self.assertTrue(rm and amd and rm[0] < amd[0], log)
        self.assertIn("tag " + self.PROBE_REF, log)
        self.assertRegex(log, r"tag \S+ kahlali-port-doctor-probe:1\.37\.0-amd64")

    def test_classic_store_leaves_users_copy(self):
        rc, c, _, log = self.run_doctor("--pull-probe", FAKE_NATIVE="aarch64", FAKE_DOCKER="classic", CEL_DOCTOR_OS="debian",
                                        FAKE_IMAGE=1, FAKE_VOL="full", FAKE_USER_REF=1)
        self.assertEqual(c["amd64.run"]["status"], "warn")
        self.assertIn("does not replace it", c["amd64.run"]["detail"])
        self.assertNotIn("image rm", log)

    def test_containerd_store_both_platforms(self):
        rc, c, _, log = self.run_doctor("--pull-probe", FAKE_NATIVE="aarch64", CEL_DOCTOR_OS="macos-arm64",
                                        FAKE_OSNAME="Docker Desktop", FAKE_IMAGE=1, FAKE_VOL="full")
        self.assertEqual(c["amd64.run"]["status"], "ok")
        self.assertIn("run --rm --network none --platform linux/amd64 kahlali-port-doctor-probe:1.37.0-amd64", log)

    def test_amd64_emulated_ok(self):
        rc, c, _, _ = self.run_doctor(FAKE_NATIVE="aarch64", CEL_DOCTOR_OS="macos-arm64", FAKE_OSNAME="Docker Desktop",
                                      **self.GOOD)
        self.assertEqual(c["amd64.run"]["status"], "ok")
        self.assertIn("emulated", c["amd64.run"]["detail"])

    def test_amd64_fix_mac(self):
        _, c, _, _ = self.run_doctor(FAKE_NATIVE="aarch64", FAKE_DOCKER="noamd64", CEL_DOCTOR_OS="macos-arm64",
                                     FAKE_OSNAME="Docker Desktop", **self.GOOD)
        self.assertIn("Rosetta", c["amd64.run"]["fix"])

    def test_memory(self):
        _, c, _, _ = self.run_doctor(**self.GOOD)
        self.assertEqual(c["docker.memory"]["status"], "ok")
        rc, c, _, _ = self.run_doctor(FAKE_MEM=2000000000, CEL_DOCTOR_OS="macos-arm64", FAKE_NATIVE="aarch64",
                                      FAKE_CTX="colima-hpk", FAKE_OSNAME="Ubuntu 24.04 LTS", **self.GOOD)
        self.assertEqual(rc, 1)
        self.assertEqual(c["docker.memory"]["status"], "warn")
        self.assertIn("colima start -p hpk --memory 6", c["docker.memory"]["fix"])

    def test_disk_too_small(self):
        rc, c, _, _ = self.run_doctor(FAKE_FREE_KB=500 * 1024, **self.GOOD)
        self.assertEqual(rc, 2)
        self.assertEqual(c["disk.free"]["status"], "fail")

    def test_disk_tight_is_reminder(self):
        rc, c, _, _ = self.run_doctor(FAKE_FREE_KB=3 * 1024 * 1024, **self.GOOD)
        self.assertEqual(rc, 1)
        self.assertEqual(c["disk.free"]["status"], "warn")

    def test_first_run_needs_more_disk(self):
        # no image, no cache: 906 + 1254 + 1000 MB needed; 2.5 GB is not enough
        rc, c, _, _ = self.run_doctor("--pull-probe", FAKE_FREE_KB=int(2.5 * 1024 * 1024))
        self.assertEqual(c["disk.free"]["status"], "fail")

    def test_offline_first_run(self):
        rc, c, _, _ = self.run_doctor(FAKE_NET="offline", FAKE_PROBE_PRESENT=1)
        self.assertEqual(rc, 2)
        for k in ("net.google-sdk", "net.google-maven", "net.maven-central", "net.docker-hub", "net.gradle-dist"):
            self.assertEqual(c[k]["status"], "fail", k)
        self.assertEqual(c["net.pypi"]["status"], "warn")
        self.assertIn("cannot resolve", c["net.pypi"]["detail"])

    def test_offline_with_warm_cache_is_reminder(self):
        rc, c, _, _ = self.run_doctor(FAKE_NET="offline", **self.GOOD)
        self.assertEqual(rc, 1)
        self.assertNotIn("net.docker-hub", c)          # image already built: not tested
        self.assertTrue(all(v["status"] == "warn" for k, v in c.items() if k.startswith("net.")))

    def test_pull_fails_offline(self):
        rc, c, _, _ = self.run_doctor("--pull-probe", FAKE_DOCKER="pullfail", FAKE_NET="offline", FAKE_NATIVE="aarch64", FAKE_VOL="full",
                                      FAKE_IMAGE=1)
        self.assertEqual(c["amd64.run"]["status"], "warn")
        self.assertIn("network", c["amd64.run"]["detail"])
        self.assertEqual(c["licenses.sdk"]["status"], "warn")

    def test_no_licenses(self):
        rc, c, _, _ = self.run_doctor(FAKE_IMAGE=1, FAKE_VOL="nolicense", FAKE_PROBE_PRESENT=1)
        self.assertEqual(rc, 1)
        self.assertEqual(c["licenses.sdk"]["status"], "warn")
        self.assertIn("--accept-android-sdk-licenses", c["licenses.sdk"]["fix"])

    def test_no_volume_not_created(self):
        rc, c, _, log = self.run_doctor(FAKE_IMAGE=1, FAKE_VOL="none", FAKE_PROBE_PRESENT=1)
        self.assertEqual(c["licenses.sdk"]["status"], "warn")
        self.assertNotIn(":/x", log)                   # docker run -v would create the volume

    def test_probe_image_kept_and_reused(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            env = sb.env(FAKE_IMAGE=1, FAKE_VOL="full")
            r1 = subprocess.run([BASH, str(DOCTOR), "--pull-probe"], capture_output=True, text=True, env=env)
            log1 = sb.log.read_text()
            sb.log.write_text("")
            subprocess.run([BASH, str(DOCTOR), "--json"], capture_output=True, text=True, env=env)
            log2 = sb.log.read_text()
        self.assertEqual(r1.returncode, 0, r1.stdout)
        self.assertIn("pull -q " + self.PROBE_REF, log1)
        self.assertIn("image rm " + self.PROBE_REF, log1)            # only the busybox@digest name, image stays
        self.assertNotIn("image rm kahlali-port-doctor-probe", log1)
        self.assertIn("run --rm --network none -v kahlali-port-cache:/x:ro kahlali-port-doctor-probe:1.37.0", log1)
        self.assertIn("docker image rm kahlali-port-doctor-probe:1.37.0", r1.stdout)     # how to remove it
        self.assertNotIn("pull", log2)                                   # second run: no pull
        self.assertNotIn("image rm", log2)
        self.assertNotIn("-amd64", log1)                                 # x86_64 host: native is amd64

    def test_probe_remove_hint_is_a_valid_command_on_arm(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            r = subprocess.run([BASH, str(DOCTOR), "--pull-probe"], capture_output=True, text=True,
                               env=sb.env(FAKE_NATIVE="aarch64", CEL_DOCTOR_OS="macos-arm64", FAKE_OSNAME="Docker Desktop",
                                          FAKE_IMAGE=1, FAKE_VOL="full"))
        self.assertIn("docker image rm kahlali-port-doctor-probe:1.37.0 kahlali-port-doctor-probe:1.37.0-amd64)", r.stdout)

    def test_no_pull_without_asking(self):
        # no --pull-probe, no terminal (as in CI or a pipe): nothing is downloaded, the checks that need it say so
        rc, c, _, log = self.run_doctor(FAKE_IMAGE=1, FAKE_VOL="full")
        self.assertNotIn("pull", log)
        self.assertNotIn("run --rm", log)
        self.assertEqual(rc, 1)
        self.assertEqual(c["amd64.run"]["status"], "ok")                 # x86_64 Docker: known without a container
        self.assertEqual(c["licenses.sdk"]["status"], "warn")
        self.assertIn("did not download", c["licenses.sdk"]["detail"])
        self.assertIn("--pull-probe", c["licenses.sdk"]["fix"])
        rc, c, _, log = self.run_doctor(FAKE_NATIVE="aarch64", CEL_DOCTOR_OS="macos-arm64", FAKE_OSNAME="Docker Desktop",
                                        FAKE_IMAGE=1, FAKE_VOL="full")
        self.assertNotIn("pull", log)
        self.assertEqual(c["amd64.run"]["status"], "warn")
        self.assertIn("did not download", c["amd64.run"]["detail"])
        self.assertIn("./kahlali-build doctor --pull-probe", c["amd64.run"]["fix"])
        self.assertIn("did not download", c["disk.free"]["detail"])

    def test_asks_before_pulling_in_a_terminal(self):
        import pty
        import threading
        for answer, pulled in ((b"y\n", True), (b"\n", False)):
            with self.subTest(answer=answer), tempfile.TemporaryDirectory() as d:
                sb = Sandbox(d)
                master, slave = pty.openpty()
                seen, sent = [], []

                def read():
                    while True:
                        try:
                            chunk = os.read(master, 4096)
                        except OSError:
                            return
                        if not chunk:
                            return
                        seen.append(chunk)
                        if not sent and b"[y/N]" in b"".join(seen):
                            sent.append(os.write(master, answer))
                t = threading.Thread(target=read, daemon=True)
                t.start()
                r = subprocess.run([BASH, str(DOCTOR)], stdin=slave, stderr=slave, stdout=subprocess.PIPE, text=True,
                                   env=sb.env(FAKE_IMAGE=1, FAKE_VOL="full"), timeout=120)
                os.close(slave)
                t.join(5)
                os.close(master)
                self.assertIn(b"Pull it now? [y/N]", b"".join(seen))
                self.assertEqual("pull -q " + self.PROBE_REF in sb.log.read_text(), pulled)
                self.assertEqual(r.returncode, 0 if pulled else 1, r.stdout)

    def test_offline_flag(self):
        rc, c, _, log = self.run_doctor("--offline", FAKE_IMAGE=1, FAKE_VOL="full")
        self.assertNotIn("pull", log)                                    # --offline: no pull either
        self.assertEqual([k for k in c if k.startswith("net.")], ["net.offline"])
        self.assertEqual(c["net.offline"]["status"], "warn")
        rc, c, _, log = self.run_doctor("--offline", HTTPS_PROXY="http://192.0.2.2:3128", **self.GOOD)
        self.assertEqual([k for k in c if k.startswith("net.")], ["net.offline"])
        self.assertEqual(c["net.offline"]["status"], "skip")              # image and caches here: nothing to fetch
        self.assertNotIn("wget", log)
        self.assertEqual(rc, 0)

    def test_host_support(self):
        rc, c, _, _ = self.run_doctor(FAKE_NATIVE="aarch64", CEL_DOCTOR_OS="debian", **self.GOOD)
        self.assertEqual(rc, 2)
        self.assertEqual(c["host.support"]["status"], "fail")
        self.assertIn("not supported", c["host.support"]["detail"])
        self.assertIn(c["amd64.run"]["status"], ("ok", "warn"))     # emulation works; still not a build host
        rc, c, _, _ = self.run_doctor(FAKE_NATIVE="aarch64", CEL_DOCTOR_OS="macos-arm64", FAKE_OSNAME="Docker Desktop",
                                      **self.GOOD)
        self.assertEqual(c["host.support"]["status"], "ok")
        self.assertEqual(rc, 0)

    def test_no_proxy_no_check(self):
        _, c, _, log = self.run_doctor(**self.GOOD)
        self.assertNotIn("net.proxy", c)
        self.assertNotIn("wget", log)

    def test_proxy_works(self):
        rc, c, _, log = self.run_doctor(HTTPS_PROXY="http://bob:secret@192.0.2.2:3128", no_proxy="localhost", **self.GOOD)
        p = c["net.proxy"]
        self.assertEqual(p["status"], "ok", p)
        self.assertEqual(rc, 0)
        self.assertIn("192.0.2.2:3128", p["detail"])
        self.assertIn("container via proxy: works", p["detail"])
        self.assertNotIn("secret", p["detail"] + p["fix"])
        self.assertNotIn("secret", log)                     # passed by name (-e http_proxy), never in argv
        self.assertIn("run --rm -e http_proxy kahlali-port-doctor-probe:1.37.0 wget", log)

    def test_proxy_lowercase(self):
        _, c, _, _ = self.run_doctor(https_proxy="http://192.0.2.2:3128", **self.GOOD)
        self.assertEqual(c["net.proxy"]["status"], "ok")
        self.assertIn("HTTPS_PROXY=http://192.0.2.2:3128", c["net.proxy"]["detail"])

    def test_proxy_on_loopback_unreachable_from_containers(self):
        rc, c, _, _ = self.run_doctor(HTTPS_PROXY="http://127.0.0.1:7890", FAKE_PROXY_C="refused", **self.GOOD)
        p = c["net.proxy"]
        self.assertEqual(rc, 2)
        self.assertEqual(p["status"], "fail")
        self.assertIn("cannot reach the proxy", p["detail"])
        self.assertIn("container itself", p["fix"])

    def test_proxy_auth_required(self):
        _, c, _, _ = self.run_doctor(HTTPS_PROXY="http://192.0.2.2:3128", FAKE_PROXY_C="407", **self.GOOD)
        self.assertEqual(c["net.proxy"]["status"], "fail")
        self.assertIn("407", c["net.proxy"]["detail"])
        self.assertIn("USER:PASSWORD", c["net.proxy"]["fix"])

    def test_proxy_dead_from_host(self):
        _, c, _, _ = self.run_doctor(HTTPS_PROXY="http://u:pw@192.0.2.2:3128", FAKE_PROXY_H="fail", FAKE_PROXY_C="refused",
                                     **self.GOOD)
        self.assertEqual(c["net.proxy"]["status"], "fail")
        self.assertNotIn("pw@", c["net.proxy"]["detail"] + c["net.proxy"]["fix"])

    def test_proxy_reached_but_test_url_refused_is_reminder(self):
        rc, c, _, _ = self.run_doctor(HTTPS_PROXY="http://192.0.2.2:3128", FAKE_PROXY_C="403", **self.GOOD)
        self.assertEqual(c["net.proxy"]["status"], "warn")
        self.assertEqual(rc, 1)

    def test_optional_tools_missing_are_reminders(self):
        rc, c, _, _ = self.run_doctor(sandbox_kw={"python": False, "tools": ()}, **self.GOOD)
        self.assertEqual(rc, 1)
        for k in ("tools.python3", "tools.git", "tools.adb"):
            self.assertEqual(c[k]["status"], "warn", k)

    def test_project_ok_with_port_check(self):
        rc, c, _, _ = self.run_doctor(str(EXAMPLE), **self.GOOD)
        self.assert_config_read(c)
        self.assertEqual(c["project.python"]["status"], "ok")
        self.assertEqual(c["project.portcheck"]["status"], "ok")
        self.assertIn("0 blocker", c["project.portcheck"]["detail"])

    def test_project_visible_to_docker(self):
        rc, c, _, log = self.run_doctor(str(EXAMPLE), **self.GOOD)
        self.assertEqual(c["project.mount"]["status"], "ok")
        self.assertIn(",dst=/p,readonly", log)
        rc, c, _, _ = self.run_doctor(str(EXAMPLE), FAKE_MOUNT="missing", CEL_DOCTOR_OS="macos-arm64",
                                      FAKE_NATIVE="aarch64", FAKE_CTX="colima-hpk", **self.GOOD)
        self.assertEqual(rc, 2)
        m = c["project.mount"]
        self.assertEqual(m["status"], "fail")
        self.assertIn("bind source path does not exist", m["detail"])
        self.assertIn("home directory", m["fix"])
        self.assertIn("colima stop -p hpk", m["fix"])

    def mount_fix(self, colima_yaml=None, **env):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            if colima_yaml is not None:
                p = Path(d) / ".colima" / "hpk" / "colima.yaml"
                p.parent.mkdir(parents=True)
                p.write_text(colima_yaml)
            r = subprocess.run([BASH, str(DOCTOR), "--json", str(EXAMPLE)], capture_output=True, text=True,
                               env=sb.env(FAKE_MOUNT="missing", CEL_DOCTOR_OS="macos-arm64", FAKE_NATIVE="aarch64",
                                          FAKE_CTX="colima-hpk", **{**self.GOOD, **env}))
        return {c["id"]: c for c in json.loads(r.stdout)["checks"]}["project.mount"]["fix"]

    def test_colima_mount_fix_follows_colima_yaml(self):
        # a profile with its own mounts: those folders are named, the home directory is not offered as shared
        fix = self.mount_fix("# Volume mounts\nmounts:\n  - location: /Users/x/uefi\n    writable: true\n\n"
                             "  # extra\n  - location: /Volumes/work\n    writable: false\n\ndiskImage: \"\"\n"
                             "other:\n  - location: /not-a-mount\n")
        self.assertIn("  /Users/x/uefi\n  /Volumes/work\n", fix)
        self.assertNotIn("not-a-mount", fix)
        self.assertNotIn("home directory", fix)
        self.assertIn('  - location: "%s"' % EXAMPLE, fix)
        self.assertIn("colima stop -p hpk && colima start -p hpk", fix)
        # no mounts listed (Colima's default), or no file found: the home directory, kept in the suggested list
        for y in ("mounts: []\ndiskImage: \"\"\n", "mounts:\ndiskImage: \"\"\n", None):
            fix = self.mount_fix(y)
            self.assertIn("home directory", fix)
            self.assertIn('mounts:\n  - location: "~"\n    writable: true\n  - location: "%s"' % EXAMPLE, fix)

    def test_image_from_other_kit_files(self):
        rc, c, _, _ = self.run_doctor(FAKE_LABEL="0ld", **self.GOOD)
        self.assertEqual(rc, 0)
        self.assertIn("next kahlali-build rebuilds it", c["docker.image"]["detail"])
        self.assertEqual(c["net.docker-hub"]["status"], "ok")          # the rebuild needs it, so it is tested
        _, c, _, _ = self.run_doctor(**self.GOOD)
        self.assertIn("is built", c["docker.image"]["detail"])
        self.assertNotIn("net.docker-hub", c)
        rc, c, _, _ = self.run_doctor(FAKE_LABEL="none", FAKE_NET="offline", **self.GOOD)
        self.assertEqual(rc, 1)                                        # offline: a reminder, --keep-image works
        self.assertIn("--keep-image", c["net.docker-hub"]["detail"])

    def test_project_blockers_are_reminders(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            shutil.copytree(EXAMPLE, p / "proj")
            (p / "proj" / "src" / "gpio.py").write_text('LED = "/sys/class/gpio/gpio17/value"\n')
            rc, c, _, _ = self.run_doctor(str(p / "proj"), **self.GOOD)
        self.assertEqual(rc, 1)
        self.assertEqual(c["project.portcheck"]["status"], "warn")
        self.assertIn("HW-GPIO", c["project.portcheck"]["detail"])

    def test_project_wrong_python_and_missing_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            shutil.copytree(EXAMPLE, p / "proj")
            cfg = p / "proj" / "cel-app.toml"
            cfg.write_text(cfg.read_text().replace('version = "3.10"', 'version = "3.12"'))
            rc, c, _, _ = self.run_doctor(str(p / "proj"), **self.GOOD)
            self.assertEqual(rc, 2)
            self.assertEqual(c["project.python"]["status"], "fail")
            cfg.write_text("[app\nid = ")
            rc, c, _, _ = self.run_doctor(str(p / "proj"), **self.GOOD)
            self.assertEqual(c["project.config"]["status"], "fail")
            cfg.unlink()
            rc, c, _, _ = self.run_doctor(str(p / "proj"), **self.GOOD)
            self.assertEqual(c["project.config"]["status"], "fail")

    def test_config_name_comes_from_brand(self):
        with tempfile.TemporaryDirectory() as d:
            kit = Path(d) / "kit"
            shutil.copytree(REPO, kit, ignore=shutil.ignore_patterns(".git", "dist", ".kahlali-build", "__pycache__"))
            b = kit / "brand.toml"
            b.write_text(b.read_text().replace('"cel-app.toml"', '"kahlali-app.toml"'))
            proj = kit / "examples" / "cpu-temp-dash" / "kahlali"
            (proj / "cel-app.toml").rename(proj / "kahlali-app.toml")
            sb = Sandbox(d)
            r = subprocess.run([BASH, str(kit / "tools" / "doctor.sh"), "--json", str(proj)], capture_output=True,
                               text=True, env=sb.env(**self.GOOD))
            out = json.loads(r.stdout)
        self.assertEqual(out["app_config"], "kahlali-app.toml")
        c = {x["id"]: x for x in out["checks"]}
        self.assert_config_read(c)
        self.assertEqual(c["project.config"]["title"], "kahlali-app.toml")

    def test_human_output(self):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            r = subprocess.run([BASH, str(DOCTOR)], capture_output=True, text=True,
                               env=sb.env(FAKE_DOCKER="down"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("✗ daemon running", r.stdout)
        self.assertIn("fix: sudo systemctl start docker", r.stdout)
        self.assertIn("NOT READY", r.stdout)

    def test_usage_error(self):
        r = subprocess.run([BASH, str(DOCTOR), "--bogus"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class CelBuildRunsDoctorTests(unittest.TestCase):
    def run_build(self, *args, **env):
        with tempfile.TemporaryDirectory() as d:
            sb = Sandbox(d)
            r = subprocess.run([BASH, str(REPO / "kahlali-build"), *args], capture_output=True, text=True,
                               env=sb.env(**env), cwd=d)
            return r, sb.log.read_text()

    def test_first_run_stops_when_not_ready(self):
        r, log = self.run_build(str(EXAMPLE), FAKE_DOCKER="down")
        self.assertEqual(r.returncode, 2)
        self.assertIn("not ready", r.stderr)
        self.assertNotIn("\nbuild ", "\n" + log)

    def test_skip_doctor(self):
        r, log = self.run_build("--skip-doctor", str(EXAMPLE), FAKE_DOCKER="")
        self.assertNotIn("run --rm --network none", log)
        self.assertIn("\nbuild ", "\n" + log)

    def test_reminders_continue(self):
        r, log = self.run_build(str(EXAMPLE), FAKE_VOL="none")     # no image, no cache: licenses reminder
        self.assertIn("continuing", r.stdout)
        self.assertIn("\nbuild ", "\n" + log)

    def test_no_doctor_when_image_exists(self):
        r, log = self.run_build(str(EXAMPLE), FAKE_IMAGE=1)
        self.assertNotIn("busybox", log)

    def test_mounts_fail_loudly(self):
        r, log = self.run_build(str(EXAMPLE), FAKE_IMAGE=1)
        run = [l for l in log.splitlines() if l.startswith("run ") and "kahlali-port-builder" in l][0]
        self.assertIn("--mount type=bind,src=%s,dst=/src" % EXAMPLE, run)
        with tempfile.TemporaryDirectory() as d:
            r, log = self.run_build("--licenses-from", d, str(EXAMPLE), FAKE_IMAGE=1)
        self.assertIn(",dst=/licenses,readonly", log)

    def test_proxy_passed_by_name(self):
        r, log = self.run_build(str(EXAMPLE), FAKE_IMAGE=1, https_proxy="http://bob:secret@192.0.2.2:3128",
                                NO_PROXY="localhost")
        run = [l for l in log.splitlines() if l.startswith("run ") and "kahlali-port-builder" in l][0]
        for n in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy"):
            self.assertIn("-e %s " % n, run)
        self.assertNotIn("HTTP_PROXY", run)                  # not set
        self.assertNotIn("secret", log)
        self.assertNotIn("secret", r.stdout + r.stderr)
        self.assertIn("HTTPS_PROXY=http://***@192.0.2.2:3128", r.stdout)

    def test_proxy_build_args(self):
        r, log = self.run_build("--skip-doctor", str(EXAMPLE), HTTP_PROXY="http://192.0.2.2:3128")
        b = [l for l in log.splitlines() if l.startswith("build ")][0]
        self.assertIn("--build-arg HTTP_PROXY --build-arg http_proxy", b)
        self.assertNotIn("192.0.2.2", b)

    def test_proxy_off(self):
        r, log = self.run_build(str(EXAMPLE), FAKE_IMAGE=1, HTTPS_PROXY="http://192.0.2.2:3128", CEL_BUILD_PROXY="off")
        self.assertNotIn("PROXY", log)

    def test_doctor_subcommand(self):
        r, _ = self.run_build("doctor", "--json", FAKE_IMAGE=1, FAKE_VOL="full", FAKE_PROBE_PRESENT=1)
        self.assertEqual(json.loads(r.stdout)["verdict"], "ready")


if __name__ == "__main__":
    unittest.main()

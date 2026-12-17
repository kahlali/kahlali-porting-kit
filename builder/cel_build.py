#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""In-container builder: Python project (<app_config from brand.toml>) -> APK. Runs inside the kahlali-port-builder image.

  cel_build.py build [--release --keystore F --key-alias A --store-pass-file F [--key-pass-file F]]
  cel_build.py init NAME          copy the starter project into /src/NAME
  cel_build.py sdk                only set up the Android SDK (download + licenses)

Mounts: /src = your project (read/write: dist/ and .kahlali-build/ are written), /cache = SDK + Gradle caches,
optional /licenses = license files you accepted before (<sdk>/licenses).
Nothing from Google is in this image: the Android SDK is downloaded on first use into /cache, from
dl.google.com, and checked against the SHA-256 in versions.env. You accept Google's SDK licenses yourself.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

try:
    import tomllib
except ImportError:          # Python 3.10 (the build interpreter Chaquopy needs for Python 3.10 apps)
    import tomli as tomllib

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]       # image: /opt/kahlali/brand.py; repo: tools/brand.py
import brand as _brand  # noqa: E402
import cel_proxy  # noqa: E402

BRAND = _brand.load(start=HERE)        # brand.toml: Java package, runtime module name, config file name
CONFIG = BRAND["app_config"]
TEMPLATE = Path(os.environ.get("CEL_TEMPLATE", "/opt/kahlali/template/python-chaquopy"))
SRC = Path("/src")
CACHE = Path("/cache")
SDK = CACHE / "android-sdk"
WORK = Path("/work/project")
PROXY = cel_proxy.load(os.environ)      # HTTP(S)_PROXY / NO_PROXY passed in by kahlali-build (docker run -e)


def log(msg):
    print("[kahlali-build] " + msg, flush=True)


def die(msg, code=1):
    print("[kahlali-build] ERROR: " + msg, file=sys.stderr, flush=True)
    sys.exit(code)


def versions():
    v = {}
    for line in (HERE / "versions.env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            k, _, val = line.partition("=")
            v[k.strip()] = val.strip().strip('"')
    return v


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- Android SDK (downloaded on the user's side)

LICENSE_HELP = """Google's Android SDK licenses have not been accepted in this cache yet. Run once, interactively:
    kahlali-build --accept-android-sdk-licenses <project>
Google's sdkmanager shows each license and you answer y/N yourself. kahlali-build never accepts licenses for you.
(--licenses-from DIR only copies acceptance files you created yourself the same way, e.g. for your own CI.)"""


def setup_sdk(v, accept_interactive=False):
    sm = SDK / "cmdline-tools" / "latest" / "bin" / "sdkmanager"
    if not sm.exists():
        url = v["CMDLINE_TOOLS_URL"]
        z = CACHE / "downloads" / os.path.basename(url)
        z.parent.mkdir(parents=True, exist_ok=True)
        if not z.exists() or sha256(z) != v["CMDLINE_TOOLS_SHA256"]:
            log(f"downloading Android command-line tools from {url}")   # urllib reads the proxy variables
            tmp = z.with_suffix(".part")
            urllib.request.urlretrieve(url, tmp)
            tmp.rename(z)
        got = sha256(z)
        if got != v["CMDLINE_TOOLS_SHA256"]:
            z.unlink()
            die(f"SHA-256 mismatch for {url}: got {got}, expected {v['CMDLINE_TOOLS_SHA256']}")
        log(f"cmdline-tools sha256 OK ({got})")
        dst = SDK / "cmdline-tools"
        shutil.rmtree(dst, ignore_errors=True)
        dst.mkdir(parents=True)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(dst)
        (dst / "cmdline-tools").rename(dst / "latest")
        for p in (dst / "latest" / "bin").iterdir():
            p.chmod(0o755)
    lic = SDK / "licenses"
    if Path("/licenses").is_dir():
        lic.mkdir(parents=True, exist_ok=True)
        for p in Path("/licenses").iterdir():
            if p.is_file():
                shutil.copy(p, lic / p.name)
        log("using license acceptance files from /licenses (accepted earlier by you)")
    if not (lic / "android-sdk-license").exists():
        if not accept_interactive:
            die(LICENSE_HELP)
        if not sys.stdin.isatty():
            die("--accept-android-sdk-licenses needs an interactive terminal (docker run -it)")
        subprocess.run([str(sm), f"--sdk_root={SDK}", "--licenses"] + cel_proxy.sdkmanager_args(PROXY), check=False)
        if not (lic / "android-sdk-license").exists():
            die("licenses were not accepted; stopping")
    # The complete component list. Gradle's own SDK auto-download is switched off (template gradle.properties),
    # so nothing else is installed behind your back; a component needing a license you have not accepted fails.
    pkgs = [f"platforms;android-{v['COMPILE_SDK']}", f"build-tools;{v['BUILD_TOOLS']}", "platform-tools"]
    missing = [p for p in pkgs if not (SDK / p.replace(";", "/")).exists()]
    if missing:
        log("installing " + ", ".join(missing))
        subprocess.run([str(sm), f"--sdk_root={SDK}", "--install"] + cel_proxy.sdkmanager_args(PROXY) + missing,
                       check=True,
                       stdout=subprocess.DEVNULL if not os.environ.get("CEL_VERBOSE") else None)
    return SDK


# ---------------------------------------------------------------- project config

def _seconds(an, key, default, lo, hi=86400):
    """[android].<key>: whole seconds, 0 = off, else lo..hi."""
    n = an.get(key, default)
    if isinstance(n, bool) or not isinstance(n, int) or not (n == 0 or lo <= n <= hi):
        die(f"{CONFIG}: [android].{key} must be 0 (off) or a whole number of seconds from {lo} to {hi}, not {n!r}")
    return n


def load_config(proj: Path):
    f = proj / CONFIG
    if not f.exists():
        if proj == SRC and not any(SRC.iterdir()):
            die(f"{SRC} is empty inside the container: Docker cannot see your project folder (Docker Desktop: file "
                "sharing; Colima: mounts in colima.yaml). Move the project to a folder shared with Docker or share "
                "its folder; what to change here: kahlali-build doctor <project>")
        die(f"{f} not found. Start from the starter: kahlali-build --init <name>")
    c = tomllib.loads(f.read_text())
    app, py, an = c.get("app", {}), c.get("python", {}), c.get("android", {})
    for k in ("id", "name"):
        if k not in app:
            die(f"{CONFIG}: [app].{k} is required")
    if not re.fullmatch(r"[a-zA-Z][\w]*(\.[a-zA-Z][\w]*)+", app["id"]):
        die(f"[app].id {app['id']!r} is not a valid Android application id (like com.example.myapp)")
    entry = py.get("entry", "main:main")
    if ":" not in entry:
        die("[python].entry must look like module:function")
    mod, fn = entry.split(":", 1)
    return {
        "id": app["id"], "name": app["name"],
        "version_name": str(app.get("version_name", "1.0")), "version_code": int(app.get("version_code", 1)),
        "py_version": str(py.get("version", "3.10")), "source": py.get("source", "src"),
        "requirements": py.get("requirements", "requirements.txt"),
        "entry_module": mod, "entry_func": fn,
        "abis": list(an.get("abis", ["arm64-v8a", "x86_64"])),
        "ui_port": int(an.get("ui_port", 0)),
        "min_sdk": int(an.get("min_sdk", 33)), "target_sdk": int(an.get("target_sdk", 36)),
        "on_exit": an.get("on_exit", "crash"),
        "on_thread_error": an.get("on_thread_error", "log"),
        "alive_timeout_s": _seconds(an, "alive_timeout_s", 60, 10),
        "ui_watchdog_s": _seconds(an, "ui_watchdog_s", 0, 10),
        "cleartext_hosts": list(an.get("cleartext_hosts", [])),
        "permissions": list(an.get("permissions", [])),
    }


def _xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def render(cfg, v, proj: Path, work: Path = None):
    work = work or WORK
    if cfg["py_version"] != v["BUILD_PYTHON_VERSION"]:
        die(f"this builder image has Python {v['BUILD_PYTHON_VERSION']} as Chaquopy's build interpreter; "
            f"{CONFIG} asks for {cfg['py_version']}. Use [python].version = \"{v['BUILD_PYTHON_VERSION']}\" "
            "(other versions: README, section \"Changing the Python version\").")
    if cfg["on_exit"] not in ("crash", "stop"):
        die("[android].on_exit must be crash or stop")
    if cfg["on_thread_error"] not in ("log", "crash"):
        die("[android].on_thread_error must be log or crash")
    if cfg["ui_watchdog_s"] and cfg["ui_port"] <= 0:
        die("[android].ui_watchdog_s checks the web page on ui_port; set ui_port, or ui_watchdog_s = 0")
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(TEMPLATE, work, ignore=shutil.ignore_patterns("runtime", "starter"))
    java_root = work / "app" / "src" / "main" / "java"
    (java_root / "_package_").rename(_mkparent(java_root / Path(*BRAND["java_package"].split("."))))
    pysrc = work / "app" / "src" / "main" / "python"
    src = proj / cfg["source"]
    if not src.is_dir():
        die(f"[python].source {cfg['source']!r} is not a directory in your project")
    shutil.copytree(src, pysrc, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
    mod = BRAND["runtime_module"]
    if (pysrc / mod).exists():
        log(f"your source has its own {mod}/ - keeping yours")
    else:
        shutil.copytree(TEMPLATE / "runtime" / mod, pysrc / mod)
    pip_lines = []
    req = proj / cfg["requirements"]
    if req.is_file() and any(l.strip() and not l.strip().startswith("#") for l in req.read_text().splitlines()):
        shutil.copy(req, work / "app" / "requirements.txt")
        pip_lines.append('            install "-r", "requirements.txt"')
    stubs = proj / "cel-api-stubs.jar"
    if stubs.is_file():
        (work / "app" / "libs").mkdir(exist_ok=True)
        shutil.copy(stubs, work / "app" / "libs" / "cel-api-stubs.jar")
        log("including cel-api-stubs.jar (Kahlali AIDL client API)")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", cfg["name"]).strip("-") or "kahlali-app"
    tokens = {
        "JAVA_PACKAGE": BRAND["java_package"], "RUNTIME_MODULE": BRAND["runtime_module"],
        "APP_ID": cfg["id"], "APP_NAME": cfg["name"].replace("'", "\\'"), "APP_SLUG": slug,
        "VERSION_CODE": str(cfg["version_code"]), "VERSION_NAME": cfg["version_name"],
        "PY_VERSION": cfg["py_version"], "BUILD_PYTHON": "python" + v["BUILD_PYTHON_VERSION"],
        "MIN_SDK": str(cfg["min_sdk"]), "TARGET_SDK": str(cfg["target_sdk"]), "COMPILE_SDK": v["COMPILE_SDK"],
        "BUILD_TOOLS": v["BUILD_TOOLS"], "AGP_VERSION": v["AGP_VERSION"], "CHAQUOPY_VERSION": v["CHAQUOPY_VERSION"],
        "ABIS": ", ".join("'%s'" % a for a in cfg["abis"]),
        "ENTRY_MODULE": cfg["entry_module"], "ENTRY_FUNC": cfg["entry_func"],
        "UI_PORT": str(cfg["ui_port"]), "ON_EXIT": cfg["on_exit"], "ON_THREAD_ERROR": cfg["on_thread_error"],
        "ALIVE_TIMEOUT_S": str(cfg["alive_timeout_s"]), "UI_WATCHDOG_S": str(cfg["ui_watchdog_s"]),
        "PIP_INSTALLS": "\n".join(pip_lines),
        "CLEARTEXT_DOMAINS": "\n".join('        <domain includeSubdomains="false">%s</domain>' % _xml_escape(h)
                                       for h in cfg["cleartext_hosts"]),
        "EXTRA_PERMISSIONS": "\n".join('    <uses-permission android:name="%s" />' % _xml_escape(p)
                                       for p in cfg["permissions"]),
    }
    for p in work.rglob("*"):
        if p.is_file() and p.suffix in (".gradle", ".xml", ".properties", ".java"):
            t = p.read_text()
            t2 = re.sub(r"@([A-Z_]+)@", lambda m: tokens.get(m.group(1), m.group(0)), t)
            left = re.findall(r"@[A-Z_]{3,}@", t2)
            if left:
                die(f"template token(s) not filled in {p}: {left}")
            p.write_text(t2)
    props = cel_proxy.gradle_properties(PROXY)
    if props:       # the rendered copy in /work, never your project
        gp = work / "gradle.properties"
        gp.write_text(gp.read_text().rstrip("\n") + "\n" + "\n".join(props) + "\n")


def _mkparent(p: Path):
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def debug_keystore(proj: Path):
    """One debug key per project, kept in <project>/.kahlali-build/, so rebuilt APKs install over the old one
    (the Kahlali console refuses an update signed with a different key)."""
    ks = proj / ".kahlali-build" / "debug.keystore"
    if not ks.exists():
        ks.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["keytool", "-genkeypair", "-keystore", str(ks), "-storepass", "android", "-keypass", "android",
                        "-alias", "androiddebugkey", "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                        "-dname", "CN=Android Debug,O=Android,C=US"], check=True, stdout=subprocess.DEVNULL)
        log(f"created debug key {ks.relative_to(proj)} (keep it; do not ship release builds with it)")
    home_ks = Path.home() / ".android" / "debug.keystore"
    home_ks.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(ks, home_ks)


def chown_like_src(paths):
    st = SRC.stat()
    for top in paths:
        if not top.exists():
            continue
        for p in [top] + list(top.rglob("*")):
            try:
                os.chown(p, st.st_uid, st.st_gid)
            except OSError:
                pass


def cmd_build(a):
    v = versions()
    t0 = time.time()
    cfg = load_config(SRC)
    if PROXY:
        log("proxy: " + cel_proxy.describe(PROXY) + " -> Gradle systemProp, sdkmanager --proxy, pip")
    log(f"project {cfg['id']} {cfg['version_name']} ({cfg['version_code']}), Python {cfg['py_version']}, "
        f"ABIs {cfg['abis']}, entry {cfg['entry_module']}:{cfg['entry_func']}, ui_port {cfg['ui_port']}")
    setup_sdk(v, a.accept_android_sdk_licenses)
    render(cfg, v, SRC)
    variant = "release" if a.release else "debug"
    gradle_args = ["gradle", "-p", str(WORK), "--no-daemon", "--console=plain", "-q" if not a.verbose else "--info",
                   f":app:assemble{variant.capitalize()}"]
    if a.release:
        if not (a.keystore and a.key_alias and a.store_pass_file):
            die("--release needs --keystore, --key-alias and --store-pass-file (paths inside /src or /keys)")
        gradle_args += [f"-Pcel.keystore={a.keystore}", f"-Pcel.keyAlias={a.key_alias}",
                        f"-Pcel.storePassFile={a.store_pass_file}"]
        if a.key_pass_file:
            gradle_args.append(f"-Pcel.keyPassFile={a.key_pass_file}")
    else:
        debug_keystore(SRC)
    env = dict(os.environ, ANDROID_HOME=str(SDK), ANDROID_SDK_ROOT=str(SDK), GRADLE_USER_HOME=str(CACHE / "gradle"))
    env.update(cel_proxy.env_vars(os.environ))          # both spellings, for pip run by Chaquopy
    log("gradle " + " ".join(gradle_args[1:]))
    r = subprocess.run(gradle_args, env=env)
    if r.returncode != 0:
        die(f"gradle failed (exit {r.returncode}); rerun with --verbose", r.returncode)
    out_dir = WORK / "app" / "build" / "outputs" / "apk" / variant
    apks = sorted(out_dir.glob("*.apk"))
    if not apks:
        die(f"no APK in {out_dir}")
    dist = SRC / "dist"
    dist.mkdir(exist_ok=True)
    dst = dist / f"{cfg['id']}-{cfg['version_name']}-{variant}.apk"
    shutil.copy(apks[0], dst)
    chown_like_src([dist, SRC / ".kahlali-build"])
    log(f"APK: dist/{dst.name}  ({dst.stat().st_size / 1e6:.1f} MB)")
    log(f"sha256 {sha256(dst)}")
    log(f"done in {time.time() - t0:.0f} s")


def cmd_init(a):
    dst = SRC / a.name
    if dst.exists():
        die(f"{a.name} already exists")
    shutil.copytree(TEMPLATE / "starter", dst)
    chown_like_src([dst])
    log(f"created {a.name}/ - edit {a.name}/{CONFIG}, then: kahlali-build {a.name}")


def cmd_sdk(a):
    if PROXY:
        log("proxy: " + cel_proxy.describe(PROXY))
    setup_sdk(versions(), a.accept_android_sdk_licenses)
    log(f"Android SDK ready in the cache volume ({SDK})")


def main():
    ap = argparse.ArgumentParser(prog="kahlali-build")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--accept-android-sdk-licenses", action="store_true")
    b.add_argument("--release", action="store_true")
    b.add_argument("--keystore")
    b.add_argument("--key-alias")
    b.add_argument("--store-pass-file")
    b.add_argument("--key-pass-file")
    b.add_argument("--verbose", action="store_true")
    i = sub.add_parser("init")
    i.add_argument("name")
    s = sub.add_parser("sdk")
    s.add_argument("--accept-android-sdk-licenses", action="store_true")
    a = ap.parse_args()
    {"build": cmd_build, "init": cmd_init, "sdk": cmd_sdk}[a.cmd](a)


if __name__ == "__main__":
    main()

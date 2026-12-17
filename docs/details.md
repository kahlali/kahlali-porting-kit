# Kahlali Porting Kit: details

[繁體中文](details.zh-TW.md)

This page has the details that the [README](../README.md) leaves out. Read the README first.

## What you get

We do not rewrite your program, but we give you four things:

- **The porting checker** `kahlali-port-check`, in [`bin/kahlali-port-check`](../bin/kahlali-port-check) and [`port_check/`](../port_check/). It scans your source for things that do not carry over to Android, such as /dev, serial ports, GPIO, systemd, absolute paths, root, V4L2, hard-coded IPs and cleartext HTTP. For each one it prints the Kahlali/Android way to do it. It also checks whether your Python dependencies have Android builds. The checker is pure Python and works offline.
- **A Python project template**, in [`template/python-chaquopy/`](../template/python-chaquopy/). It is an APK shell based on Chaquopy, a tool that lets an Android app run Python. It has a foreground service that runs your entry point, a WebView that shows your web page, the service Kahlali uses to start your app and keep it running (`KEEP_ALIVE`), and the `cel_port` helper module. `cel_port` gives you the private folders and calls the local API of CelShell, the Kahlali component that supervises your app.
- **Packaging in a container**, in [`kahlali-build`](../kahlali-build) and [`builder/`](../builder/). One command turns your project (with `cel-app.toml`) into an APK. The Android SDK is downloaded on your side on the first run, and its SHA-256 is checked.
- **A tutorial sample**, in [`examples/cpu-temp-dash/`](../examples/cpu-temp-dash/) and [`docs/tutorial-python.md`](tutorial-python.md). It reads the CPU temperature, sends a report over HTTP at intervals and serves a web page. The Linux original and the ported version sit side by side, and every change is marked `PORT:`.

## Development machine

The kit packages on your computer. The Android toolchain runs inside a container, so you install **no JDK and no Android SDK**. What you need:

- OS: x86_64 Linux, macOS (Intel or Apple silicon), or Windows 10/11 with WSL2. Details and caveats are in [Supported build hosts](#supported-build-hosts). Linux on ARM is not supported as a build machine.
- Docker: Docker Engine or Docker Desktop (Colima works on macOS). Docker needs **about 4 GB of memory**, because Gradle inside the container runs with a 2 GB heap. Colima's default VM has 2 GiB, which is too little.
- Disk: about 3.2 GB for the first run, plus 5 GB of headroom. That is the builder image 0.9 GB, the cache volume (Android SDK, Gradle, Chaquopy) 1.3 GB, and about 1 GB while building. `./kahlali-build doctor` checks it.
- Python: 3.8 or later, for the porting checker, which uses the standard library only. The Python version of your app itself is set in the project file (the builder uses 3.10).
- Network: needed on the first run. The hosts that must be reachable are in [Requirements](#requirements). For a proxy, see [Behind a proxy](#behind-a-proxy).
- JDK / Android SDK: not needed on your machine. They are inside the builder image: OpenJDK 17, Gradle 9.4.1, Android SDK platform 36 and build-tools 36.0.0. They are downloaded on your side on the first run.

Build time for the tutorial sample is below. We *measured* it following the quick start, with the SDK licenses accepted from an existing acceptance file.

| Host | First run (builder image + SDK + APK) | Later builds |
|---|---|---|
| x86_64 Linux, 16 threads, Docker | 95 s | 9 s |
| macOS Apple silicon, Colima (4 CPUs, 6 GB, Rosetta) | 209 s | 27 s |
| macOS Apple silicon, Colima without Rosetta (QEMU emulation, 6 CPUs, 8 GB) | 384 s | 67 s |

The APK is 19.6 MB. The first-run time depends mostly on your network. Behind a proxy we measured 112 s on the Linux host.

## Supported build hosts

The builder is a linux/amd64 container. The reason is that Google ships the Linux Android SDK build tools (aapt2, d8, zipalign and so on) for x86_64 only. That decides where you can package:

| Host | Packaging | Notes |
|---|---|---|
| **x86_64 Linux** (Ubuntu, Debian, other distros) | supported, fastest | Docker Engine; your user in the `docker` group (or rootless Docker) |
| **macOS, Apple silicon** | supported, emulated | Docker Desktop (Rosetta or QEMU emulation) or Colima with `--vm-type vz --vz-rosetta`; several times slower than x86_64 |
| **macOS, Intel** | supported, native | Docker Desktop or Colima |
| **Windows 10/11, WSL2** | supported | Docker Desktop with WSL integration for your distro; keep the project inside the Linux file system, not `/mnt/c` |
| **Linux on ARM** (arm64 boards) | **not supported as a build machine** | see below |

On Linux on ARM, the x86_64 image would have to run under qemu-user emulation. Gradle and the JVM are not verified there, and on 16K-page kernels they are not expected to work. So `./kahlali-build doctor` answers 2 (not ready) on such hosts **on purpose**. Build on one of the hosts above and copy the APK over. The ARM machine can still run `kahlali-port-check` and install the APK with adb.

Docker needs about **4 GB of memory** for the build (Gradle runs with a 2 GB heap) and ~3.2 GB of disk on the first run. doctor checks both.

### Colima (macOS) notes

- Colima's default VM has 2 GiB of memory, which is too little, so start it with more. For example, on Apple silicon:
  `colima start --vm-type vz --vz-rosetta --cpu 4 --memory 6`. On Intel, drop `--vm-type vz --vz-rosetta`.
- Homebrew's `docker` formula does not include **buildx**. Without it, `docker build` falls back to Docker's legacy builder. It prints a deprecation notice and is slower, but it builds this image fine, and doctor shows it as a reminder.
  To use BuildKit instead: `brew install docker-buildx`, and add `"cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins"]` to
  `~/.docker/config.json` (Intel Macs: `/usr/local/lib/docker/cli-plugins`).
- By default Colima shares only your **home directory** with its VM. Keep the kit, your projects and any `--licenses-from` folder under `~`. A folder outside it, for example under `/tmp`, is not visible to the build container.
- If you changed `mounts:` in `~/.colima/<profile>/colima.yaml`, that list counts instead; it replaces the home directory. When doctor finds that your project is not visible, it prints the current list and the entry to add.
- If you also run the Kahlali container on this Mac, its guide uses a Colima profile `kahlali` without Rosetta. Give the kit its own profile, for example `colima start --profile kit --vm-type vz --vz-rosetta --cpu 4 --memory 6`. Each `colima start` makes its profile the current Docker context, so check `docker context ls` before you build or run the container.

## Quick start

You need Docker on one of the hosts above, git, and Python 3.8+ for the checker. Here the tutorial sample
`examples/cpu-temp-dash/kahlali` is used as the project. Use your own project directory the same way.

### 1. Get the kit

The `git clone` commands are in the [README](../README.md#quick-start).

Clone it **under your home directory**, and keep your projects there too. Docker on macOS and Windows runs in a VM that only sees shared folders, and Colima shares your home directory by default. doctor checks that Docker can see the project ("visible to Docker").

### 2. Check this machine: doctor

```sh
./kahlali-build doctor examples/cpu-temp-dash/kahlali
```

doctor lists everything that would stop you, all at once. Details are in [Checking your machine: doctor](#checking-your-machine-doctor) below. On the first run it asks before pulling its ~2 MB test image (busybox) from Docker Hub; answer y.

The exit code means:

- 0: ready.
- 1: ready, with reminders. On a fresh machine you will see at least "Android SDK licenses: not yet"; that is step 3.
- 2: not ready. Fix the ✗ items first.

### 3. Accept Google's Android SDK licenses (once)

The Android SDK is Google's software, under Google's license terms. This kit does not distribute the SDK. The builder downloads it from Google (dl.google.com) on your machine, so **you accept Google's licenses yourself, in your own name**. The kit never accepts them for you and has no option to do so.

Run the command from the [README](../README.md#quick-start) (`./kahlali-build --accept-android-sdk-licenses …`) in a terminal, because the license questions are interactive.

The first run builds the builder image and downloads the SDK command-line tools. Then Google's `sdkmanager` says how many SDK package licenses are not accepted yet. In a fresh SDK, checked 2026-11-14, it printed:
`8 of 8 SDK package licenses not accepted. Review licenses that have not been accepted (y/N)?`
Answer `y` to review them. Each license is printed in full, followed by `Accept? (y/N):`.

The components this kit installs are `platforms;android-36`, `build-tools;36.0.0` and `platform-tools`, listed in `builder/versions.env`. They all need the **`android-sdk-license`** (Android Software Development Kit License Agreement). The other licenses cover SDK components this kit does not install, and you may decline them. If `android-sdk-license` is not accepted, the build stops. After the licenses, the same run continues and builds the APK (step 4).

sdkmanager shows the complete text of each license before asking. The Android SDK terms are also published at https://developer.android.com/studio/terms.

You do this only once. The acceptance is stored in the Docker volume `kahlali-port-cache` (`android-sdk/licenses/`), together with the SDK, so later builds do not ask again. If you delete the volume (`docker volume rm kahlali-port-cache`), you accept again. If Google adds new terms or the kit pins new components, the build stops and asks again.

In CI, or anywhere without an interactive terminal, use `--licenses-from DIR` to copy acceptance files into the cache, e.g.
`./kahlali-build --licenses-from ./my-sdk-licenses examples/cpu-temp-dash/kahlali`. `DIR` must contain files that **you** created by accepting the licenses the same way, not files from someone else. For example, the `licenses/` folder of an Android SDK on which you ran `sdkmanager --licenses` yourself, or the volume's `android-sdk/licenses/` after step 3.

`./kahlali-build doctor` reports whether the acceptance record is in the cache (the "Android SDK licenses" item).

### 4. Build the APK

The run in step 3 already built the tutorial APK. Every later build is just:

```sh
./kahlali-build examples/cpu-temp-dash/kahlali
ls examples/cpu-temp-dash/kahlali/dist/          # com.coreedgelab.example.cputempdash-1.0-debug.apk
```

The first run on x86_64 takes a few minutes for the image, plus a few minutes for the SDK and Gradle downloads. Under emulation on Apple silicon it takes much longer. Colima without Rosetta falls back to QEMU, which is roughly twice as slow again. Later builds reuse the cache.

While it installs the SDK the first time, Google's sdkmanager prints a notice such as `WARNING: The SDK Manager CLI tool (sdkmanager) is deprecated`. It does not affect the build and can be ignored.

### 5. Your own app

```sh
./bin/kahlali-port-check --lang en path/to/your-linux-app      # what does not carry over to Android, and what to do
./kahlali-build --init myapp                                    # or add a cel-app.toml to your project (below)
./kahlali-build doctor myapp
./kahlali-build myapp                                           # -> myapp/dist/*.apk
```

`kahlali-port-check` options:

- `--lang zh|en`: output language.
- `--md FILE`: write the Markdown to a file instead of the screen.
- `--json FILE`: also write the JSON result. `--json -` prints JSON instead of Markdown.
- `--python 3.X`: target Python, default 3.10.
- `--abi ABI`: default arm64-v8a; repeat it for more.
- `--fail-on blocker|change|never`: sets the exit code.
- `--include-comments`: also scan lines that are only comments.
- `--version`.

### 6. Install on Kahlali

In the Kahlali console: Apps > Managed app > upload APK > Lock.
Or over REST: `POST /api/v1/apps/install?then=lock` (admin). This is a console endpoint and not in the customer contract; see the SDK's [REST guide](https://github.com/kahlali/kahlali-sdk/blob/main/docs/en/04-rest.md#other-console-endpoints).
The full walk-through is in the [tutorial](tutorial-python.md). It also shows the automatic restart after a kill.

### 7. Updating the kit

```sh
git pull
./kahlali-build path/to/your-app
```

The builder image holds a copy of the template and the builder scripts. On each run `kahlali-build` compares the image with your copy of the kit: `builder/Dockerfile` and the files it COPYs (`template/`, the builder scripts, `builder/versions.env`, `brand.toml`). When they differ, it **rebuilds the image by itself** and prints one line saying why. Layers that did not change come from Docker's build cache if it is still there.
`--rebuild-image` forces a rebuild. The replaced image can be removed with `docker image prune`. It asks first, and it removes every untagged old image on this machine.

Rebuilding needs the network. If you are offline for now, use the existing image with this kit's template and scripts mounted over the old ones:

```sh
./kahlali-build --keep-image path/to/your-app
```

JDK, Gradle and Python then stay the ones in the image. If `builder/versions.env` changed the Gradle or Python version, rebuild once you are online. The kit folder must be visible to Docker too.

For a build machine that never has network: on a machine that has, run `./kahlali-build` from the same kit version, then `docker save -o kahlali-builder.tar kahlali-port-builder:0.1`. On the build machine, run `docker load -i kahlali-builder.tar`. The SDK and Gradle dependencies are in the `kahlali-port-cache` volume, and that machine needs them as well.

## Checking your machine: doctor

```sh
./kahlali-build doctor                       # the machine only
./kahlali-build doctor path/to/your-app      # plus the project: config file, Python version, one kahlali-port-check run
./kahlali-build doctor --json                # structured output (CI / support)
./kahlali-build doctor --pull-probe          # pull the missing test image without asking (CI; see below)
./kahlali-build doctor --offline             # no network at all: no HTTPS HEAD requests, no pull
```

Each item is ✓ (fine), ! (reminder, the build can run) or ✗ (cannot run). It comes with the reason and **the fix for your OS**. Fixes are given for macOS Apple silicon / Intel, Debian / Ubuntu, other Linux and WSL2. Exit code 0 means ready, 1 means ready with reminders, and 2 means not ready.

What doctor checks:

- Host: whether this is a supported build host (see above; Linux on ARM is ✗).
- Docker: installed, daemon running, usable without sudo. It tells "permission denied" apart from a stopped daemon. It also checks the memory available to Docker, whether the builder image is built, and buildx.
- linux/amd64: it actually runs a tiny official busybox container with `--platform linux/amd64 --rm`. The builder is x86_64, and Apple silicon emulates it, which is slower.
- Disk: free space where Docker keeps images (measured from inside a container), and how much the cache volume uses. The first run needs ~3.2 GB (image 0.9 + cache 1.3 + build 1.0); keep 5 GB more.
- Network: HTTPS HEAD requests, 5 s each, to dl.google.com, Google Maven, Maven Central (Chaquopy plugin), Gradle Plugin Portal, chaquo.com (native packages) and PyPI. Before the image exists, or when it has to be rebuilt, also Docker Hub, the Ubuntu archive and services.gradle.org.
- Proxy (if set): it tests the proxy itself. It goes through the proxy over HTTPS from this host, and sends a request through it from inside a container. A proxy on `127.0.0.1` works for your shell but not for containers. Credentials are shown as `***`.
- SDK licenses: it mounts the cache volume read-only and looks for the record of your acceptance. If there is none, it tells you to do step 3.
- Optional tools: python3 >= 3.8 (checker), git, adb (installing the APK). Missing ones are reminders only.
- Project (if given): the config file (name from `brand.toml`) exists and parses, `[python].version` matches the builder, and the folder is visible to Docker (read-only bind mount). Plus a kahlali-port-check summary.

doctor is **read-only**. It installs nothing, changes no setting and accepts no license. Fix commands are printed for you to run.

On the network, it sends HTTPS HEAD requests to the hosts in the "Network" item above (none with `--offline`).

Its test containers use `--rm`, and all except the proxy test use `--network none`. They use the official busybox image (~2 MB, pinned by digest in `builder/versions.env`).

**When this machine does not have that image yet, doctor does not download it on its own.** In a terminal it asks `Pull it now? [y/N]` and pulls from Docker Hub only if you answer y. `--pull-probe` pulls without asking, for CI.

There is no pull if you answer n, use `--json`, have no terminal (a pipe, CI) or use `--offline`. The items that need the image then show ! "... doctor did not download it" with the `--pull-probe` command. Those items are SDK licenses; on a Mac or WSL2 also disk; on an ARM host also linux/amd64. The other items are checked as usual.

Once pulled, the image is **kept** as `kahlali-port-doctor-probe:1.37.0` (plus `kahlali-port-doctor-probe:1.37.0-amd64` on ARM hosts). So later runs need no pull and do not count against Docker Hub's pull limit. Remove it any time:

```sh
docker image rm kahlali-port-doctor-probe:1.37.0 kahlali-port-doctor-probe:1.37.0-amd64    # -amd64 exists on ARM hosts only
```

The first `kahlali-build` run, when there is no builder image yet, runs doctor automatically. It asks before pulling the test image there too. If the result is 2 it stops; if it is 1 it prints the reminders and continues. `--skip-doctor` skips it.

## Behind a proxy

If your shell has `HTTP_PROXY`, `HTTPS_PROXY` or `NO_PROXY` (upper or lower case), `kahlali-build` passes them on:

- To `docker build` as build args. apt-get and the Gradle download in the image build use them, and Docker does not keep them in the image history. To `docker run` as environment variables. Only the names are passed, so the values do not appear in the process list.
- Inside the builder, Gradle gets `systemProp.http(s).proxyHost/Port/nonProxyHosts` (plus `proxyUser/Password` if the URL has credentials). They go in the container's own copy of `gradle.properties`, so your project files are not touched.
  sdkmanager gets `--proxy=http --proxy_host --proxy_port`. pip (run by Chaquopy) and the SDK download read the variables directly.
- Credentials (`http://user:password@host:port`) are used, but printed as `***` in kahlali-build and doctor output. sdkmanager has no proxy-password option, so with a proxy that needs credentials, dl.google.com must be reachable without them.
- `NO_PROXY` CIDR entries (such as `10.0.0.0/8`) cannot be expressed for Gradle and are skipped. Hostnames and `.domain` work.
- The proxy must be reachable **from containers**. Inside a container, `127.0.0.1`/`localhost` is the container itself. Use the host's LAN address (Docker Desktop: `host.docker.internal`). doctor tests exactly this.
- The `ubuntu` base image is pulled by the Docker daemon, which uses its own proxy setting. On Docker Desktop that is Settings > Resources > Proxies; on Linux see https://docs.docker.com/engine/daemon/proxy/. doctor prints the daemon's proxy.
- `CEL_BUILD_PROXY=off ./kahlali-build ...` does not pass the proxy variables.

kahlali-build and doctor also read two other environment variables. `CEL_BUILDER_IMAGE` is the tag of the builder image (default `kahlali-port-builder:0.1`). `CEL_BUILDER_CACHE` is the name of the cache volume (default `kahlali-port-cache`).

## Project file

On Linux a systemd unit describes how your program runs. Here `cel-app.toml` takes its place:

```toml
[app]
id = "com.example.myapp"        # Android application id; never change it after release
name = "My App"
version_code = 1                # raise it on every update (the device also accepts the same number again; it will not catch this for you)
version_name = "1.0"            # shown to people; default "1.0"
[python]
version = "3.10"                # = build interpreter in the builder image
source = "src"
entry = "myapp:main"            # module:function, runs forever (your ExecStart)
requirements = "requirements.txt"
[android]
abis = ["arm64-v8a", "x86_64"]
ui_port = 8000                  # screen = WebView on http://127.0.0.1:8000/ ; 0 = headless. One port per app (below)
on_exit = "crash"               # entry returned/raised -> crash -> Kahlali restarts the app ("stop" = stays stopped)
alive_timeout_s = 60            # restart if cel_port.alive(), once called, stops being called; 0 = off
ui_watchdog_s = 0               # restart if the page on ui_port, once up, stops answering; 0 = off
on_thread_error = "log"         # uncaught exception in a Python thread: "log" or "crash"
cleartext_hosts = []            # plain-HTTP hosts for the WebView / Java HTTP, besides 127.0.0.1/localhost
permissions = []                # extra Android permissions, e.g. ["android.permission.CAMERA"]
min_sdk = 33                    # lowest Android API level the APK installs on (default 33 = Android 13)
target_sdk = 36                 # default 36 = Android 16
```

**If one device has two or more of these apps, each needs its own `ui_port`.** All apps share 127.0.0.1, and the starter, the tutorial and the example all use 8000. When you change `ui_port`, change the port your code listens on too (the starter's `PORT = 8000`).

If the port is already taken when the app starts, the template does not start your program, because it would fail to bind and crash again and again. Instead the screen says `Port 8000 is already used by another app on this device`, and does not show the other app's page. The tag `CelPort` in logcat, the Android system log, says the same. Once the port is free, your program starts by itself.

The debug signing key is kept in `<project>/.kahlali-build/debug.keystore`. Keep it, so that later builds install over earlier ones. Kahlali refuses an update signed with a different key.

For release builds: `--release --keystore F --key-alias A --store-pass-file F`. Paths are relative to the project, and passwords are read from files.
The first `--release` build downloads Android lint (`com.android.tools.lint:lint-gradle`) from Google Maven. The release-only lintVital check needs it; debug builds do not use it. It then stays in the cache volume. So a machine that has only built debug APKs still needs the network for its first release build.

## What the template APK contains

```
MainActivity      screen: ui_port>0 -> WebView on http://127.0.0.1:<ui_port>/ ; 0 -> status text (running, or stopped and why)
AppService        foreground service (specialUse), started when the screen opens
KeepAliveService  Kahlali keep-alive contract: action com.coreedgelab.cel.action.KEEP_ALIVE, bound by CelShell
PyRunner          runs [python].entry on a background thread; whichever of the two services comes up first starts it,
                  one run per process; if it returns/raises and on_exit="crash", the process crashes and Kahlali restarts it
Watchdog          liveness checks (next section), on Java threads: they work while Python is stuck
cel_port       Python: app_dir() / cache_dir() / is_android() / celshell() / battery_temp_c() / bind_cel_service()
                  alive() / restart_info() (what Kahlali said when it started the app) / last_exit_info() (standard Android)
                  native_lib_dir() / package_name() / android_context(); celshell() has login() / login_from_file() / status()
manifest          INTERNET; <queries> for CelShell; WebView and Java HTTP: cleartext only to 127.0.0.1/localhost
                  (+ your cleartext_hosts)
```

stdout and stderr go to logcat, under the tags `python.stdout` / `python.stderr`. Sources are packaged as .py files, so tracebacks show your line numbers.
It also means that **anyone who has the APK can read your Python source**. Keep passwords and keys out of it.

`cleartext_hosts` covers the WebView and Java HTTP. Connections that Python opens itself (`urllib`, anything on a plain socket) are **not limited by it**.
To a host that is not listed, plain HTTP from Python works, while Java `HttpURLConnection` is refused. We measured this in the x86 test container. The Android documentation also says there is [no expectation that the Socket API honors this setting](https://developer.android.com/guide/topics/manifest/application-element#usesCleartextTraffic).
So the system does not stop a plain-HTTP report. Using HTTPS is up to you.

## Stuck programs: liveness checks

Kahlali watches the process: when it ends, Kahlali restarts it. But a stuck Python program still has its process, its screen and its notification, so Kahlali sees nothing wrong.

So the template has three checks, set in `[android]` in `cel-app.toml`. When one of them finds a problem, the template crashes the process, and Kahlali restarts the app by its usual rules for crashes.

- `alive_timeout_s`, default 60. After your program has called `cel_port.alive()` once, no further call for this many seconds means crash and restart. **Never called means not checked.** 0 turns it off; the range is 10 to 86400.
- `ui_watchdog_s`, default 0 (off). After the page on `ui_port` (`GET http://127.0.0.1:<ui_port>/`) has answered once, no answer of any kind for this many seconds means crash and restart. The range is 10 to 86400.
- `on_thread_error`, default `"log"`. This is what happens to an exception that nobody catches in a Python thread. `"log"` prints the traceback, as Python does; that thread is gone and the rest goes on. `"crash"` means crash and restart.

```python
import cel_port

while True:
    cel_port.alive()          # every round, and after every step that may take long; cheap; does nothing on Linux
    do_work()
    time.sleep(5)
```

Things to keep in mind:

- **Put it in the right place**: the loop that does the work. A separate thread that only calls `alive()` in effect switches the check off. With several loops, use the one that must not stop.
- **Allow more time than the slowest normal step takes**, including DNS lookups, network timeouts and large files. If the time is too short, a slow network turns into a crash loop. Repeated crashes are backed off and cooled down as usual, and enough of them restart the whole device.
- Only time in which this process really runs is counted (a monotonic clock). Changing the system time, device sleep or pausing the whole process does not count.
- The watchdog is on the Java side. So a Python deadlock, an endless loop and C code that keeps the GIL all trigger it. The GIL is the global interpreter lock: only the thread that holds it can run Python code.
- `ui_watchdog_s` only asks whether an answer comes. 404, 500 and redirects count, and so does a slow answer within the time. The server must accept a second connection while the page is open. Leave it off for a single-threaded server with keep-alive connections, or for one that a single request can block.
- `on_thread_error = "crash"` covers uncaught exceptions in a `threading.Thread`. These are **not covered**, so catch them in your program:
  - `ThreadPoolExecutor`: the exception stays in the future.
  - asyncio tasks: the exception stays in the task. An exception from the main coroutine of `asyncio.run()` does reach the entry point and is handled by `on_exit`.
  - exceptions while a web server handles one request;
  - `SystemExit`.
- C code (a native package, for example) that keeps the GIL for more than 10 seconds at a time may also be crashed by the Android runtime. The log then says `PyObject.finalize() timed out after 10 seconds`. It happens when the Java side is about to free a Python object. It is unrelated to these checks; we saw it in the x86 test container. Split long computations, or use functions that release the GIL.
- Still not noticed: a program that gets stuck **before** its first `alive()`, a web server that never came up, and a program that keeps calling `alive()` while its results are wrong.
- **Switch it off for debugging.** The watchdog cannot see a Python debugger (pdb, debugpy) waiting at a breakpoint, and takes it for a stuck program. Before debugging, set `alive_timeout_s` and `ui_watchdog_s` to 0 and package again.
- The reason is visible. logcat (tag `CelPort`) and the kill records (`GET /api/v1/kills`, `message` in `am_crash`) read `Python has not reported for 60 s (cel_port.alive(), alive_timeout_s = 60)` or `no answer from the app's web page ...`.

`on_exit = "stop"` means "ended and stays ended". There is no crash, **Kahlali does not restart it**, and the checks stop with it. Use the default `"crash"` for a program that must keep running.

## Programs without a screen: background role

Kahlali can manage several apps. One is in the foreground and has the screen. The others are in the background and have no screen. For a background app, CelShell binds `KeepAliveService`, which starts the app and keeps it running.

The template works for both. In the background role, that binding starts your entry point. It runs again after a crash, a kill or a restart of the container. Opening the screen later does not run it twice. We measured this in the x86 test container.

There is no `cel.restart_reason` in the background role, so `cel_port.restart_info()` is `None`.
While unlocked (the default setting), a background app is started once when the device or container starts. If you have just made it a background app, it first starts at the next device or container start. After that it is restarted after a crash or a kill.

## Why Chaquopy (checked against official sources, 2026-11-12)

We compared four tools for running Python on Android:

- **Chaquopy 17.2 (our choice), MIT license.** A Gradle plugin that produces a normal Android project. It supports Python 3.10–3.15, minSdk 24, and arm64-v8a/x86_64. The kit's template builds for API 33 and up (`min_sdk`). It has **prebuilt native packages** such as numpy, opencv, scipy and pandas, with no NDK needed. It mixes with Java and can call the Kahlali AIDL stubs. It means the least change to an existing Linux program: no new UI toolkit, and the code is packaged as is.
- **BeeWare Briefcase 0.4.x, BSD-3-Clause license.** The UI must be rewritten in Toga. Good for new cross-platform GUIs.
- **python-for-android / Buildozer, MIT license.** Tied to Kivy (or the webview bootstrap) and to recipes, with long builds. Fits projects already on Kivy.
- **CPython official Android (3.13+), PSF license.** Embedding only (JNI + libpython). The CPython docs themselves point app developers to the tools above.

numpy and opencv Android builds line up best on **Python 3.10**. opencv-python 4.5.1.48 is cp310 only, and numpy 1.26.2 goes up to cp313. So the builder image is pinned to 3.10. Sources and snapshot: [THIRD_PARTY.md](../THIRD_PARTY.md).

What 3.10 costs you:

- **Upstream support for Python 3.10 ended on 2026-10-01** ([Python release schedule](https://devguide.python.org/versions/)). There are no security updates after that. It is still the default because a newer Python loses native packages such as opencv and scipy. If you do not need them, you can [change the Python version](#changing-the-python-version).
- **Hosts with 16 KB memory pages** (`getconf PAGESIZE` prints `16384`): Chaquopy itself supports them, but
  [many existing Android wheels fail to load there, and Python 3.13 or later is recommended](https://chaquo.com/chaquopy/doc/current/changelog.html).
  That is from the 17.0.0 notes; everything built before 2024-10-13 fails, see the [maintainer's notes](https://github.com/chaquo/chaquopy/issues/1171).
  We have not tested native packages on such a host.
- **Packages that only publish an sdist (source archive) cannot be installed.** Since version 17, Chaquopy runs pip with
  `--only-binary` ([notes](https://chaquo.com/chaquopy/doc/current/changelog.html)). So even a pure-Python package needs a
  wheel on PyPI, and so do the packages it depends on.

## What the community edition includes

The template and the checker follow the Kahlali community edition (container, v0.1).

- **Included**: supervising the apps you hand over to Kahlali and healing them when something goes wrong, upload-and-lock, the CelShell local REST API (`/api/v1`; the public `status/summary` endpoint needs no login), Camera2 (external UVC cameras), and standard Android APIs.
- **Not in the community edition, available as partner projects**: serial ports, GPIO, I2C/SPI and other peripheral IO. The checker flags these explicitly.
- Templates for Qt (androiddeployqt) and for "web UI + native daemon" are planned for v0.2.

## Android SDK licenses

See [Quick start, step 3](#3-accept-googles-android-sdk-licenses-once). In short, you accept Google's licenses yourself, interactively, and the kit never does it for you.
The Android Gradle plugin's automatic SDK download is switched off. Every installed component is listed in `builder/versions.env`.

## Renaming

The Java package, the in-APK Python helper module and the project config file name are set in one place: [`brand.toml`](../brand.toml).

To rename:

1. Edit `brand.toml`.
2. Run `python3 tools/apply-brand.py`. It rewrites docs, examples and tests, and moves the runtime module directory.
3. Run `./tests/run-all.sh` (includes `--check`).
4. Run `./kahlali-build ...`. The builder image is rebuilt by itself.

## License

- Templates, checker, packaging scripts, samples and docs in this repository: **Apache License 2.0**, Copyright (C) 2026 Hsin-Hsien Lee. See [LICENSE](../LICENSE) and [NOTICE](../NOTICE).
  The apps you build are yours. Template code may go into closed-source products, as long as you keep the license notice.
- Third-party tools keep their own licenses and are **not included** here. They are downloaded on your side: Chaquopy
  (MIT), Gradle (Apache-2.0), Android SDK (Google's Android SDK License, accepted by you), OpenJDK (GPLv2 + Classpath
  Exception, Ubuntu package), CPython (PSF). Versions and SHA-256: [THIRD_PARTY.md](../THIRD_PARTY.md).
- pip packages you put into your APK keep their own licenses. Check them before shipping.
- Android is a trademark of Google LLC. Docker is a trademark of Docker, Inc. Kahlali is based on the Android Open Source
  Project (AOSP). Other names belong to their owners and are used only to identify the software this kit works with. No
  affiliation or endorsement is implied. See [TRADEMARK.md](https://github.com/kahlali/kahlali-container/blob/main/TRADEMARK.md).

## Requirements

- Checker: Python 3.8+, standard library only.
- Packaging: Docker on x86_64 Linux, macOS or Windows WSL2, not Linux on ARM (see [supported build hosts](#supported-build-hosts)). Docker needs ~4 GB of memory. x86_64 is fastest. Apple silicon emulates the image (`--platform linux/amd64`), which is much slower.
- Disk: the image ~0.9 GB, the cache volume (SDK + Gradle + Chaquopy) ~1.3 GB, and ~1 GB more while building. We measured this on 2026-11-14 on x86_64; `./kahlali-build doctor` checks it.
- Network: the first build needs dl.google.com, services.gradle.org, Google Maven, Maven Central, Gradle Plugin Portal, chaquo.com (native packages) and PyPI. The first `--release` build also needs Google Maven again (Android lint). Building the image also needs Docker Hub and the Ubuntu archive. For a proxy, see [Behind a proxy](#behind-a-proxy).

## Tests

```sh
./tests/run-all.sh                                         # offline: checker, runtime helper, proxy shim, doctor (fake docker) + brand check
./tests/smoke-build.sh --accept-android-sdk-licenses     # full APK build of the tutorial sample (Docker; interactive the first time)
```

The Java part of the liveness tests needs a JDK on PATH. Without one, it is skipped.

## Changing the Python version

The builder image uses Python 3.10 from Ubuntu 22.04 as the Chaquopy build interpreter. Chaquopy needs the same major and minor version as the app.

For 3.12, for example:

1. In `builder/versions.env`, set `BASE_IMAGE` to a base that ships that version (`ubuntu:24.04` = 3.12).
2. Set `BUILD_PYTHON_VERSION` to the same version.
3. Run `./kahlali-build ...`. The builder image is rebuilt by itself.

Mind the native packages (opencv is cp310 only). Run the checker with `--python 3.12` first and look at the dependency table.

# Tutorial: turn a Python app on Linux into a managed APK on Kahlali

[繁體中文](tutorial-python.zh-TW.md)

This tutorial is for engineers who have a Python program that runs on Linux, for example on a single-board computer, an industrial PC or Ubuntu.
On Kahlali you want it to start at boot, come back after it is killed, and keep the screen. On Kahlali such an app is called a managed app: Kahlali supervises it and keeps it running.

We use the sample in [`examples/cpu-temp-dash/`](../examples/cpu-temp-dash/). It reads the CPU temperature, reports it over HTTP every
30 seconds and serves a web page. We wrote all of it ourselves; it contains no third-party assets.

The steps are: **start from the Linux original → run the checker → change the program → package it → upload it in the console and lock → watch it come back
automatically after a kill**.

| You need | Notes |
|---|---|
| Docker | Packaging runs in a container. The image is x86_64, because Google only ships the Linux SDK build-tools for x86_64. On Apple silicon, Docker runs it under emulation, which is slower |
| Python 3.8+ | Only for the checker, which uses the standard library only |
| A Kahlali device | The container edition, and a console account (admin) |
| adb (optional) | adb is the Android command-line tool for talking to a device. Here it is for reading logs and for the kill test |

---

## 1. What the Linux original looks like

The original is [`linux/cputemp.py`](../examples/cpu-temp-dash/linux/cputemp.py) and [`linux/cpu-temp-dash.service`](../examples/cpu-temp-dash/linux/cpu-temp-dash.service).
It is written the way many Linux device programs are:

- It reads `/sys/class/thermal/thermal_zone*/temp`.
- The report URL is hard-coded: `http://192.168.10.50:9000/report`.
- State goes to `/var/lib/...`, and logs go to `/var/log/...`.
- The web page binds port 80, so the program needs root. It starts by checking `os.geteuid() != 0`.
- It blinks the LED on GPIO 17 on every report.
- systemd, the Linux service manager, brings it back when it dies, because of `Restart=always`.

On Linux, run `sudo python3 linux/cputemp.py`, then open `http://<ip>/` in a browser.

## 2. Run the checker

The checker, `kahlali-port-check`, reads your source and lists what does not carry over to Android.
Run these commands, and the ones in the later sections, from the root of the porting kit: the folder you cloned.

```sh
./bin/kahlali-port-check examples/cpu-temp-dash/linux --lang en            # English Markdown report to stdout
./bin/kahlali-port-check examples/cpu-temp-dash/linux --lang en --md report.md --json report.json
```

Without `--lang en` the report is in Chinese.

The summary is **2 blockers and 8 changes**. A blocker is something that cannot work on Kahlali as it is. The full report is in
[`examples/cpu-temp-dash/port-check-linux.en.md`](../examples/cpu-temp-dash/port-check-linux.en.md).
The table below has one row per rule, so it has fewer rows than findings. FS-ABS-PATH is found in 3 places. NET-HARD-IP and NET-CLEARTEXT are two findings about the same URL, so they share a row.

| Rule | What it found | The Kahlali way |
|---|---|---|
| HW-GPIO (blocker) | `/sys/class/gpio/gpio17/value` | An Android app has no permission to open GPIO directly. The community edition has no GPIO interface either; it is partner work. The sample drops the LED and shows the report count on screen instead |
| PRIV-ROOT (blocker) | `os.geteuid() != 0` | An app is never root. Remove the check. How to do without root is explained below |
| FS-ABS-PATH | `/var/lib/...`, `/var/log/...` | Use `cel_port.app_dir()`, which is `getFilesDir()` on Android. For logs, just use `logging`; the output goes to logcat, the Android system log |
| FS-PROC-SYS | `/sys/class/thermal/...` | An app may not be allowed to read it, because SELinux, the access control in Android, can block it. Keep it as the first choice and fall back to the Android battery temperature broadcast. The battery temperature is a different measurement from the CPU temperature, so the sample says which one it shows: the page shows the source under the temperature (`sysfs thermal`, `android battery` or `unavailable`), and each report carries it in a `source` field. If neither works, show "unavailable" |
| NET-HARD-IP / NET-CLEARTEXT | `http://192.168.10.50:9000` | Make it a setting that can be changed on the web page and is stored in the app's private directory. Plain HTTP is not encrypted, so use HTTPS if you can. `cleartext_hosts` is only needed for plain HTTP from the WebView or Java. Connections made by Python are not limited by it |
| NET-PRIV-PORT | `PORT = 80` | Use 8000 and listen on 127.0.0.1 only. The app's own WebView, a browser view inside the app, shows the page |
| SYS-SYSTEMD-UNIT | `cpu-temp-dash.service` | Not needed any more. Once the app is uploaded and locked on Kahlali, CelShell starts it at boot and brings it back after a kill or crash. CelShell is the Kahlali component that supervises your app. It also handles back-off and cool-down: it waits longer between restarts, and pauses after too many crashes in a row |

The exit code is 1 when there are blockers, so you can put the checker in CI. `--fail-on change` is stricter, and `--fail-on never` only
writes the report. If a line is known to be fine, for example a fallback that only runs on Linux, add the comment
`# kahlali-port-check: ignore` to that line.

## 3. Change the program

The changed version is [`kahlali/src/cputemp_dash/__init__.py`](../examples/cpu-temp-dash/kahlali/src/cputemp_dash/__init__.py).
Every change needed for porting is marked `PORT:`. The parts that only show what Kahlali does when the app comes back are
marked `KAHLALI:`. The page itself is in `page.py`, and the saved starts and crashes are in `history.py`.
To see all the differences, run `diff -u examples/cpu-temp-dash/linux/cputemp.py examples/cpu-temp-dash/kahlali/src/cputemp_dash/__init__.py`.

After the port, three things behave differently from the Linux original:

- No LED blinks. The page shows the report count instead.
- The web page listens on 127.0.0.1:8000 only. Only the app's own screen shows it; other computers on the network cannot open it.
- The report URL is a setting. By default it is empty, which means no reports are sent until you fill it in on the page.

The main points:

1. **`import cel_port`.** This module comes with the template and uses the standard library only. It has `app_dir()`, `cache_dir()`, `is_android()`,
   `celshell()`, `battery_temp_c()`, `alive()`, `restart_info()` and `last_exit_info()`. It works on Linux too, where `app_dir()` uses `$CEL_APP_DIR` or the fallback you pass.
   So **the same code runs on both**.
2. **The entry point is a function.** Here it is `cputemp_dash:main`, and it keeps running (`serve_forever()`). It plays the role of
   the unit's `ExecStart`.
3. **Calling Kahlali.** `cel_port.celshell().status_summary()` calls `GET http://127.0.0.1:8080/api/v1/status/summary`.
   It needs no sign-in, is coarse-grained and contains nothing sensitive. For details such as CPU or temperature, use `GET /api/v1/status`.
   That one needs a sign-in. Create a `user`-role account for the app, and keep its password in a file in the app's private
   directory, not in the code.
4. **The "simulate crash" button.** `POST /crash` makes the entry point raise an exception that nobody catches. `on_exit = "crash"`
   in `cel-app.toml` turns that into a real app crash, which Android records as `REASON_CRASH`. So you can watch Kahlali heal it.
   Before crashing, it saves the number and time of the crash, so the page can show them after the restart.
5. **Knowing that Kahlali brought you back.** When Kahlali starts the managed app, it puts two values in the intent, the message Android uses to start an app.
   `cel.restart_reason` is `relaunch` when the app was brought back, and `start` for the first start since the Kahlali supervisor came up, or since this became the managed app.
   `cel.restart_count` counts crashes in a row, and goes back to 0 after the app has stayed up for a while.
   The template hands them to Python: `cel_port.restart_info()` returns `{"reason": "relaunch", "count": 1, "at": ...}`. It returns `None`
   on Linux, when the app was opened by hand, or when it is not on Kahlali. `cel_port.last_exit_info()` answers a different question. `restart_info()` says why Kahlali started the app this time.
   `last_exit_info()` says how the app's previous process ended, as recorded by standard Android (`ApplicationExitInfo`), which every Android device has.
6. **Saying "still alive".** `report_loop()` calls `cel_port.alive()` every round and after every step that may take long.
   Long waits are cut into pieces (`wait()`). Kahlali sees a program that crashes or ends, but **not one that is stuck**.
   So once `alive()` has been called, the watchdog in the APK crashes the program if no further call comes for `alive_timeout_s` seconds,
   and Kahlali brings it back. The web page is checked separately (`ui_watchdog_s`). On Linux, `alive()` does nothing. Details
   and limits are in [Stuck programs: liveness checks](details.md#stuck-programs-liveness-checks).

Run the checker again after the changes:

```sh
./bin/kahlali-port-check examples/cpu-temp-dash/kahlali --lang en     # 0 blockers, 0 changes (exit code 0)
```

Check that it still runs on Linux:

```sh
cd examples/cpu-temp-dash/kahlali
CEL_APP_DIR=/tmp/ctd PYTHONPATH=src:../../../template/python-chaquopy/runtime python3 -m cputemp_dash
# open http://127.0.0.1:8000/
```

## 4. Write `cel-app.toml`

This file replaces the systemd unit. It tells the packager what the app is called and where it starts:

```toml
[app]
id = "com.coreedgelab.example.cputempdash"   # Android package name; do not change it after release
name = "CPU Temp Dash"
version_name = "1.0"
version_code = 1                             # add 1 on every update (not enforced: the same number is accepted again)

[python]
version = "3.10"                             # the packager's Python; Android builds of numpy/opencv are most complete for 3.10
source = "src"
entry = "cputemp_dash:main"
requirements = "requirements.txt"

[android]
abis = ["arm64-v8a", "x86_64"]               # arm64 = arm64 devices and hosts; x86_64 = Android emulator
ui_port = 8000                               # the screen = a WebView on http://127.0.0.1:8000/; 0 = no screen
on_exit = "crash"                            # entry point returns or raises → the process crashes → Kahlali brings it back (like Restart=always); "stop" = stays stopped
alive_timeout_s = 120                        # after the first cel_port.alive(): no call for this long → crash and restart; longer than the slowest step; 0 = off
ui_watchdog_s = 60                           # after the page answered once: no answer for this long → crash and restart; default 0 = off
cleartext_hosts = []                         # plain-HTTP hosts for the WebView / Java HTTP; connections made by Python are not limited by it
```

In `abis`, `x86_64` also covers the Kahlali container on an x86_64 PC, whose Android is x86_64.
`version_code` should go up by 1 on every update. Kahlali does not check this: an APK with the same number installs too.
`on_exit = "stop"` is not the same as a deliberate stop of the managed app. It only stops the Python program inside the app. The app does not crash, so Kahlali has nothing to bring back; the screen says the program has stopped, and opening the screen again runs it again. A deliberate stop is a command from an administrator, in the console or with `POST /api/v1/managed/stop`. It stops the whole app, and the app stays stopped across restarts until it is resumed.

A new project can start from a blank starter: `./kahlali-build --init myapp`. It creates `myapp/cel-app.toml` and `src/myapp/`.

## 5. Package

If you are still in `examples/cpu-temp-dash/kahlali` from section 3, go back to the root of the porting kit first (`cd ../../..`).

```sh
# First time: Google's sdkmanager shows each Android SDK license; you read and answer them yourself (interactive; the tool never accepts for you)
./kahlali-build --accept-android-sdk-licenses examples/cpu-temp-dash/kahlali
# After that
./kahlali-build examples/cpu-temp-dash/kahlali
```

What it does:
1. The first time, it builds the packaging image `kahlali-port-builder:0.1`. The image has Ubuntu 22.04, OpenJDK 17, Python 3.10 and
   Gradle, and Gradle is checked against its SHA-256 after download. After a kit update, it rebuilds the image by itself.
2. The first time, it downloads the Android command-line tools from `dl.google.com` and checks them against SHA-256. Then it installs
   platform 36, build-tools 36.0.0 and platform-tools into the Docker volume `kahlali-port-cache`. **We do not redistribute
   the SDK.** You accept the licenses yourself, interactively. Whenever new terms or new
   components come up, it stops again and asks you.
3. It generates a Gradle project from the template `template/python-chaquopy/` and puts `src/` and `cel_port` in it. Then
   Chaquopy, the tool that lets an Android app run Python, packs CPython 3.10 and the pip packages into the APK.
4. It writes `dist/<package>-<version>-debug.apk` and prints its SHA-256.

The debug signing key is kept in the project's `.kahlali-build/debug.keystore`. **Keep it**, so that later APKs can be installed
over the old one. Kahlali refuses updates with a different signature.
For release builds, use your own key: `./kahlali-build --release --keystore keys/release.jks --key-alias app --store-pass-file keys/pass.txt <project>`.
The paths are relative to the project directory, and the password is read from a file.

We measured this on an x86_64 host with 16 cores, on 2026-11-12. The first time took about 1 min 35 s: about 50 s to build the image, plus
45 s to download the SDK, the Gradle dependencies and Chaquopy Python and to package. After that it took about 10 s. The APK is
19.6 MB (arm64-v8a + x86_64). Packaging again with the same debug key gives a byte-identical APK.

## 6. Upload in the Kahlali console and lock

In the console, go to Apps > Managed app > upload APK > Lock. Once it is locked, this app is the managed app and the screen stays on it.

You can do the same thing over REST, with an admin token:

```sh
H=http://127.0.0.1:8080        # container edition: docker -p 127.0.0.1:8080:8080, or adb forward tcp:8080 tcp:8080
# the password goes to curl on stdin (not as an argument, which `ps` shows to every user)
T=$(python3 -c 'import json,sys;print(json.dumps({"user":"admin","pass":open(sys.argv[1]).read().rstrip("\n")}))' ~/.kahlali-admin-pass |
    curl -s -H 'Content-Type: application/json' --data-binary @- $H/api/v1/auth/login |
    python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
printf 'Authorization: Bearer %s\n' "$T" |      # the token too
curl -H @- -H 'Content-Type: application/vnd.android.package-archive' \
     --data-binary @examples/cpu-temp-dash/kahlali/dist/com.coreedgelab.example.cputempdash-1.0-debug.apk \
     "$H/api/v1/apps/install?then=lock&pkg=com.coreedgelab.example.cputempdash"
# → {"pkg":"com.coreedgelab.example.cputempdash","locked":true,"replaced":false,...}
```

`?then=lock` means: after installing, make it the managed app and lock. `&pkg=` is a safety check: the upload is refused if the package
name in the APK is different. For a new version, just upload again, with `version_code` plus 1 and the same key.
> This upload is a console endpoint. It is not in the customer contract; see the SDK's [REST guide](https://github.com/kahlali/kahlali-sdk/blob/main/docs/en/04-rest.md#other-console-endpoints).
> You can also do without it: `adb install` the APK, then pick it as the managed app in the console and press **Lock**. The container
> image is a user build, the Android build type made for shipping. On it, neither apps nor adb can get root, so `adb root` does not work. None of these steps need it.

## 7. Watch it heal

The sample's screen is in English. The simplest way is to press "Simulate crash" on the app's screen. The program crashes. When the screen is back:

- "Started at" shows a new time, and "Running for" counts from 0 again.
- "This start (from Kahlali)" reads *Kahlali brought this app back*, with `cel.restart_reason = relaunch`.
- "Last exit (standard Android, not Kahlali)" reads *the app crashed*.
- "Latest starts" shows how many seconds it took.

Kahlali answers crashes both when the app is locked and, by default, when it is unlocked.
For other ways the app can end, it depends on the lock state. While locked, the app is brought back whatever the reason it ended, except a deliberate stop.
While unlocked, Kahlali looks at the reason Android recorded for the end; see [chapter 1 of the SDK guide](https://github.com/kahlali/kahlali-sdk/blob/main/docs/en/01-concepts.md#the-managed-app).
So keep the app locked for the kill test; then the result does not depend on the recorded reason.
Killing another app needs root, and neither apps nor adb can get root on the container image. So run the kill from the **host** instead.
On the host, `docker exec` runs as root inside the container. The container is called `kahlali`, as in the container's [Quick start](https://github.com/kahlali/kahlali-container/blob/main/docs/details.md#quick-start):

```sh
docker exec kahlali pidof com.coreedgelab.example.cputempdash          # note the PID
docker exec kahlali kill -9 <PID>
sleep 5; docker exec kahlali pidof com.coreedgelab.example.cputempdash # a new PID: Kahlali has brought it back
adb logcat -s python.stdout python.stderr CelPort CelShell             # your print/logging output, plus the supervisor's log
```

After the app is brought back, the CelShell log has
`managed app … gone（crash）, relaunch #1 in 1500ms（window 1/20）`. When the entry point raises, the template lets the
process crash. CelShell answers the crash dialog and brings the app back.

The console's **Apps › Managed app** page shows whether the app is running and its supervision state.
**Tools › App kill log** lists every time it ended and why (`GET /api/v1/kills`). Too many crashes in a row
put it into cool-down. This is configurable, and it is the same idea as systemd's `StartLimitBurst`.

## 8. Common problems

| What you see | Cause and what to do |
|---|---|
| `cel-app.toml asks for 3.12` | The packaging image's Python is 3.10. It is the Chaquopy default, and the version where numpy, opencv and scipy all have Android builds. Another version needs another image: set `BASE_IMAGE` and `BUILD_PYTHON_VERSION` in `builder/versions.env` (for example `ubuntu:24.04` = 3.12) and run `kahlali-build` again, which rebuilds the image. Check native packages first with the checker's `--python 3.12`. See [Changing the Python version](details.md#changing-the-python-version) |
| pip fails on a C extension | Only native packages in the Chaquopy package index work as they are. The checker's "Python dependencies" table tells you which exist and in which versions |
| pip says `Could not find a version that satisfies the requirement`, but PyPI has it | A wheel is a ready-built Python package file (`.whl`). The packager's pip installs wheels only. A package that only publishes an sdist (source archive) cannot be installed, even if it is pure Python. The packages it depends on count too. Look for a `.whl` under "Download files" on PyPI, and use a version or a package that has one |
| The screen stays on "Starting..." or blank | While your server does not answer, the template shows "Starting..." and keeps trying `127.0.0.1:<ui_port>`. After 30 seconds it says so. If the page itself is blank, check `adb logcat -s python.stderr` to see whether your server started |
| Plain-HTTP host unreachable | From the WebView or Java: Android blocks cleartext by default. Add the host to `cleartext_hosts` and package again. From Python (`urllib`, ...): this setting does not apply. Check the network and the address |
| Internal HTTPS server (a company CA): `CERTIFICATE_VERIFY_FAILED` | The `ssl` module in Chaquopy uses the certifi CA list, [not the system CA store](https://chaquo.com/chaquopy/doc/current/android.html). So a CA installed on the device has no effect. Put the CA file in your package and load it with `ssl.create_default_context(cafile=...)` |
| `ValueError: signal only works in main thread of the main interpreter` | The entry point does not run on the Python main thread, so `signal.signal()` and `loop.add_signal_handler()` do not work. Remove them. Save your state as you go instead of at the end |
| Writing a file: `Permission denied` or `Read-only file system` | A relative path goes to the current directory, which is `/` in the APK. Build full paths from `cel_port.app_dir()` |
| The program is stuck and Kahlali did not bring it back | Nothing is checked unless the program calls `cel_port.alive()`. See [Stuck programs: liveness checks](details.md#stuck-programs-liveness-checks) |
| It is restarted again and again, and the log says `Python has not reported for ... s` | `alive_timeout_s` is shorter than some normal step, or that step really is stuck. Call `alive()` between the steps, or allow more time |
| It did not come back after `on_exit = "stop"` | That is what `"stop"` means: it ended and stays ended. The screen says `... has stopped`. Use `"crash"` to have it brought back |
| The screen says `Port 8000 is already used by another app on this device` | Another app on the device listens on the same port. The starter, this tutorial and the example all use 8000. Give each app its own `ui_port`, change the port your code listens on to match, then package and install again. Until then the app waits, and starts by itself once the port is free |
| A program without a screen as a background managed app | That works. Your entry point runs as soon as Kahlali binds `KeepAliveService`, so no screen is needed |
| Reading /dev, GPIO, serial ports | Android apps cannot open them directly. Serial ports, GPIO and I2C are not provided in the community edition; they are partner work |
| multiprocessing errors | Android has no `sem_open`. Use threading instead |

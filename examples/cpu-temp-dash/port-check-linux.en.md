# Kahlali porting report

- Scanned: `linux`
- Files: 2　Target Python: 3.10 (arm64_v8a)
- Native package list: https://chaquo.com/pypi-13.1/ (offline snapshot 2026-11-12)

## Summary

| Blocker (will not run as is) | Change needed | Info |
|---|---|---|
| 2 | 8 | 0 |

### [Blocker (will not run as is)] HW-GPIO — GPIO (sysfs / libgpiod / RPi.GPIO)

- Community edition: **Not provided - partner project**
- What to do: Apps cannot touch /sys/class/gpio or /dev/gpiochip*. GPIO is not available in the community edition - partner project.
- Where:
  - `cputemp.py:22` — `LED = "/sys/class/gpio/gpio17/value"              # status LED blinks on every report`

### [Blocker (will not run as is)] PRIV-ROOT — Assumes root (geteuid()==0, sudo, setuid, chown)

- Community edition: Covered (Kahlali)
- What to do: Apps never run as root and have no sudo/setuid. Do privileged work through the Kahlali API (network, time, reboot are managed by the console/REST); the community edition does not ship su.
- Where:
  - `cputemp.py:91` — `if os.geteuid() != 0:`

### [Change needed] FS-ABS-PATH — Hard-coded system paths (/etc, /var, /home, /opt, /tmp...)

- Community edition: Standard Android API
- What to do: Apps may only write their private directory. Use the template's `cel_port.app_dir()` / env `CEL_APP_DIR` (= Context.getFilesDir()); temp files go to `cel_port.cache_dir()`; read-only data ships inside the APK. On Linux the same code falls back to the original path.
- Where:
  - `cputemp.py:20` — `STATE_FILE = "/var/lib/cpu-temp-dash/state.json"`
  - `cputemp.py:21` — `LOG_FILE = "/var/log/cpu-temp-dash.log"`
  - `cputemp.py:92` — `sys.exit("must run as root (port 80, /var/log)")`

### [Change needed] FS-PROC-SYS — Reads/writes /proc or /sys (system info, tuning)

- Community edition: Covered (Kahlali)
- What to do: Android restricts /proc for apps (no other processes, /proc/stat etc. usually unreadable) and /sys (SELinux); writes never work. Use Android APIs or Kahlali `GET /api/v1/status` (CPU, temperature; needs login); `GET /api/v1/status/summary` gives a coarse status without login. /proc/self/* is fine.
- Where:
  - `cputemp.py:36` — `for p in glob.glob("/sys/class/thermal/thermal_zone*/temp"):`

### [Change needed] NET-CLEARTEXT — Plain http:// to a non-local host

- Community edition: Standard Android API
- What to do: Plain HTTP is not encrypted: use HTTPS if you can. Android (targetSdk >= 28) blocks plain HTTP from the WebView and Java by default; list the host in `cleartext_hosts` in `cel-app.toml` for those (127.0.0.1/localhost are already allowed). Connections that Python opens itself are not limited by it and are not blocked.
- Where:
  - `cputemp.py:19` — `REPORT_URL = "http://192.168.10.50:9000/report"   # collector on the plant network`

### [Change needed] NET-HARD-IP — Hard-coded IP address

- Community edition: Standard Android API
- What to do: Devices move between networks and customer sites. Read it from config (the template's `cel-app.toml` or a settings file in the app's private dir). For plain HTTP from the WebView or Java, list the host in `cleartext_hosts` in `cel-app.toml`; connections made by Python are not limited by it.
- Where:
  - `cputemp.py:19` — `REPORT_URL = "http://192.168.10.50:9000/report"   # collector on the plant network`

### [Change needed] NET-PRIV-PORT — Binds a port below 1024

- Community edition: Standard Android API
- What to do: Apps cannot bind ports below 1024. Move to a high port (template default 8000); expose it from the container with `docker -p` on the host. The Kahlali console itself uses 8080.
- Where:
  - `cputemp.py:23` — `PORT = 80`

### [Change needed] SYS-SYSTEMD-UNIT — systemd unit (start at boot, Restart=)

- Community edition: Covered (Kahlali)
- What to do: Android apps cannot keep themselves running. Upload the APK in the Kahlali console and lock it: it becomes the **managed app** - started at boot, brought back after kill/crash/ANR, with back-off and cool-down from Kahlali's parameter table (console: Managed app > Supervision). Map ExecStart to the template's foreground service `entry`; several services become threads or foreground services inside one APK.
- Where:
  - `cpu-temp-dash.service:1` — `[Unit]`

Next: package with the template as in docs/tutorial-python.md; fix blockers first.

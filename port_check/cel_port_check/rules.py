# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Rules: Linux habits that need a change on Kahlali (Android app).

Each rule has a Chinese and English text. `community` says whether the Kahlali
community edition (container, v0.1) offers a replacement:
  "yes"     - community edition has a replacement (described in advice)
  "android" - standard Android API, no Kahlali feature needed
  "no"      - community edition does not provide it; partner project (full edition)
"""
import re
from dataclasses import dataclass, field

BLOCKER, CHANGE, INFO = "blocker", "change", "info"
SEVERITY_ORDER = {BLOCKER: 0, CHANGE: 1, INFO: 2}

CODE_EXT = {".py", ".pyw", ".sh", ".bash", ".c", ".h", ".cc", ".cpp", ".hpp", ".js", ".mjs", ".ts", ".go", ".rs"}
CONF_EXT = {".conf", ".cfg", ".ini", ".toml", ".yaml", ".yml", ".json", ".env", ".service", ".timer", ".socket",
            ".txt", ".md"}


@dataclass
class Rule:
    id: str
    category: str
    severity: str
    title_zh: str
    title_en: str
    advice_zh: str
    advice_en: str
    community: str
    patterns: list = field(default_factory=list)      # regexes; a hit on any = finding
    exts: set = None                                  # None = code + conf files
    check: object = None                              # optional fn(match, line) -> bool (False = drop)
    once_per_file: bool = False                       # report only the first hit in a file

    def compiled(self):
        if not hasattr(self, "_re"):
            self._re = [re.compile(p) for p in self.patterns]
        return self._re


def _port_lt_1024(m, line):
    try:
        v = int(m.group("port"))
    except (IndexError, ValueError, TypeError):
        return False
    return 0 < v < 1024


def _ipv4_ok(m, line):
    ip = m.group("ip")
    parts = ip.split(".")
    if any(int(p) > 255 for p in parts):
        return False
    if ip.startswith(("127.", "0.", "255.")) or ip == "0.0.0.0":
        return False
    low = line.lower()
    if "version" in low or "__version__" in low:
        return False
    return True


def _http_not_local(m, line):
    host = m.group("host").lower()
    return not (host.startswith(("127.", "localhost", "0.0.0.0", "[::1]")) or host in ("example.com", "example.org"))


SERIAL = Rule(
    "HW-SERIAL", "serial", BLOCKER,
    "直接開序列埠 /dev/tty*", "Opens a serial port under /dev/tty*",
    "Android 應用程式不能直接開 /dev。序列埠在 community 版不提供，屬合作案。"
    "USB 轉序列可評估 Android USB host API（容器是否把 USB 裝置傳進去待驗）。",
    "Android apps cannot open /dev directly. Serial ports are "
    "not available in the community edition - partner project. For USB-serial adapters, the Android "
    "USB host API is an option (USB pass-through into the container is not yet verified).",
    "no",
    [r"/dev/tty(S|USB|ACM|AMA|HS|MSM)\w*", r"\bserial\.Serial\s*\(", r"\bimport\s+serial\b", r"\bfrom\s+serial\b"])

GPIO = Rule(
    "HW-GPIO", "gpio", BLOCKER,
    "GPIO（sysfs／libgpiod／RPi.GPIO）", "GPIO (sysfs / libgpiod / RPi.GPIO)",
    "應用程式不能碰 /sys/class/gpio 或 /dev/gpiochip*。GPIO 在 community 版不提供，"
    "屬合作案。",
    "Apps cannot touch /sys/class/gpio or /dev/gpiochip*. GPIO is not "
    "available in the community edition - partner project.",
    "no",
    [r"/sys/class/gpio", r"/dev/gpiochip\d*", r"\bimport\s+(RPi\.GPIO|gpiozero|gpiod|lgpio|Jetson\.GPIO|digitalio)\b",
     r"\bfrom\s+(RPi|gpiozero|gpiod|lgpio|Jetson)\b"])

I2C_SPI = Rule(
    "HW-I2C-SPI", "i2c-spi", BLOCKER,
    "I2C／SPI（/dev/i2c-*、/dev/spidev*、smbus）", "I2C / SPI (/dev/i2c-*, /dev/spidev*, smbus)",
    "應用程式不能直接開這些節點。I2C／SPI 在 community 版不提供，屬合作案。",
    "Apps cannot open these nodes. I2C/SPI is not available "
    "in the community edition - partner project.",
    "no",
    [r"/dev/i2c-\d+", r"/dev/spidev[\d.]*", r"\bimport\s+(smbus2?|spidev)\b", r"\bfrom\s+(smbus2?|spidev)\b"])

V4L2 = Rule(
    "HW-V4L2", "camera", BLOCKER,
    "V4L2 相機（/dev/video*、VideoCapture(數字)）", "V4L2 camera (/dev/video*, VideoCapture(<index>))",
    "應用程式不能開 /dev/video*。改用 Android Camera2（Kahlali 有外接 UVC 相機 HAL，YUYV 相機會出現在 Camera2）；"
    "Python 可經 Chaquopy 呼叫 Camera2，或由 Java/Kotlin 取影像再交給 Python（OpenCV 用 Chaquopy 提供的版本）。",
    "Apps cannot open /dev/video*. Use Android Camera2 (Kahlali ships an external UVC camera HAL, so YUYV webcams "
    "show up in Camera2). From Python, call Camera2 through Chaquopy, or grab frames in Java/Kotlin and hand them "
    "to Python (use the OpenCV build Chaquopy provides).",
    "android",
    [r"/dev/video\d*", r"VideoCapture\s*\(\s*\d+", r"\bVIDIOC_\w+", r"\bimport\s+(v4l2|picamera2?)\b",
     r"\bfrom\s+(v4l2|picamera2?)\b"])

DEV_OTHER = Rule(
    "DEV-NODE", "device-node", BLOCKER,
    "其他 /dev 節點", "Other /dev nodes",
    "Android 應用程式不能直接開 /dev（SELinux）。查有沒有對應的 Android API（輸入→InputManager、音訊→AudioRecord／AAudio、"
    "USB→USB host API）；需要 Kahlali 代開的周邊屬合作案。`/dev/null`、`/dev/urandom` 可以用。",
    "Android apps cannot open /dev nodes (SELinux). Look for the Android API (input -> InputManager, audio -> "
    "AudioRecord/AAudio, USB -> USB host API); peripherals Kahlali must open for you are a partner project. "
    "`/dev/null` and `/dev/urandom` are fine.",
    "android",
    [r"/dev/(?!null\b|zero\b|urandom\b|random\b|tty(S|USB|ACM|AMA|HS|MSM)|i2c-|spidev|video|gpiochip|shm\b|stdin|stdout|stderr|fd/)[A-Za-z][\w./-]*"])

SYSTEMD_UNIT = Rule(
    "SYS-SYSTEMD-UNIT", "service", CHANGE,
    "systemd unit（開機自啟、Restart=）", "systemd unit (start at boot, Restart=)",
    "Android 應用程式不能自己常駐。上傳 APK 到 Kahlali 主控台「一鍵鎖定」，它就成為**受管應用程式**：開機拉起、被殺／崩潰／ANR "
    "自動拉回、退避與冷卻依 Kahlali 參數表（主控台「受管應用程式 › 監督」）。unit 裡的 ExecStart 改成範本前景服務的 "
    "`entry`；多個 service 做成同一支 APK 的執行緒或前景服務。",
    "Android apps cannot keep themselves running. Upload the APK in the Kahlali console and lock it: it becomes "
    "the **managed app** - started at boot, brought back after kill/crash/ANR, with back-off and cool-down from "
    "Kahlali's parameter table (console: Managed app > Supervision). Map ExecStart to the template's foreground "
    "service `entry`; several services become threads or foreground services inside one APK.",
    "yes",
    [r"^\s*\[(Unit|Service|Install|Timer)\]\s*$", r"^\s*(ExecStart|Restart|WantedBy)\s*="],
    exts={".service", ".timer", ".socket"}, once_per_file=True)

SYSTEMCTL = Rule(
    "SYS-SYSTEMCTL", "service", CHANGE,
    "呼叫 systemctl／journalctl／sd_notify", "Calls systemctl / journalctl / sd_notify",
    "沒有 systemd。自我重啟交給 CelShell（受管應用程式）；log 用 stdout／logging（範本會轉進 logcat，tag python.stdout）；"
    "`sd_notify` 的 WATCHDOG=1 改用 `cel_port.alive()`（`cel-app.toml` 的 `alive_timeout_s`；沒呼叫就不檢查）。",
    "There is no systemd. Restarts are CelShell's job (managed app); for logs just print/log (the template routes "
    "stdout to logcat, tag python.stdout). Replace the `sd_notify` WATCHDOG=1 heartbeat with `cel_port.alive()` "
    "(`alive_timeout_s` in `cel-app.toml`; a program that never calls it is not checked).",
    "yes",
    [r"\b(systemctl|journalctl)\b", r"\bsd_notify\b", r"NOTIFY_SOCKET", r"\bfrom\s+systemd\b", r"\bimport\s+(systemd|sdnotify)\b"])

CRON = Rule(
    "SYS-CRON", "scheduling", CHANGE,
    "cron／crontab", "cron / crontab",
    "沒有 cron。受管應用程式一直在跑（standby 已豁免、Doze 由 Kahlali 關閉），程式內用計時器／執行緒排程即可；"
    "要在應用程式沒跑時排程才用 WorkManager／AlarmManager。",
    "There is no cron. The managed app is always running (exempt from standby, Doze is turned off by Kahlali), "
    "so schedule inside the program (timer/thread). Use WorkManager/AlarmManager only for work while the app is "
    "not running.",
    "yes",
    [r"\bcrontab\b", r"/etc/cron", r"^\s*[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s+/\S+"])

ABS_PATH = Rule(
    "FS-ABS-PATH", "filesystem", CHANGE,
    "寫死的系統絕對路徑（/etc、/var、/home、/opt、/tmp…）", "Hard-coded system paths (/etc, /var, /home, /opt, /tmp...)",
    "應用程式只能寫自己的私有目錄。用範本的 `cel_port.app_dir()`／環境變數 `CEL_APP_DIR`（＝Context.getFilesDir()），"
    "暫存用 `cel_port.cache_dir()`；唯讀資料放進 APK（Python 原始碼目錄一起打包）。在 Linux 上同一支程式 fallback 回原路徑。",
    "Apps may only write their private directory. Use the template's `cel_port.app_dir()` / env `CEL_APP_DIR` "
    "(= Context.getFilesDir()); temp files go to `cel_port.cache_dir()`; read-only data ships inside the APK. "
    "On Linux the same code falls back to the original path.",
    "android",
    [r"""(?<![\w.~])['"]?/(etc|var|home|opt|srv|root|mnt|media|usr/local|tmp|run)/[\w.\-/{}%]*"""],
    exts=CODE_EXT | {".conf", ".cfg", ".ini", ".toml", ".yaml", ".yml", ".json", ".env"})

PROC_SYS_WRITE = Rule(
    "FS-PROC-SYS", "filesystem", CHANGE,
    "讀寫 /proc、/sys（系統資訊、調參）", "Reads/writes /proc or /sys (system info, tuning)",
    "Android 對應用程式限制 /proc（看不到別的行程、/proc/stat 等多半讀不到）與 /sys（SELinux）。寫入一律不行。"
    "系統資訊改用 Android API 或 Kahlali `GET /api/v1/status`（CPU、溫度，需登入）；免登入的 `GET /api/v1/status/summary` "
    "給粗粒度狀態。讀 /proc/self/* 沒問題。",
    "Android restricts /proc for apps (no other processes, /proc/stat etc. usually unreadable) and /sys (SELinux); "
    "writes never work. Use Android APIs or Kahlali `GET /api/v1/status` (CPU, temperature; needs login); "
    "`GET /api/v1/status/summary` gives a coarse status without login. /proc/self/* is fine.",
    "yes",
    [r"/proc/(?!self\b)(?!\{)[a-z][\w/]*", r"/sys/(?!class/gpio)[a-z][\w/]*"])

ROOT = Rule(
    "PRIV-ROOT", "privilege", BLOCKER,
    "假設是 root（geteuid()==0、sudo、setuid、chown）", "Assumes root (geteuid()==0, sudo, setuid, chown)",
    "應用程式沒有 root，也沒有 sudo／setuid。需要特權的事改呼叫 Kahlali API（網路、時間、重開機等由主控台／REST 管理）；"
    "community 不提供 su。",
    "Apps never run as root and have no sudo/setuid. Do privileged work through the Kahlali API (network, time, "
    "reboot are managed by the console/REST); the community edition does not ship su.",
    "yes",
    [r"\bgete?uid\(\)\s*(==|!=)\s*0", r"\bsudo\b", r"\bos\.set(e|re)?uid\b", r"\bsetuid\s*\(", r"\bos\.chown\b",
     r"\bchmod\s+[0-7]?[4-7][0-7]{3}\b", r"\bos\.chroot\b"])

PRIV_PORT = Rule(
    "NET-PRIV-PORT", "network", CHANGE,
    "綁定 1024 以下的埠", "Binds a port below 1024",
    "一般應用程式不能綁 < 1024。改高埠（範本預設 8000）；容器對外要開時由主機 `docker -p` 對映，主控台本身在 8080。",
    "Apps cannot bind ports below 1024. Move to a high port (template default 8000); expose it from the container "
    "with `docker -p` on the host. The Kahlali console itself uses 8080.",
    "android",
    [r"\b(?:PORT|port|listen_port|http_port)\s*[=:]\s*(?P<port>\d{1,5})\b",
     r"\.bind\(\s*\(\s*['\"][^'\"]*['\"]\s*,\s*(?P<port>\d{1,5})\s*\)",
     r"--port[= ](?P<port>\d{1,5})\b",
     r"['\"](?:0\.0\.0\.0|\*|localhost|)?:(?P<port>\d{1,5})['\"]",
     r"^\s*listen\s+(?P<port>\d{1,5})\b"],
    check=_port_lt_1024)

HARD_IP = Rule(
    "NET-HARD-IP", "network", CHANGE,
    "寫死的 IP 位址", "Hard-coded IP address",
    "裝置會搬到不同網路／客戶現場。改成設定檔或環境變數（範本的 `cel-app.toml` 或應用程式私有目錄裡的設定檔）；"
    "由 WebView 或 Java 連明文 HTTP 時要在 `cel-app.toml` 的 `cleartext_hosts` 列出主機；Python 自己連不受它限制。",
    "Devices move between networks and customer sites. Read it from config (the template's `cel-app.toml` or a "
    "settings file in the app's private dir). For plain HTTP from the WebView or Java, list the host in "
    "`cleartext_hosts` in `cel-app.toml`; connections made by Python are not limited by it.",
    "android",
    [r"(?<![\w.])(?P<ip>(?:\d{1,3}\.){3}\d{1,3})(?![\w.])"],
    check=_ipv4_ok)

CLEARTEXT = Rule(
    "NET-CLEARTEXT", "network", CHANGE,
    "明文 http:// 連到非本機", "Plain http:// to a non-local host",
    "明文 HTTP 沒有加密，能用 HTTPS 就用。Android（targetSdk ≥ 28）預設擋 WebView 與 Java 的明文 HTTP，要連就把主機列進 `cel-app.toml` 的 `cleartext_hosts`"
    "（127.0.0.1／localhost 已放行）；Python 自己開的連線不受它限制，不會被擋。",
    "Plain HTTP is not encrypted: use HTTPS if you can. Android (targetSdk >= 28) blocks plain HTTP from the WebView and Java "
    "by default; list the host in `cleartext_hosts` in `cel-app.toml` for those (127.0.0.1/localhost are already allowed). "
    "Connections that Python opens itself are not limited by it and are not blocked.",
    "android",
    [r"\bhttp://(?P<host>\[?[\w.\-:]+\]?)"],
    check=_http_not_local)

SYS_TOOLS = Rule(
    "EXEC-SYSTOOL", "exec", BLOCKER,
    "呼叫系統工具（ip、ifconfig、nmcli、iptables、reboot、mount…）", "Runs system tools (ip, ifconfig, nmcli, iptables, reboot, mount...)",
    "應用程式裡沒有這些工具或沒有權限。網路設定在容器版由主機管（裝置內唯讀，可用 ConnectivityManager 或 Kahlali ICelNetwork 讀）；"
    "重開機、時間、網路寫入走 Kahlali 主控台／REST（admin）。",
    "These tools are missing or not permitted inside an app. In the container edition the host owns networking "
    "(read it with ConnectivityManager or Kahlali ICelNetwork); reboot, time and network changes go through the "
    "Kahlali console/REST (admin).",
    "yes",
    [r"""(?:subprocess\.\w+|os\.system|os\.popen|Popen|check_output|check_call)\s*\(\s*\[?\s*['"](?:sudo\s+)?(ip|ifconfig|iwconfig|nmcli|iptables|nft|route|reboot|shutdown|poweroff|mount|umount|modprobe|insmod|rmmod|hwclock|timedatectl|hostnamectl|apt|apt-get|dpkg|udevadm|dmesg|lsusb|wpa_cli|systemctl)\b"""])

EXEC_BIN = Rule(
    "EXEC-BINARY", "exec", CHANGE,
    "執行自帶的可執行檔", "Executes a bundled binary",
    "現代 Android 只允許從 APK 的 nativeLibraryDir 執行檔案（W^X：filesDir／/tmp 不能 exec）。可執行檔要用 NDK 重編（bionic），"
    "改名 `lib<名>.so` 放 jniLibs/<abi>/；daemon runner 範本排在 v0.2。",
    "Modern Android only lets apps execute files from the APK's nativeLibraryDir (W^X: filesDir and /tmp are not "
    "executable). Rebuild the binary with the NDK (bionic), rename it `lib<name>.so` under jniLibs/<abi>/; a "
    "daemon-runner template is planned for v0.2.",
    "android",
    [r"""(?:subprocess\.\w+|os\.exec\w*|Popen)\s*\(\s*\[?\s*['"]\.{0,2}/(?!usr/bin/env)[\w./-]+['"]"""])

DBUS = Rule(
    "IPC-DBUS", "ipc", BLOCKER,
    "D-Bus／NetworkManager／BlueZ／GLib", "D-Bus / NetworkManager / BlueZ / GLib",
    "Android 沒有 D-Bus。網路→ConnectivityManager（容器版網路歸主機）、藍牙→Android Bluetooth API、"
    "通知／裝置事件→Android 廣播。",
    "Android has no D-Bus. Network -> ConnectivityManager (the host owns networking in the container edition), "
    "Bluetooth -> Android Bluetooth API, device events -> Android broadcasts.",
    "android",
    [r"\bimport\s+(dbus|pydbus|dbus_next|NetworkManager|bluepy|bluetooth|pyudev)\b",
     r"\bfrom\s+(dbus|pydbus|dbus_next|gi\.repository|pyudev|bluepy)\b", r"\bgi\.repository\b",
     r"org\.freedesktop\.\w+", r"org\.bluez"])

GUI = Rule(
    "UI-DESKTOP", "ui", BLOCKER,
    "桌面 GUI（Tk、Qt、GTK、pygame、X11／Wayland）", "Desktop GUI (Tk, Qt, GTK, pygame, X11/Wayland)",
    "沒有 X11／Wayland。最省改法：把畫面做成網頁（Flask 或 http.server），範本的 WebView 直接顯示 "
    "`http://127.0.0.1:<ui_port>/`；或改 Toga（BeeWare）／Kivy。Qt 線（androiddeployqt）排在 v0.2。",
    "There is no X11/Wayland. Least-change path: serve the UI as a web page (Flask or http.server) and let the "
    "template's WebView show `http://127.0.0.1:<ui_port>/`; or move to Toga (BeeWare)/Kivy. The Qt route "
    "(androiddeployqt) is planned for v0.2.",
    "android",
    [r"\bimport\s+(tkinter|Tkinter|PyQt[456]|PySide[26]?|pygame|wx|gi)\b",
     r"\bfrom\s+(tkinter|PyQt[456]|PySide[26]?|pygame|wx)\b", r"\bDISPLAY\b", r"\bWAYLAND_DISPLAY\b", r"\bXlib\b"])

NATIVE_LIBC = Rule(
    "NATIVE-GLIBC", "native", CHANGE,
    "直接載入 glibc／Linux 原生函式庫", "Loads glibc / Linux native libraries directly",
    "Android 是 bionic 不是 glibc，`libc.so.6`、`/usr/lib/...so` 都不存在。ctypes 改 `ctypes.CDLL(None)` 或 `libc.so`；"
    "自己的 C 程式用 NDK 重編。",
    "Android uses bionic, not glibc: `libc.so.6` and `/usr/lib/...so` do not exist. Use `ctypes.CDLL(None)` or "
    "`libc.so`; rebuild your own C code with the NDK.",
    "android",
    [r"""CDLL\(\s*['"][^'"]*\.so\.\d""", r"""CDLL\(\s*['"]/(usr|lib)""", r"\bgnu_get_libc_version\b"])

FORK = Rule(
    "PROC-FORK", "process", CHANGE,
    "fork／daemon 化／multiprocessing", "fork / daemonize / multiprocessing",
    "應用程式不要 daemon 化（CelShell 依行程判斷存活，fork 出去的子行程不受監督）。multiprocessing 在 Android 上"
    "部分功能不能用（沒有 sem_open → Queue／Lock 失敗）；改用 threading 或 concurrent.futures.ThreadPoolExecutor。",
    "Do not daemonize (CelShell watches the app process; forked children are not supervised). Parts of "
    "multiprocessing do not work on Android (no sem_open -> Queue/Lock fail); use threading or "
    "concurrent.futures.ThreadPoolExecutor.",
    "android",
    [r"\bos\.fork\(", r"\bos\.setsid\(", r"\bimport\s+(daemon|multiprocessing)\b", r"\bfrom\s+(daemon|multiprocessing)\b",
     r"\bdaemonize\b"])

ENV_USER = Rule(
    "ENV-USER", "environment", INFO,
    "依賴 HOME／USER 等登入環境", "Relies on HOME / USER login environment",
    "應用程式行程沒有登入 shell 的環境變數；`HOME` 可能不存在或不可寫。用 `cel_port.app_dir()`。",
    "The app process has no login-shell environment; `HOME` may be unset or read-only. Use `cel_port.app_dir()`.",
    "android",
    [r"""(?:environ|getenv)\s*(?:\[|\.get\(|\()\s*['"](HOME|USER|LOGNAME|XDG_\w+)['"]""", r"expanduser\("])

ALL_RULES = [SERIAL, GPIO, I2C_SPI, V4L2, DEV_OTHER, SYSTEMD_UNIT, SYSTEMCTL, CRON, ABS_PATH, PROC_SYS_WRITE, ROOT,
             PRIV_PORT, HARD_IP, CLEARTEXT, SYS_TOOLS, EXEC_BIN, DBUS, GUI, NATIVE_LIBC, FORK, ENV_USER]

# Python packages that are Linux/hardware specific (by normalized name) -> rule id it maps to.
LINUX_ONLY_PACKAGES = {
    "rpi-gpio": "HW-GPIO", "gpiozero": "HW-GPIO", "lgpio": "HW-GPIO", "gpiod": "HW-GPIO", "jetson-gpio": "HW-GPIO",
    "adafruit-blinka": "HW-GPIO", "rpi-lgpio": "HW-GPIO",
    "smbus": "HW-I2C-SPI", "smbus2": "HW-I2C-SPI", "spidev": "HW-I2C-SPI",
    "pyserial": "HW-SERIAL",
    "picamera": "HW-V4L2", "picamera2": "HW-V4L2", "v4l2-python3": "HW-V4L2", "v4l2py": "HW-V4L2",
    "dbus-python": "IPC-DBUS", "pydbus": "IPC-DBUS", "dbus-next": "IPC-DBUS", "pygobject": "IPC-DBUS",
    "python-networkmanager": "IPC-DBUS", "bluepy": "IPC-DBUS", "pybluez": "IPC-DBUS", "pyudev": "IPC-DBUS",
    "systemd-python": "SYS-SYSTEMCTL", "sdnotify": "SYS-SYSTEMCTL", "cysystemd": "SYS-SYSTEMCTL",
    "python-daemon": "PROC-FORK",
    "evdev": "DEV-NODE", "python-uinput": "DEV-NODE",
    "pyqt5": "UI-DESKTOP", "pyqt6": "UI-DESKTOP", "pyside2": "UI-DESKTOP", "pyside6": "UI-DESKTOP",
    "pygame": "UI-DESKTOP", "wxpython": "UI-DESKTOP", "python-xlib": "UI-DESKTOP",
}

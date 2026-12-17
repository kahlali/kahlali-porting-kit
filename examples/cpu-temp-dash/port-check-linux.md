# Kahlali 移植檢查報告

- 掃描目錄: `linux`
- 檔案數: 2　目標 Python: 3.10 (arm64_v8a)
- 原生套件清單：https://chaquo.com/pypi-13.1/（離線快照 2026-11-12）

## 摘要

| 阻擋（不改不能跑） | 要改 | 提示 |
|---|---|---|
| 2 | 8 | 0 |

### [阻擋（不改不能跑）] HW-GPIO — GPIO（sysfs／libgpiod／RPi.GPIO）

- community 版: **不提供，屬合作案**
- 做法: 應用程式不能碰 /sys/class/gpio 或 /dev/gpiochip*。GPIO 在 community 版不提供，屬合作案。
- 位置:
  - `cputemp.py:22` — `LED = "/sys/class/gpio/gpio17/value"              # status LED blinks on every report`

### [阻擋（不改不能跑）] PRIV-ROOT — 假設是 root（geteuid()==0、sudo、setuid、chown）

- community 版: 有對應（Kahlali）
- 做法: 應用程式沒有 root，也沒有 sudo／setuid。需要特權的事改呼叫 Kahlali API（網路、時間、重開機等由主控台／REST 管理）；community 不提供 su。
- 位置:
  - `cputemp.py:91` — `if os.geteuid() != 0:`

### [要改] FS-ABS-PATH — 寫死的系統絕對路徑（/etc、/var、/home、/opt、/tmp…）

- community 版: 用標準 Android API
- 做法: 應用程式只能寫自己的私有目錄。用範本的 `cel_port.app_dir()`／環境變數 `CEL_APP_DIR`（＝Context.getFilesDir()），暫存用 `cel_port.cache_dir()`；唯讀資料放進 APK（Python 原始碼目錄一起打包）。在 Linux 上同一支程式 fallback 回原路徑。
- 位置:
  - `cputemp.py:20` — `STATE_FILE = "/var/lib/cpu-temp-dash/state.json"`
  - `cputemp.py:21` — `LOG_FILE = "/var/log/cpu-temp-dash.log"`
  - `cputemp.py:92` — `sys.exit("must run as root (port 80, /var/log)")`

### [要改] FS-PROC-SYS — 讀寫 /proc、/sys（系統資訊、調參）

- community 版: 有對應（Kahlali）
- 做法: Android 對應用程式限制 /proc（看不到別的行程、/proc/stat 等多半讀不到）與 /sys（SELinux）。寫入一律不行。系統資訊改用 Android API 或 Kahlali `GET /api/v1/status`（CPU、溫度，需登入）；免登入的 `GET /api/v1/status/summary` 給粗粒度狀態。讀 /proc/self/* 沒問題。
- 位置:
  - `cputemp.py:36` — `for p in glob.glob("/sys/class/thermal/thermal_zone*/temp"):`

### [要改] NET-CLEARTEXT — 明文 http:// 連到非本機

- community 版: 用標準 Android API
- 做法: 明文 HTTP 沒有加密，能用 HTTPS 就用。Android（targetSdk ≥ 28）預設擋 WebView 與 Java 的明文 HTTP，要連就把主機列進 `cel-app.toml` 的 `cleartext_hosts`（127.0.0.1／localhost 已放行）；Python 自己開的連線不受它限制，不會被擋。
- 位置:
  - `cputemp.py:19` — `REPORT_URL = "http://192.168.10.50:9000/report"   # collector on the plant network`

### [要改] NET-HARD-IP — 寫死的 IP 位址

- community 版: 用標準 Android API
- 做法: 裝置會搬到不同網路／客戶現場。改成設定檔或環境變數（範本的 `cel-app.toml` 或應用程式私有目錄裡的設定檔）；由 WebView 或 Java 連明文 HTTP 時要在 `cel-app.toml` 的 `cleartext_hosts` 列出主機；Python 自己連不受它限制。
- 位置:
  - `cputemp.py:19` — `REPORT_URL = "http://192.168.10.50:9000/report"   # collector on the plant network`

### [要改] NET-PRIV-PORT — 綁定 1024 以下的埠

- community 版: 用標準 Android API
- 做法: 一般應用程式不能綁 < 1024。改高埠（範本預設 8000）；容器對外要開時由主機 `docker -p` 對映，主控台本身在 8080。
- 位置:
  - `cputemp.py:23` — `PORT = 80`

### [要改] SYS-SYSTEMD-UNIT — systemd unit（開機自啟、Restart=）

- community 版: 有對應（Kahlali）
- 做法: Android 應用程式不能自己常駐。上傳 APK 到 Kahlali 主控台「一鍵鎖定」，它就成為**受管應用程式**：開機拉起、被殺／崩潰／ANR 自動拉回、退避與冷卻依 Kahlali 參數表（主控台「受管應用程式 › 監督」）。unit 裡的 ExecStart 改成範本前景服務的 `entry`；多個 service 做成同一支 APK 的執行緒或前景服務。
- 位置:
  - `cpu-temp-dash.service:1` — `[Unit]`

下一步：照 docs/tutorial-python.zh-TW.md 用範本打包；阻擋項先處理。

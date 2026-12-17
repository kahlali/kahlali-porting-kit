# 教學：把 Linux 上的 Python 應用程式變成 Kahlali 受管 APK

[English](tutorial-python.md)

這份教學是給手上有一支 Python 程式、在 Linux 上執行的工程師，例如在單板電腦、工控機或 Ubuntu 上。
你想讓它在 Kahlali 上開機就執行、被殺掉會回來、畫面固定在它。在 Kahlali 上，這樣的應用程式叫做受管應用程式：Kahlali 會監督它，讓它持續執行。

我們用 [`examples/cpu-temp-dash/`](../examples/cpu-temp-dash/) 這個範例。它讀 CPU 溫度，每 30 秒用 HTTP 上報一次，並提供一個網頁。整份程式都是我們自己寫的，沒有第三方素材。

步驟是：**從 Linux 原版開始 → 跑檢查器 → 改程式 → 打包 → 上傳到主控台並鎖定 → 看它被 kill 之後自動回來**。

| 你需要 | 說明 |
|---|---|
| Docker | 打包在容器裡做。映像是 x86_64，因為 Google 的 Linux SDK build-tools 只有 x86_64 版。在 Apple silicon 上，Docker 會用模擬執行，比較慢 |
| Python 3.8+ | 只用來跑檢查器，檢查器只用標準函式庫 |
| 一台 Kahlali 裝置 | 容器版，加上一個主控台帳號（admin） |
| adb（選用） | adb 是跟 Android 裝置溝通的命令列工具。這裡用來看 log 和做 kill 測試 |

---

## 1. Linux 原版長什麼樣

原版是 [`linux/cputemp.py`](../examples/cpu-temp-dash/linux/cputemp.py) 和 [`linux/cpu-temp-dash.service`](../examples/cpu-temp-dash/linux/cpu-temp-dash.service)。
它的寫法跟許多 Linux 裝置程式一樣：

- 讀 `/sys/class/thermal/thermal_zone*/temp`。
- 上報網址寫死在程式裡：`http://192.168.10.50:9000/report`。
- 狀態寫到 `/var/lib/...`，log 寫到 `/var/log/...`。
- 網頁綁 80 埠，所以程式要 root。它一開頭就檢查 `os.geteuid() != 0`。
- 每次上報都閃一下 GPIO 17 的 LED。
- 程式掛掉時，由 Linux 的服務管理程式 systemd 把它拉起來，靠的是 `Restart=always`。

在 Linux 上執行 `sudo python3 linux/cputemp.py`，再用瀏覽器開 `http://<ip>/`。

## 2. 跑檢查器

檢查器 `kahlali-port-check` 會讀你的原始碼，列出搬到 Android 上行不通的地方。
這些指令，以及後面各節的指令，都在移植包的根目錄執行，也就是你 clone 下來的資料夾。

```sh
./bin/kahlali-port-check examples/cpu-temp-dash/linux            # 中文 Markdown 報告到 stdout
./bin/kahlali-port-check examples/cpu-temp-dash/linux --lang en --md report.md --json report.json
```

加上 `--lang en` 時，報告是英文。

結果摘要是 **阻擋 2 項、要改 8 項**。阻擋項是照原樣在 Kahlali 上不能用的東西。完整報告見 [`examples/cpu-temp-dash/port-check-linux.md`](../examples/cpu-temp-dash/port-check-linux.md)（英文版是 [`port-check-linux.en.md`](../examples/cpu-temp-dash/port-check-linux.en.md)）。
下表每條規則一列，所以列數比找到的項目少。FS-ABS-PATH 找到 3 處。NET-HARD-IP 和 NET-CLEARTEXT 是同一個網址的兩個項目，所以放在同一列。

| 規則 | 找到的 | Kahlali 上的做法 |
|---|---|---|
| HW-GPIO（阻擋） | `/sys/class/gpio/gpio17/value` | Android 應用程式沒有權限直接開 GPIO。社群版也沒有提供 GPIO 介面，要用屬於合作案。範例直接拿掉 LED，改在畫面上顯示上報次數 |
| PRIV-ROOT（阻擋） | `os.geteuid() != 0` | 應用程式永遠不是 root。把檢查拿掉。不需要 root 的寫法在下面說明 |
| FS-ABS-PATH | `/var/lib/...`、`/var/log/...` | 改用 `cel_port.app_dir()`，在 Android 上就是 `getFilesDir()`。log 直接用 `logging`，輸出會進 Android 的系統 log：logcat |
| FS-PROC-SYS | `/sys/class/thermal/...` | 應用程式可能讀不到，因為 Android 的存取控制 SELinux 可能擋住。保留它當第一順位，讀不到就改用 Android 的電池溫度廣播。電池溫度和 CPU 溫度是不同的量測，所以範例會標出顯示的是哪一個：網頁在溫度下方顯示來源（`sysfs thermal`、`android battery` 或 `unavailable`），每次上報也在 `source` 欄位帶上來源。兩個都讀不到，就顯示「unavailable」 |
| NET-HARD-IP／NET-CLEARTEXT | `http://192.168.10.50:9000` | 改成設定，可以在網頁上修改，存在應用程式的私有目錄。明文 HTTP 沒有加密，能用 HTTPS 就用 HTTPS。只有從 WebView 或 Java 連明文主機，才要列進 `cleartext_hosts`。Python 自己開的連線不受它限制 |
| NET-PRIV-PORT | `PORT = 80` | 改成 8000，而且只聽 127.0.0.1。網頁由應用程式自己的 WebView 顯示，WebView 是應用程式裡內嵌的瀏覽器畫面 |
| SYS-SYSTEMD-UNIT | `cpu-temp-dash.service` | 不需要了。上傳到 Kahlali 並鎖定之後，CelShell 會在開機時啟動它，被殺掉或崩潰後把它拉回來。CelShell 是 Kahlali 裡負責監督應用程式的元件。它也負責退避與冷卻：重啟的間隔會越拉越長，連續崩潰太多次就先暫停 |

有阻擋項時，退出碼是 1，所以可以把檢查器放進 CI。`--fail-on change` 更嚴格，`--fail-on never` 只產生報告。
如果確定某一行沒問題，例如只有在 Linux 上才會走的 fallback，就在那一行加上註解 `# kahlali-port-check: ignore`。

## 3. 改程式

改完的版本在 [`kahlali/src/cputemp_dash/__init__.py`](../examples/cpu-temp-dash/kahlali/src/cputemp_dash/__init__.py)。
搬移需要的每一處改動都標了 `PORT:`。只是用來展示 Kahlali 把應用程式拉回來的部分，標的是 `KAHLALI:`。
網頁本身在 `page.py`，存下來的啟動與崩潰紀錄在 `history.py`。
要看全部差異，執行 `diff -u examples/cpu-temp-dash/linux/cputemp.py examples/cpu-temp-dash/kahlali/src/cputemp_dash/__init__.py`。

移植之後，有三個行為跟 Linux 原版不同：

- 不再閃 LED，改在網頁上顯示上報次數。
- 網頁只聽 127.0.0.1:8000。只有應用程式自己的畫面看得到，網路上的其他電腦開不了。
- 上報網址變成設定。預設是空的，也就是在網頁上填好之前，不會上報。

重點如下：

1. **`import cel_port`。** 這個模組跟範本一起提供，只用標準函式庫。它有 `app_dir()`、`cache_dir()`、`is_android()`、`celshell()`、`battery_temp_c()`、`alive()`、`restart_info()`、`last_exit_info()`。
   它在 Linux 上一樣能用，這時 `app_dir()` 會用 `$CEL_APP_DIR` 或你給的 fallback。
   所以**同一份程式兩邊都能跑**。
2. **程式進入點是一個函式。** 這裡是 `cputemp_dash:main`，它會一直執行（`serve_forever()`）。它的角色就是原本 unit 裡的 `ExecStart`。
3. **呼叫 Kahlali。** `cel_port.celshell().status_summary()` 會呼叫 `GET http://127.0.0.1:8080/api/v1/status/summary`。
   它不用登入，資訊比較粗，不含敏感資料。要 CPU、溫度這類細項，用 `GET /api/v1/status`。
   這個要登入。請替應用程式開一個 `user` 角色的帳號，密碼放在應用程式私有目錄的檔案裡，不要寫進程式。
4. **「模擬崩潰」鍵。** `POST /crash` 讓進入點丟出一個沒有人接的例外。`cel-app.toml` 裡的 `on_exit = "crash"` 會把它變成真的應用程式崩潰，Android 會記成 `REASON_CRASH`。這樣你就能看 Kahlali 怎麼自動恢復。
   崩潰之前，它會先把第幾次、什麼時間存起來，重啟後網頁還看得到。
5. **知道自己是被 Kahlali 拉回來的。** Kahlali 啟動受管應用程式時，會在 intent 裡放兩個值。intent 是 Android 用來啟動應用程式的訊息。
   `cel.restart_reason` 是 `relaunch` 時，表示應用程式是被拉回來的；是 `start` 時，表示這是 Kahlali 監督程式起來之後、或設為受管應用程式之後的第一次啟動。
   `cel.restart_count` 是連續崩潰的次數，應用程式穩定執行一段時間後會歸零。
   範本會把它們交給 Python：`cel_port.restart_info()` 會回傳 `{"reason": "relaunch", "count": 1, "at": ...}`。在 Linux 上、手動開啟時、或不在 Kahlali 上時，它回傳 `None`。
   `cel_port.last_exit_info()` 回答的是另一個問題。`restart_info()` 說的是 Kahlali 這次為什麼啟動應用程式。
   `last_exit_info()` 說的是應用程式上一個程序怎麼結束，由標準 Android 記錄（`ApplicationExitInfo`），任何 Android 裝置都有。
6. **說自己還活著。** `report_loop()` 每一輪、以及每個可能很久的步驟之後，都會呼叫 `cel_port.alive()`。
   長時間的等待會切成小段（`wait()`）。程式崩潰或結束，Kahlali 看得到；但**程式卡住，Kahlali 看不到**。
   所以一旦呼叫過 `alive()`，之後超過 `alive_timeout_s` 秒都沒有再呼叫，APK 裡的看門狗就會讓程式崩潰，再由 Kahlali 拉回來。網頁另外由 `ui_watchdog_s` 檢查。在 Linux 上，`alive()` 什麼都不做。
   說明與限制見[程式卡住：存活偵測](details.zh-TW.md#程式卡住存活偵測)。

改完再跑一次檢查器：

```sh
./bin/kahlali-port-check examples/cpu-temp-dash/kahlali     # 阻擋 0、要改 0（退出碼 0）
```

在 Linux 上確認還能跑：

```sh
cd examples/cpu-temp-dash/kahlali
CEL_APP_DIR=/tmp/ctd PYTHONPATH=src:../../../template/python-chaquopy/runtime python3 -m cputemp_dash
# 開 http://127.0.0.1:8000/
```

## 4. 寫 `cel-app.toml`

這個檔取代 systemd unit。它告訴打包工具，應用程式叫什麼、從哪裡開始執行：

```toml
[app]
id = "com.coreedgelab.example.cputempdash"   # Android 套件名；上線後不要再改
name = "CPU Temp Dash"
version_name = "1.0"
version_code = 1                             # 每次更新要加 1（平台不強制：同一個數字也照收）

[python]
version = "3.10"                             # 打包環境的 Python；numpy／opencv 的 Android 版在 3.10 最齊
source = "src"
entry = "cputemp_dash:main"
requirements = "requirements.txt"

[android]
abis = ["arm64-v8a", "x86_64"]               # arm64＝arm64 裝置與主機；x86_64＝Android 模擬器
ui_port = 8000                               # 畫面＝WebView 開 http://127.0.0.1:8000/；0＝沒有畫面
on_exit = "crash"                            # 進入點結束或丟例外 → 讓行程崩潰 → Kahlali 拉回（等同 Restart=always）；"stop"＝停著、不會被拉回
alive_timeout_s = 120                        # 呼叫過 cel_port.alive() 之後，超過這麼久沒再呼叫 → 崩潰拉回；要比最慢的步驟長；0＝關
ui_watchdog_s = 60                           # 網頁有回應過之後，這麼久都沒回應 → 崩潰拉回；預設 0＝關
cleartext_hosts = []                         # WebView／Java HTTP 要連的明文主機；Python 自己連不受它限制
```

`abis` 裡的 `x86_64` 也涵蓋在 x86_64 PC 上試用的 Kahlali 容器，它的 Android 是 x86_64。
`version_code` 每次更新請加 1。Kahlali 不會檢查：數字相同的 APK 一樣裝得上去。
`on_exit = "stop"` 跟受管應用程式的「刻意停止」不是同一回事。它只讓應用程式裡的 Python 程式停下來。應用程式沒有崩潰，所以 Kahlali 沒有東西要拉回；畫面會寫程式已停止，重新打開畫面就會再跑一次。刻意停止是管理者下的命令，在主控台或用 `POST /api/v1/managed/stop`。它會停掉整支應用程式，重開機後也維持停止，直到恢復為止。

新專案可以從空白的起點開始：`./kahlali-build --init myapp`。它會產生 `myapp/cel-app.toml` 和 `src/myapp/`。

## 5. 打包

如果你還在第 3 節進去的 `examples/cpu-temp-dash/kahlali`，先回到移植包的根目錄（`cd ../../..`）。

```sh
# 第一次：Google 的 sdkmanager 逐條顯示 Android SDK 授權，你自己看過、自己回答（互動；工具不會替你接受）
./kahlali-build --accept-android-sdk-licenses examples/cpu-temp-dash/kahlali
# 之後
./kahlali-build examples/cpu-temp-dash/kahlali
```

它做了這些事：
1. 第一次會建立打包映像 `kahlali-port-builder:0.1`。映像裡有 Ubuntu 22.04、OpenJDK 17、Python 3.10 和 Gradle，Gradle 下載後會比對 SHA-256。移植包更新後，它會自己重建映像。
2. 第一次會從 `dl.google.com` 下載 Android command-line tools，並比對 SHA-256。接著把 platform 36、build-tools 36.0.0、platform-tools 裝進 Docker volume `kahlali-port-cache`。**我們不散布 SDK。**
   授權由你自己用互動方式接受。之後只要有新條款或新元件，它都會再停下來問你。
3. 用範本 `template/python-chaquopy/` 產生 Gradle 專案，把 `src/` 和 `cel_port` 放進去。接著由
   Chaquopy 把 CPython 3.10 和 pip 套件打進 APK。Chaquopy 是讓 Android 應用程式執行 Python 的工具。
4. 產出 `dist/<套件名>-<版本>-debug.apk`，並印出它的 SHA-256。

debug 簽章金鑰存在專案的 `.kahlali-build/debug.keystore`。**請保留它**，之後的 APK 才能覆蓋安裝舊版。Kahlali 會拒絕簽章不同的更新。
正式版請用你自己的金鑰：`./kahlali-build --release --keystore keys/release.jks --key-alias app --store-pass-file keys/pass.txt <專案>`。
路徑是相對於專案目錄，密碼從檔案讀。

我們在 2026-11-12 用一台 x86_64、16 核的主機實測。第一次共約 1 分 35 秒：建映像約 50 秒，加上下載 SDK、Gradle 依賴、Chaquopy Python 並打包 45 秒。之後約 10 秒。APK 是 19.6 MB（arm64-v8a＋x86_64）。用同一把 debug 金鑰重新打包，產出的 APK 位元組完全相同。

## 6. 上傳到 Kahlali 主控台，一鍵鎖定

在主控台進入 應用 › 受管應用程式 → 上傳 APK → 「鎖定」。鎖定後，這支應用程式就是受管應用程式，畫面會固定在它。

也可以用 REST 做同一件事，要用 admin token：

```sh
H=http://127.0.0.1:8080        # 容器版：docker -p 127.0.0.1:8080:8080，或 adb forward tcp:8080 tcp:8080
# 密碼經 stdin 交給 curl（不放指令參數：`ps` 每個使用者都看得到）
T=$(python3 -c 'import json,sys;print(json.dumps({"user":"admin","pass":open(sys.argv[1]).read().rstrip("\n")}))' ~/.kahlali-admin-pass |
    curl -s -H 'Content-Type: application/json' --data-binary @- $H/api/v1/auth/login |
    python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
printf 'Authorization: Bearer %s\n' "$T" |      # token 也一樣
curl -H @- -H 'Content-Type: application/vnd.android.package-archive' \
     --data-binary @examples/cpu-temp-dash/kahlali/dist/com.coreedgelab.example.cputempdash-1.0-debug.apk \
     "$H/api/v1/apps/install?then=lock&pkg=com.coreedgelab.example.cputempdash"
# → {"pkg":"com.coreedgelab.example.cputempdash","locked":true,"replaced":false,...}
```

`?then=lock` 的意思是：裝好之後設為受管應用程式並鎖定。`&pkg=` 是保險：APK 裡的套件名不一樣，就拒絕上傳。換新版本時再上傳一次就好，`version_code` 要加 1，用同一把金鑰。
> 這個上傳是主控台端點，不在客戶契約裡，見 SDK 的 [REST 說明](https://github.com/kahlali/kahlali-sdk/blob/main/docs/zh-TW/04-rest.md#其他主控台端點)。
> 不用它也可以：`adb install` 這個 APK，再到主控台把它選為受管應用程式，按**鎖定**。容器映像是 user build，也就是 Android 正式產品用的建置類型。在上面，應用程式和 adb 都拿不到 root，所以 `adb root` 不能用。這些步驟都不需要它。

## 7. 看它自癒

範例的畫面是英文。最簡單的方法，是在應用程式畫面上按「Simulate crash」。程式會崩潰。畫面回來之後：

- 「Started at」是新的時間，「Running for」從 0 重新開始算。
- 「This start (from Kahlali)」寫著 *Kahlali brought this app back*，並列出 `cel.restart_reason = relaunch`。
- 「Last exit (standard Android, not Kahlali)」寫著 *the app crashed*。
- 「Latest starts」列出隔了幾秒才回來。

應用程式崩潰時，鎖定中會拉回；解除鎖定時，在預設設定下也會拉回。
其他結束方式要看鎖定狀態。鎖定時，不論應用程式為什麼結束都會拉回，刻意停止除外。
解除鎖定時，Kahlali 會看 Android 記下的結束原因，見 [SDK 手冊第 1 章](https://github.com/kahlali/kahlali-sdk/blob/main/docs/zh-TW/01-concepts.md#受管應用程式)。
所以做 kill 測試時請保持鎖定，結果才不會受記下的原因影響。
殺掉別的應用程式需要 root，而在容器映像上，應用程式和 adb 都拿不到 root。所以改在**主機**上做。
在主機上，`docker exec` 進到容器裡是以 root 執行。容器名稱照容器版[快速開始](https://github.com/kahlali/kahlali-container/blob/main/docs/details.zh-TW.md#快速開始)的寫法，叫 `kahlali`：

```sh
docker exec kahlali pidof com.coreedgelab.example.cputempdash          # 記下 PID
docker exec kahlali kill -9 <PID>
sleep 5; docker exec kahlali pidof com.coreedgelab.example.cputempdash # 新 PID：Kahlali 已經把它拉回來
adb logcat -s python.stdout python.stderr CelPort CelShell             # 你的 print／logging，以及監督者的紀錄
```

應用程式被拉回之後，CelShell 的 log 會有
`managed app … gone（crash）, relaunch #1 in 1500ms（window 1/20）`。進入點丟出例外時，範本會讓行程崩潰。
CelShell 會代答崩潰對話框，再把應用程式拉回來。

主控台的**應用 › 受管應用程式**頁面會顯示應用程式是否在執行，以及監督狀態。
**維運工具 › 殺程序紀錄**列出每一次結束和原因（`GET /api/v1/kills`）。連續崩潰太多次，
就會進入冷卻。冷卻的參數可以調整，概念跟 systemd 的 `StartLimitBurst` 一樣。

## 8. 常見問題

| 狀況 | 原因與做法 |
|---|---|
| `cel-app.toml asks for 3.12` | 打包映像的 Python 是 3.10。這是 Chaquopy 的預設，也是 numpy、opencv、scipy 都有 Android 版的版本。要用別的版本就要換映像：在 `builder/versions.env` 設定 `BASE_IMAGE` 和 `BUILD_PYTHON_VERSION`（例如 `ubuntu:24.04`＝3.12），再跑一次 `kahlali-build`，它會重建映像。請先用檢查器的 `--python 3.12` 確認原生套件。見[換 Python 版本](details.zh-TW.md#換-python-版本) |
| pip 裝 C 擴充套件失敗 | 只有 Chaquopy 套件庫裡有的原生套件能直接用。檢查器的「Python 依賴」表會告訴你哪些有、有哪些版本 |
| pip 說找不到版本（`Could not find a version that satisfies the requirement`），但 PyPI 上明明有 | wheel 是預先建好的 Python 套件檔（`.whl`）。打包時的 pip 只裝 wheel。只發布 sdist（原始碼包）的套件裝不起來，純 Python 的套件也一樣。你列的套件所依賴的套件也算。到 PyPI 的「Download files」看有沒有 `.whl`，改用有 wheel 的版本或別的套件 |
| 畫面一直是「Starting...」或空白 | 你的伺服器還沒回應時，範本會顯示「Starting...」，並持續重試 `127.0.0.1:<ui_port>`。30 秒後畫面會寫明這件事。如果是網頁本身空白，用 `adb logcat -s python.stderr` 看你的伺服器有沒有起來 |
| 連不到明文 HTTP 主機 | 從 WebView 或 Java 連：Android 預設擋明文。把主機加進 `cleartext_hosts`，重新打包。從 Python 連（`urllib` 等）：不受這個設定限制，先查網路和位址 |
| 內部 HTTPS 伺服器（公司自己的 CA）出現 `CERTIFICATE_VERIFY_FAILED` | Chaquopy 的 `ssl` 模組用的是 certifi 的 CA 清單，[不用系統的 CA](https://chaquo.com/chaquopy/doc/current/android.html)。所以裝在裝置上的 CA 沒有作用。把 CA 檔放進你的套件，用 `ssl.create_default_context(cafile=...)` 載入 |
| `ValueError: signal only works in main thread of the main interpreter` | 進入點不是在 Python 的主執行緒上執行，所以 `signal.signal()`、`loop.add_signal_handler()` 不能用。把它們拿掉。狀態要隨時存檔，不要等到結束時才存 |
| 寫檔時出現 `Permission denied` 或 `Read-only file system` | 相對路徑會寫到目前目錄，在 APK 裡是 `/`。請用 `cel_port.app_dir()` 組出完整路徑 |
| 程式卡住了，Kahlali 沒有拉回 | 程式沒有呼叫 `cel_port.alive()`，就不會檢查。見[程式卡住：存活偵測](details.zh-TW.md#程式卡住存活偵測) |
| 一直被重新啟動，log 寫著 `Python has not reported for ... s` | `alive_timeout_s` 比某個正常步驟還短，或那個步驟真的卡住了。在步驟之間多呼叫 `alive()`，或把秒數加大 |
| 設了 `on_exit = "stop"` 之後沒有回來 | `"stop"` 本來就是這個意思：結束了就停著。畫面會寫 `... has stopped`。要讓它被拉回，請用 `"crash"` |
| 畫面寫著 `Port 8000 is already used by another app on this device` | 裝置上另一支應用程式聽同一個埠。starter、這份教學和範例都用 8000。請給每支應用程式不同的 `ui_port`，程式自己聽的埠也一起改，再重新打包安裝。改好之前，應用程式會等著，埠空出來就自己啟動 |
| 沒有畫面的程式設成背景受管應用程式 | 可以。Kahlali 綁定 `KeepAliveService` 時就會執行你的進入點，不需要開畫面 |
| 讀 /dev、GPIO、序列埠 | Android 應用程式不能直接開它們。序列埠、GPIO、I2C 在社群版不提供，屬於合作案 |
| multiprocessing 出錯 | Android 沒有 `sem_open`。請改用 threading |

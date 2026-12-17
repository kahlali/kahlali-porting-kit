# Kahlali 移植包：詳細說明

[English](details.md)

這一頁是 [README](../README.zh-TW.md) 沒寫進去的細節。請先看 README。

## 你會拿到什麼

我們不替你改程式，但會給你四樣東西：

- **移植檢查器** `kahlali-port-check`，在 [`bin/kahlali-port-check`](../bin/kahlali-port-check)、[`port_check/`](../port_check/)。它掃描你的原始碼，列出搬到 Android 上不能照用的地方，例如 /dev、序列埠、GPIO、systemd、絕對路徑、root、V4L2、寫死的 IP、明文 HTTP 等，並告訴你在 Kahlali／Android 上的對應做法。它也會檢查你用的 Python 套件在 Android 上有沒有原生版本。檢查器是純 Python，不需要連網。
- **Python 專案範本**，在 [`template/python-chaquopy/`](../template/python-chaquopy/)。這是以 Chaquopy 為基礎的 APK 外殼。Chaquopy 是讓 Android 應用程式執行 Python 的工具。範本裡有一個前景服務執行你的進入點、一個 WebView 顯示你的網頁、讓 Kahlali 把應用程式帶起來並維持執行的服務（`KEEP_ALIVE`），以及 `cel_port` 輔助模組。`cel_port` 幫你取得私有目錄、呼叫 CelShell 的本機 API。CelShell 是 Kahlali 裡負責監督應用程式的元件。
- **容器化打包環境**，在 [`kahlali-build`](../kahlali-build)、[`builder/`](../builder/)。一行指令就能把你的專案（含 `cel-app.toml`）打包成 APK。SDK 在你這端第一次執行時從 Google 下載，並檢查 SHA-256。
- **教學範例**，在 [`examples/cpu-temp-dash/`](../examples/cpu-temp-dash/README.zh-TW.md)、[`docs/tutorial-python.zh-TW.md`](tutorial-python.zh-TW.md)。它讀 CPU 溫度、定時用 HTTP 上報，並提供一個網頁。Linux 原版和搬完的版本放在一起，每一處改動都標了 `PORT:`。

## 開發機

移植包在你的電腦上打包。Android 工具鏈跑在容器裡，所以你**不用裝 JDK，也不用裝 Android SDK**。你需要的是：

- 作業系統：x86_64 Linux、macOS（Intel 或 Apple silicon），或 Windows 10/11 加 WSL2。細節和注意事項見[支援的打包主機](#支援的打包主機)。ARM 的 Linux 不支援當打包機。
- Docker：Docker Engine 或 Docker Desktop，macOS 上用 Colima 也可以。Docker 要有**約 4 GB 記憶體**，因為容器裡的 Gradle 用 2 GB heap。Colima 預設的 VM 只有 2 GiB，不夠。
- 磁碟：第一次約 3.2 GB，另外留 5 GB 餘裕。其中打包映像 0.9 GB，快取 volume（Android SDK、Gradle、Chaquopy）1.3 GB，建置時另外約 1 GB。`./kahlali-build doctor` 會檢查。
- Python：3.8 以上，給移植檢查器用，只用標準庫。你的應用程式自己用哪個 Python 版本，在專案檔裡設定（打包映像用 3.10）。
- 網路：第一次執行需要。要連得到哪些主機見[需求](#需求)，proxy 見[在 proxy 後面](#在-proxy-後面)。
- JDK／Android SDK：你的電腦上不需要。它們都在打包映像裡：OpenJDK 17、Gradle 9.4.1、Android SDK platform 36 與 build-tools 36.0.0。這些在你這端第一次執行時下載。

教學範例的打包時間如下。這是*實測*的，照下面的快速開始做，SDK 授權用既有的授權檔先接受。

| 主機 | 第一次（打包映像＋SDK＋APK） | 之後的打包 |
|---|---|---|
| x86_64 Linux、16 執行緒、Docker | 95 秒 | 9 秒 |
| macOS Apple silicon、Colima（4 CPU、6 GB、Rosetta） | 209 秒 | 27 秒 |
| macOS Apple silicon、Colima 沒開 Rosetta（QEMU 模擬，6 CPU、8 GB） | 384 秒 | 67 秒 |

APK 是 19.6 MB。第一次的時間主要看你的網路。在 proxy 後面，我們在 Linux 主機上實測是 112 秒。

## 支援的打包主機

打包環境是一個 linux/amd64 容器。原因是 Google 的 Linux 版 Android SDK 建置工具（aapt2、d8、zipalign 等）只出 x86_64 版。所以能用來打包的主機是：

| 主機 | 能不能打包 | 說明 |
|---|---|---|
| **x86_64 Linux**（Ubuntu、Debian、其他發行版） | 支援，最快 | Docker Engine；使用者要在 `docker` 群組裡，或用 rootless Docker |
| **macOS，Apple silicon** | 支援，走模擬 | Docker Desktop（Rosetta 或 QEMU 模擬），或 Colima 加 `--vm-type vz --vz-rosetta`；比 x86_64 慢好幾倍 |
| **macOS，Intel** | 支援，原生 | Docker Desktop 或 Colima |
| **Windows 10/11，WSL2** | 支援 | Docker Desktop，並對你的發行版開 WSL integration；專案放在 Linux 檔案系統裡，不要放 `/mnt/c` |
| **ARM 的 Linux**（arm64 板子） | **目前不支援當打包機** | 見下面說明 |

ARM 的 Linux 上，x86_64 映像得靠 qemu-user 模擬執行。Gradle 和 JVM 在這種模擬下沒有驗證過，在 16K 分頁的 kernel 上預期跑不起來。所以 `./kahlali-build doctor` 在這種主機上回 2（不能跑），這是**刻意的**。請在上面幾種主機上打包，再把 APK 拿過去。ARM 機器仍然可以跑 `kahlali-port-check`，也可以用 adb 安裝 APK。

建置時 Docker 要有約 **4 GB 記憶體**（Gradle heap 2 GB），第一次約需 3.2 GB 磁碟。doctor 兩項都會檢查。

### Colima（macOS）注意事項

- Colima 預設的 VM 只有 2 GiB 記憶體，不夠，請給多一點。例如 Apple silicon 上用
  `colima start --vm-type vz --vz-rosetta --cpu 4 --memory 6`；Intel 的話拿掉 `--vm-type vz --vz-rosetta`。
- Homebrew 的 `docker` 套件**不含 buildx**。沒有它時，`docker build` 會退回 Docker 舊版的建置器。它會印出 deprecated 提示，也比較慢，但這個映像建得起來，doctor 會列為提醒。
  想用 BuildKit 的話：`brew install docker-buildx`，並在 `~/.docker/config.json` 加
  `"cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins"]`（Intel Mac 是 `/usr/local/lib/docker/cli-plugins`）。
- Colima 預設只把**家目錄**共享給 VM。移植包、你的專案、`--licenses-from` 的資料夾都要放在 `~` 底下。放在 `/tmp` 這類家目錄以外的地方，打包容器看不到。
- 如果你改過 `~/.colima/<profile>/colima.yaml` 的 `mounts:`，就以那份清單為準。清單裡有列的話，會取代家目錄。doctor 發現看不到專案時，會列出目前的清單和要加的內容。
- 同一台 Mac 也在跑 Kahlali 容器的話，容器的說明用的是沒開 Rosetta 的 Colima profile `kahlali`。請給移植包另開一個 profile，例如 `colima start --profile kit --vm-type vz --vz-rosetta --cpu 4 --memory 6`。每次 `colima start` 都會把目前的 Docker context 切到它的 profile，所以打包或跑容器前，先用 `docker context ls` 確認。

## 快速開始

你需要：上表任一種主機上的 Docker、git，以及給檢查器用的 Python 3.8 以上。以下用教學範例 `examples/cpu-temp-dash/kahlali` 當專案。換成你自己的專案目錄，用法一樣。

### 1. 取得移植包

`git clone` 的指令在 [README](../README.zh-TW.md#快速開始)。

請 clone 到**家目錄底下**，你的專案也放在家目錄。macOS 和 Windows 上的 Docker 跑在 VM 裡，只看得到共享的資料夾，而 Colima 預設只共享家目錄。
doctor 會檢查 Docker 看不看得到專案（「visible to Docker」）。

### 2. 檢查這台機器：doctor

```sh
./kahlali-build doctor examples/cpu-temp-dash/kahlali
```

doctor 會一次列出所有會卡住你的地方，細節見下面的[環境檢查：doctor](#環境檢查doctor)。第一次跑時，它會先問要不要從 Docker Hub 拉一個約 2 MB 的測試映像（busybox），請回答 y。

結束碼的意思：

- 0：可以開始。
- 1：能跑，但有提醒。新機器上至少會看到「Android SDK licenses：not yet」，那就是第 3 步要做的事。
- 2：不能跑。請先修好標 ✗ 的項目。

### 3. 接受 Google 的 Android SDK 授權（只要一次）

Android SDK 是 Google 的軟體，適用 Google 的授權條款。本移植包不散布 SDK。打包環境會在你的電腦上從 Google（dl.google.com）下載它，所以**要由你自己、以你自己的名義接受 Google 的授權**。打包工具不會替你接受，也沒有任何選項能自動接受。

請在終端機裡執行 [README](../README.zh-TW.md#快速開始) 裡的指令（`./kahlali-build --accept-android-sdk-licenses …`），因為授權問題要互動回答。

第一次執行時，它會先建打包映像、下載 SDK command-line tools。接著 Google 的 `sdkmanager` 會告訴你，還有幾份 SDK 套件授權沒有接受。2026-11-14 在全新 SDK 上的實際輸出是：
`8 of 8 SDK package licenses not accepted. Review licenses that have not been accepted (y/N)?`
回答 `y`，逐份檢視。每份授權都會印出全文，再問 `Accept? (y/N):`。

本移植包安裝的元件是 `platforms;android-36`、`build-tools;36.0.0`、`platform-tools`，列在 `builder/versions.env`。它們需要的都是 **`android-sdk-license`**（Android Software Development Kit License Agreement）。其他幾份授權，是本移植包不安裝的 SDK 元件用的，可以拒絕。`android-sdk-license` 沒有接受的話，建置會停下來。授權問完之後，同一次執行會繼續把 APK 打包出來，也就是第 4 步。

sdkmanager 在詢問前會顯示每份授權的完整內容。Android SDK 的條款也公布在 https://developer.android.com/studio/terms 。

這件事只要做一次。接受的紀錄跟 SDK 一起存在 Docker volume `kahlali-port-cache` 裡（`android-sdk/licenses/`），之後打包不會再問。
如果你刪掉這個 volume（`docker volume rm kahlali-port-cache`），就要重新接受。Google 有新條款，或移植包釘了新元件時，建置也會停下來再問一次。

在 CI 或沒有互動終端機的環境，用 `--licenses-from DIR` 把接受紀錄帶進快取，例如
`./kahlali-build --licenses-from ./my-sdk-licenses examples/cpu-temp-dash/kahlali`。`DIR` 裡必須是**你自己**用同樣方式接受後產生的檔案，不能拿別人的。例如你自己跑過 `sdkmanager --licenses` 的 Android SDK 裡的 `licenses/` 資料夾，或第 3 步之後 volume 裡的 `android-sdk/licenses/`。

`./kahlali-build doctor` 會告訴你快取裡有沒有接受紀錄，看「Android SDK licenses」那一項。

### 4. 打包 APK

第 3 步那次執行已經把教學範例打包好了。之後每次打包只要：

```sh
./kahlali-build examples/cpu-temp-dash/kahlali
ls examples/cpu-temp-dash/kahlali/dist/          # com.coreedgelab.example.cputempdash-1.0-debug.apk
```

第一次在 x86_64 上，建映像要幾分鐘，下載 SDK 和 Gradle 再幾分鐘。Apple silicon 走模擬會久很多。Colima 沒開 Rosetta 時走 QEMU，又比 Rosetta 慢一倍左右。之後會重用快取。

第一次安裝 SDK 時，Google 的 sdkmanager 會印出 `WARNING: The SDK Manager CLI tool (sdkmanager) is deprecated` 之類的提示。這不影響打包，可以忽略。

### 5. 換成你自己的應用程式

```sh
./bin/kahlali-port-check path/to/your-linux-app      # 哪些地方在 Android 上不能照搬、怎麼改
./kahlali-build --init myapp                          # 或在你的專案加一個 cel-app.toml
./kahlali-build doctor myapp
./kahlali-build myapp                                 # → myapp/dist/*.apk
```

`kahlali-port-check` 的選項：

- `--lang zh|en`：輸出語言。
- `--md 檔案`：把 Markdown 寫到檔案，不印在畫面上。
- `--json 檔案`：另外寫一份 JSON 結果。`--json -` 會改成印 JSON，不印 Markdown。
- `--python 3.X`：目標 Python 版本，預設 3.10。
- `--abi ABI`：預設 arm64-v8a，可以重複給多個。
- `--fail-on blocker|change|never`：決定退出碼。
- `--include-comments`：連只有註解的行也掃。
- `--version`。

### 6. 裝到 Kahlali

在 Kahlali 主控台：應用 › 受管應用程式 → 上傳 APK → 鎖定。
也可以用 REST：`POST /api/v1/apps/install?then=lock`（要 admin）。這是主控台用的端點，不在客戶契約裡，見 SDK 的 [REST 說明](https://github.com/kahlali/kahlali-sdk/blob/main/docs/zh-TW/04-rest.md#其他主控台端點)。
完整流程見[教學](tutorial-python.zh-TW.md)，裡面也示範程式被 kill 之後自動重新啟動。

### 7. 更新移植包

```sh
git pull
./kahlali-build path/to/your-app
```

打包映像裡有一份範本和打包腳本的複本。`kahlali-build` 每次都會比對映像和你手上這份移植包，比對的是 `builder/Dockerfile` 和它 COPY 的檔案：`template/`、打包腳本、`builder/versions.env`、`brand.toml`。兩邊**不一致時會自動重建映像**，並印一行原因。Docker 的建置快取還在的話，沒變的層不會重做。
要手動強制重建，用 `--rebuild-image`。重建後換下來的舊映像，可以用 `docker image prune` 清掉。它會先問你，而且清的是這台電腦上所有沒有名字的舊映像。

重建要連網路。暫時沒網路時，可以沿用現有的映像，把這份移植包的範本和腳本蓋上去打包：

```sh
./kahlali-build --keep-image path/to/your-app
```

這樣映像裡的 JDK、Gradle、Python 仍是舊的。`builder/versions.env` 的 Gradle 或 Python 版本有變時，請連上網路後重建。移植包的目錄也要放在 Docker 看得到的資料夾。

如果打包機永遠不能連網：先在有網路的機器上，用同一版移植包跑一次 `./kahlali-build`，再執行 `docker save -o kahlali-builder.tar kahlali-port-builder:0.1`。然後在打包機上執行 `docker load -i kahlali-builder.tar`。SDK 和 Gradle 依賴放在 `kahlali-port-cache` volume 裡，這台也要先有。

## 環境檢查：doctor

```sh
./kahlali-build doctor                       # 只檢查環境
./kahlali-build doctor path/to/your-app      # 連專案一起：設定檔、Python 版本、跑一次 kahlali-port-check
./kahlali-build doctor --json                # 結構化輸出（給 CI／客服）
./kahlali-build doctor --pull-probe          # 缺測試映像時不問就拉（CI 用；見下）
./kahlali-build doctor --offline             # 完全不連網：不發 HTTPS HEAD、不拉映像
```

每一項會標 ✓（沒問題）、!（提醒，能跑）或 ✗（不能跑），並附上原因和**你這個作業系統上的修法**。修法分 macOS Apple silicon／Intel、Debian／Ubuntu、其他 Linux、WSL2 幾種。結束碼 0 表示可以開始，1 表示能跑但有提醒，2 表示不能跑。

doctor 會檢查這些：

- 主機：是不是支援的打包主機（見上面；ARM 的 Linux 是 ✗）。
- Docker：有沒有裝、daemon 有沒有在跑、不加 sudo 能不能用。它分得出是 permission denied 還是 daemon 沒開。也會看 Docker 可用的記憶體、builder 映像建好了沒，以及有沒有 buildx。
- linux/amd64：實際跑一個 `--rm` 的官方 busybox 小容器（`--platform linux/amd64`）。builder 是 x86_64，Apple silicon 要靠模擬，會比較慢。
- 磁碟：Docker 存放映像的那個分割區還剩多少空間（從容器內量），以及 cache volume 用了多少。第一次約需 3.2 GB（映像 0.9＋快取 1.3＋建置 1.0），建議再多留 5 GB。
- 網路：對這些主機發 HTTPS HEAD，每個等 5 秒：dl.google.com、Google Maven、Maven Central（Chaquopy 外掛）、Gradle Plugin Portal、chaquo.com（原生套件）、PyPI。映像還沒建、或要重建時，再加測 Docker Hub、Ubuntu archive、services.gradle.org。
- Proxy（有設定時）：實際測試 proxy。從這台主機經 proxy 走 HTTPS，也從容器裡經 proxy 發一個請求。`127.0.0.1` 上的 proxy，你的 shell 能用，容器不能用。帳密會顯示成 `***`。
- SDK 授權：以唯讀方式掛載 cache volume，看有沒有你接受過的紀錄。沒有的話，提示你做第 3 步。
- 選用工具：python3 ≥ 3.8（檢查器用）、git、adb（裝 APK 用）。缺了只算提醒。
- 專案（有給路徑時）：設定檔（檔名讀 `brand.toml`）存在而且能解析、`[python].version` 跟 builder 的版本一致、Docker 看得到這個資料夾（唯讀 bind mount），以及 kahlali-port-check 的摘要。

doctor **只做唯讀檢查**。它不安裝東西、不改設定、不接受任何授權。修法的指令只會印出來，讓你自己執行。

網路方面，它會對上面「網路」那一項列的主機發 HTTPS HEAD。加 `--offline` 就不發。

它的測試容器都加 `--rm`，除了 proxy 測試之外都用 `--network none`。測試容器用的是官方 busybox 映像，約 2 MB，在 `builder/versions.env` 以 digest 釘住版本。

**這台機器還沒有這個映像時，doctor 不會自己下載。** 在終端機裡，它會先問 `Pull it now? [y/N]`，你回答 y 才從 Docker Hub 拉。`--pull-probe` 則是不問就拉，給 CI 用。

以下情況都不會拉：你回答 n、用 `--json`、沒有終端機（管線、CI），或用 `--offline`。這時需要這個映像的項目會顯示 !「… doctor did not download it」，並附上 `--pull-probe` 的指令。需要映像的項目是 SDK 授權；在 Mac 和 WSL2 上還有磁碟；在 ARM 主機上還有 linux/amd64。其他項目照常檢查。

拉過之後，映像會**保留**成 `kahlali-port-doctor-probe:1.37.0`，ARM 主機上另有 `kahlali-port-doctor-probe:1.37.0-amd64`。所以重跑時不用再拉，也不會用掉 Docker Hub 的拉取次數。你隨時可以移除：

```sh
docker image rm kahlali-port-doctor-probe:1.37.0 kahlali-port-doctor-probe:1.37.0-amd64    # -amd64 只有 ARM 主機會有
```

第一次執行 `kahlali-build` 時，builder 映像還不存在，它會自動先跑 doctor，一樣先問才拉測試映像。結果是 2 就停下來，結果是 1 就印出提醒後繼續。用 `--skip-doctor` 可以跳過。

## 在 proxy 後面

如果你的 shell 有 `HTTP_PROXY`、`HTTPS_PROXY` 或 `NO_PROXY`（大小寫都認），`kahlali-build` 會把它們帶過去：

- 傳給 `docker build` 當 build arg。建映像時的 apt-get 和 Gradle 下載會用到，Docker 不會把它們留在映像 history 裡。也傳給 `docker run` 當環境變數。傳的只有變數名，所以值不會出現在程序列表裡。
- 在容器裡，Gradle 會拿到 `systemProp.http(s).proxyHost/Port/nonProxyHosts`，URL 有帳密時再加 `proxyUser/Password`。這些寫在**容器裡那一份** `gradle.properties`，不會動到你的專案檔。
  sdkmanager 會拿到 `--proxy=http --proxy_host --proxy_port`。pip（由 Chaquopy 呼叫）和 SDK 下載會直接讀環境變數。
- 帳密（`http://user:password@host:port`）會被使用，但 kahlali-build 和 doctor 的輸出一律顯示成 `***`。sdkmanager 沒有 proxy 密碼的選項，所以如果 proxy 要帳密，必須讓 dl.google.com 不用帳密就能通過。
- `NO_PROXY` 裡的 CIDR（例如 `10.0.0.0/8`）Gradle 沒辦法表達，會被略過。主機名稱和 `.domain` 可以用。
- proxy 必須**從容器裡連得到**。容器裡的 `127.0.0.1`／`localhost` 指的是容器自己。請用主機的區網位址，Docker Desktop 上可以用 `host.docker.internal`。doctor 測的就是這件事。
- 拉 `ubuntu` 基底映像的是 Docker daemon，它用 daemon 自己的 proxy 設定。Docker Desktop 在 Settings > Resources > Proxies；Linux 見 https://docs.docker.com/engine/daemon/proxy/ 。doctor 會印出 daemon 的 proxy。
- 執行 `CEL_BUILD_PROXY=off ./kahlali-build ...` 就不會帶 proxy 變數。

kahlali-build 和 doctor 還認得兩個環境變數：`CEL_BUILDER_IMAGE` 是打包映像的標籤，預設 `kahlali-port-builder:0.1`；`CEL_BUILDER_CACHE` 是快取 volume 的名稱，預設 `kahlali-port-cache`。

## 專案檔

在 Linux 上你用 systemd unit 描述程式怎麼跑，在這裡改用 `cel-app.toml`：

```toml
[app]
id = "com.example.myapp"        # Android application id；發佈後就不要再改
name = "My App"
version_code = 1                # 每次更新都調大（同一個數字裝置也照收，不會替你擋）
version_name = "1.0"            # 給人看的版本；預設 "1.0"
[python]
version = "3.10"                # ＝打包映像裡的建置用 Python
source = "src"
entry = "myapp:main"            # module:function，一直跑不結束（你的 ExecStart）
requirements = "requirements.txt"
[android]
abis = ["arm64-v8a", "x86_64"]
ui_port = 8000                  # 畫面＝WebView 開 http://127.0.0.1:8000/；0＝沒有畫面。一支 app 一個埠（見下）
on_exit = "crash"               # 進入點結束／丟例外 → 崩潰 → Kahlali 拉回（"stop"＝停著不拉回）
alive_timeout_s = 60            # 呼叫過 cel_port.alive() 之後超過這麼久沒再呼叫就重啟；0＝關
ui_watchdog_s = 0               # ui_port 的網頁起來過之後不再回應就重啟；0＝關
on_thread_error = "log"         # Python 執行緒裡沒接住的例外："log" 或 "crash"
cleartext_hosts = []            # 除了 127.0.0.1／localhost 之外，WebView／Java HTTP 可用明文 HTTP 連的主機
permissions = []                # 另外要的 Android 權限，例如 ["android.permission.CAMERA"]
min_sdk = 33                    # APK 能裝的最低 Android API level（預設 33＝Android 13）
target_sdk = 36                 # 預設 36＝Android 16
```

**同一台裝置裝兩支以上這類應用程式時，每支的 `ui_port` 要不一樣。** 所有應用程式共用 127.0.0.1，而 starter、教學和範例用的都是 8000。
改 `ui_port` 時，你的程式自己聽的埠也要一起改，也就是 starter 裡的 `PORT = 8000`。

如果應用程式啟動時埠已經被佔用，範本就不會啟動你的程式，因為綁不到埠只會一直崩潰。
這時畫面會顯示 `Port 8000 is already used by another app on this device`，不會顯示別支應用程式的網頁。logcat 的 `CelPort` 標籤也會寫。logcat 是 Android 的系統 log。埠空出來之後，它會自己啟動。

debug 簽章金鑰放在 `<專案>/.kahlali-build/debug.keystore`，請保留它。這樣之後打包的 APK 才能蓋過之前裝的版本。簽章金鑰不同時，Kahlali 會拒絕更新。

正式版的打包：`--release --keystore F --key-alias A --store-pass-file F`。路徑相對於專案，密碼從檔案讀。
第一次用 `--release` 打包時，會從 Google Maven 再下載 Android lint（`com.android.tools.lint:lint-gradle`）。正式版打包時的 lintVital 檢查要用到它，debug 打包用不到。下載後會留在快取 volume 裡。所以一台只打包過 debug 版的機器，第一次打正式版時仍然要能連網。

## 範本給你的 APK 長這樣

```
MainActivity      畫面：ui_port>0 → WebView 開 http://127.0.0.1:<ui_port>/；0 → 狀態文字（執行中，或已停與原因）
AppService        前景服務（specialUse）；開畫面時啟動
KeepAliveService  Kahlali 保活約定：action com.coreedgelab.cel.action.KEEP_ALIVE，CelShell 綁它拉高優先度
PyRunner          在背景執行緒跑 [python].entry（module:function）；上面兩個服務誰先起來都會啟動它，一個行程只跑一份
                  進入點結束／丟例外 → on_exit="crash" 讓行程崩潰，Kahlali 依退避規則拉回
Watchdog          存活偵測（下一節）；在 Java 執行緒跑，Python 卡死時照樣有作用
cel_port       Python：app_dir()／cache_dir()／is_android()／celshell()／battery_temp_c()／bind_cel_service()
                  alive()（存活回報）／restart_info()（Kahlali 拉回時給的訊息）／last_exit_info()（標準 Android 的上次結束原因）
                  native_lib_dir()／package_name()／android_context()；celshell() 另有 login()／login_from_file()／status()
manifest          INTERNET、<queries> CelShell；WebView 與 Java HTTP 的明文只放行 127.0.0.1／localhost（＋你列的 cleartext_hosts）
```

stdout 和 stderr 會進 logcat，標籤是 `python.stdout`／`python.stderr`。程式碼以原樣的 .py 打包，所以 traceback 看得到你的行號。
這也表示**拿到 APK 的人讀得到你的 Python 原始碼**，請不要把密碼、金鑰寫在裡面。

`cleartext_hosts` 管的是 WebView 和 Java 的 HTTP。Python 自己開的連線，例如 `urllib` 這類直接用 socket 的連線，**不受它限制**。
對沒有列出的主機，用 Python 連明文 HTTP 會通，用 Java 的 `HttpURLConnection` 連會被擋。這是在 x86 測試容器上實測的。Android 文件也寫明[不期待 Socket API 遵守這個設定](https://developer.android.com/guide/topics/manifest/application-element#usesCleartextTraffic)。
所以系統不會擋下明文的上報。要不要用 HTTPS，由你自己把關。

## 程式卡住：存活偵測

Kahlali 看的是行程：行程結束了，Kahlali 就重新啟動它。可是 Python 卡住時，行程還在，畫面和通知也都還在，Kahlali 看不出有問題。

所以範本提供三種檢查，在 `cel-app.toml` 的 `[android]` 裡設定。查到問題時，範本會讓行程崩潰，Kahlali 再依一般崩潰的規則重新啟動它。

- `alive_timeout_s`，預設 60。你的程式第一次呼叫 `cel_port.alive()` 之後，超過這麼多秒沒有再呼叫，就崩潰並重新啟動。**一次都沒呼叫，就不檢查。** 設 0 是關閉；範圍是 10 到 86400。
- `ui_watchdog_s`，預設 0（關閉）。`ui_port` 的網頁（`GET http://127.0.0.1:<ui_port>/`）有回應過一次之後，連續這麼多秒都沒有任何回應，就崩潰並重新啟動。範圍是 10 到 86400。
- `on_thread_error`，預設 `"log"`。這是 Python 執行緒裡有沒人接住的例外時怎麼處理。`"log"` 是照 Python 預設印出 traceback，那條執行緒就結束了，其他照常執行。`"crash"` 是崩潰並重新啟動。

```python
import cel_port

while True:
    cel_port.alive()          # 每一輪、每個可能很久的步驟之後都呼叫；很便宜，Linux 上什麼都不做
    do_work()
    time.sleep(5)
```

使用時要注意：

- **放對地方。** 請放在真正做事的迴圈裡。另外開一條執行緒專門呼叫 `alive()`，等於把檢查關掉。有好幾個迴圈時，放在最不能停的那一個。
- **秒數要比最慢的正常步驟還長**，包括 DNS 查詢、網路逾時、處理大檔案。設得太短，網路一慢就會變成一直崩潰。連續崩潰一樣會退避、冷卻，次數夠多時會讓整台設備重新開機。
- 計時只算這個行程真的在跑的時間（單調時鐘）。改系統時間、裝置休眠、整個行程被暫停，都不算在內。
- 看門狗在 Java 這一側。所以 Python 死鎖、無限迴圈、C 程式抓著 GIL 不放，都照樣會觸發。GIL 是 Python 的全域直譯器鎖：只有拿著它的執行緒能執行 Python 程式碼。
- `ui_watchdog_s` 只看「有沒有回應」。404、500、轉址都算有回應；回得慢但在秒數內也算。網頁打開時，伺服器必須還能接第二條連線。如果伺服器是單執行緒又保持連線（keep-alive），或一個請求就會卡住整個伺服器，就不要開這項。
- `on_thread_error = "crash"` 涵蓋 `threading.Thread` 裡沒人接住的例外。以下**不涵蓋**，要在程式裡自己接：
  - `ThreadPoolExecutor`，例外會留在 future 裡。
  - asyncio 的 task，例外會留在 task 裡。不過 `asyncio.run()` 的主協程丟出的例外會一路傳到進入點，照 `on_exit` 處理。
  - 網頁伺服器處理單一請求時的例外。
  - `SystemExit`。
- C 程式碼（例如原生套件）一次抓著 GIL 超過 10 秒時，Android 執行期也可能讓程式崩潰。log 會是 `PyObject.finalize() timed out after 10 seconds`，發生在 Java 這一側剛好要回收 Python 物件的時候。這跟上面三種檢查無關，我們在 x86 測試容器上遇過。長時間的運算請分段，或改用會放開 GIL 的函式。
- 還是偵測不到的情況：程式在第一次 `alive()` **之前**就卡住、網頁伺服器一開始就沒起來，以及程式照樣呼叫 `alive()`，但算出來的結果是錯的。
- **除錯時請關掉。** Python 除錯器（pdb、debugpy）停在中斷點時，看門狗不知道，會當成程式卡住。除錯前，把 `alive_timeout_s` 和 `ui_watchdog_s` 設成 0，再重新打包。
- 原因看得到。logcat（標籤 `CelPort`）和殺程序紀錄（`GET /api/v1/kills`，`am_crash` 的 `message`）會寫 `Python has not reported for 60 s (cel_port.alive(), alive_timeout_s = 60)` 或 `no answer from the app's web page ...`。

`on_exit = "stop"` 的意思是「結束了就停著」。它不會崩潰，**Kahlali 也不會重新啟動它**，存活偵測也跟著停止。要一直執行的程式，請用預設的 `"crash"`。

## 沒有畫面的程式：背景角色

Kahlali 可以同時管理多支應用程式。一支在前景（foreground），有畫面；其他的在背景（background），不開畫面。背景的應用程式由 CelShell 綁定 `KeepAliveService` 來啟動，並維持它持續執行。

這個範本兩種角色都能用。在背景角色下，你的進入點由那個綁定啟動。崩潰、被殺、容器重新啟動之後，它都會再執行。之後就算打開畫面，也不會多跑一份。這是在 x86 測試容器上實測的。

背景角色沒有 `cel.restart_reason`，所以 `cel_port.restart_info()` 是 `None`。
在解除鎖定（預設設定）時，背景應用程式只在設備開機或容器啟動時被帶起來一次。所以剛設成背景角色時，要等下一次啟動。之後崩潰或被殺時，會被重新啟動。

## 選 Chaquopy 的理由（2026-11-12 以官方來源查證）

我們比較了四種在 Android 上執行 Python 的工具：

- **Chaquopy 17.2（我們選的），MIT 授權。** 它是 Gradle 外掛，產生的是一般的 Android 專案。支援 Python 3.10–3.15、minSdk 24，以及 arm64-v8a／x86_64。移植包的範本預設只支援 API 33 以上（`min_sdk`）。它**有預先編好的原生套件**，例如 numpy、opencv、scipy、pandas，不需要 NDK。它可以直接跟 Java 混用，也能呼叫 Kahlali 的 AIDL stub。對既有的 Linux 程式改動最少：不用換 UI 框架，程式碼原樣打包。
- **BeeWare Briefcase 0.4.x，BSD-3-Clause 授權。** 要用 Toga UI 重寫畫面。適合從頭做跨平台的圖形介面程式。
- **python-for-android／Buildozer，MIT 授權。** 綁定 Kivy（或 webview bootstrap），還要自己編 recipe，建置時間長。適合已經在用 Kivy 的專案。
- **CPython 官方 Android 版（3.13 起提供），PSF 授權。** 只能嵌入使用（JNI＋libpython）。官方文件自己也建議應用程式開發者改用上面這些較高階的工具。

numpy 和 opencv 的 Android 原生版本，在 **Python 3.10** 上最齊全。opencv-python 4.5.1.48 只有 cp310，numpy 1.26.2 則到 cp313。所以打包映像固定用 3.10。來源和快照見 [THIRD_PARTY.md](../THIRD_PARTY.md)。

選 3.10 的代價，請先知道：

- **Python 3.10 的上游支援已在 2026-10-01 結束**（[Python 官方時程](https://devguide.python.org/versions/)），之後沒有安全更新。我們仍然以它為預設，是因為換新版會失去 opencv、scipy 這些原生套件。如果你用不到這些套件，可以[換 Python 版本](#換-python-版本)。
- **使用 16 KB 記憶體頁的主機**（`getconf PAGESIZE` 印出 `16384`）：Chaquopy 本身支援，但[既有的 Android 原生 wheel 有許多會載入失敗，建議用 Python 3.13 以上](https://chaquo.com/chaquopy/doc/current/changelog.html)。這是 17.0.0 版的說明，2024-10-13 以前編的都不行，見[維護者說明](https://github.com/chaquo/chaquopy/issues/1171)。我們沒有在這種主機上驗證過原生套件。
- **只提供 sdist（原始碼包）的套件裝不起來。** Chaquopy 17 起 pip 會用 `--only-binary`（[說明](https://chaquo.com/chaquopy/doc/current/changelog.html)），所以就算是純 Python 套件，PyPI 上也要有 wheel 才行。你列的套件所依賴的套件也一樣。

## 社群版包含什麼

範本和檢查器是照 Kahlali 社群版（community edition，容器版 v0.1）寫的。

- **社群版有的**：監督你交給 Kahlali 管理的應用程式並在出問題時自動恢復、上傳後鎖定、CelShell 本機 REST API（`/api/v1`，其中公開端點 `status/summary` 不用登入）、Camera2（外接 UVC 相機），以及 Android 標準 API。
- **社群版沒有，要談合作案的**：序列埠、GPIO、I2C／SPI 等周邊 IO。檢查器遇到這些會直接標出來。
- Qt（androiddeployqt）和「網頁＋原生 daemon」的範本，排在 v0.2。

## Android SDK 授權

見[快速開始第 3 步](#3-接受-google-的-android-sdk-授權只要一次)。簡單說，Google 的授權要由你自己互動接受，打包工具不會替你接受。
Gradle 外掛自動下載 SDK 元件的功能已經關閉。會安裝哪些元件，全部列在 `builder/versions.env`。

## 改產品名

Java 套件名、APK 裡的 Python 輔助模組名、專案設定檔名，都只在根目錄的 [`brand.toml`](../brand.toml) 設定。

要改名，依序做：

1. 改 `brand.toml`。
2. 執行 `python3 tools/apply-brand.py`。它會改寫文件、範例、測試，並搬動 runtime 模組的目錄。
3. 執行 `./tests/run-all.sh`（含 `--check`）。
4. 執行 `./kahlali-build …`。打包映像會自動重建。

## 授權

- 本 repo 的範本、檢查器、打包腳本、範例和文件採用 **Apache License 2.0**，Copyright (C) 2026 Hsin-Hsien Lee。見 [LICENSE](../LICENSE)、[NOTICE](../NOTICE)。
  你用範本產生的應用程式是你的。範本程式碼可以放進閉源產品，只要保留授權聲明。
- 第三方工具各有各的授權，**不包含在本 repo 裡**，會在你這端下載：Chaquopy（MIT）、Gradle（Apache-2.0）、Android SDK（Google 的 Android SDK License，由你自己接受）、OpenJDK（GPLv2＋Classpath Exception，Ubuntu 套件）、CPython（PSF）。版本和 SHA-256 見 [THIRD_PARTY.md](../THIRD_PARTY.md)。
- 你用 pip 裝進 APK 的套件，各自依它們的授權。正式上線前請自己確認。
- Android 是 Google LLC 的商標；Docker 是 Docker, Inc. 的商標。Kahlali 以 Android 開放原始碼專案（AOSP）為基礎。其他名稱屬於各自的擁有者，只用來指明本工具搭配的軟體，不表示任何隸屬或背書關係。見 [TRADEMARK.md](https://github.com/kahlali/kahlali-container/blob/main/TRADEMARK.md)。

## 需求

- 檢查器：Python 3.8 以上，只用標準庫。
- 打包：x86_64 Linux、macOS 或 Windows WSL2 上的 Docker，不含 ARM 的 Linux，見[支援的打包主機](#支援的打包主機)。Docker 約需 4 GB 記憶體。x86_64 最快；Apple silicon 要用模擬（`--platform linux/amd64`），慢很多。
- 磁碟：映像約 0.9 GB，快取 volume（SDK＋Gradle＋Chaquopy）約 1.3 GB，建置時另外約 1 GB。這是 2026-11-14 在 x86_64 上實測的；`./kahlali-build doctor` 會檢查。
- 網路：第一次打包要連得到 dl.google.com、services.gradle.org、Google Maven、Maven Central、Gradle Plugin Portal、chaquo.com（原生套件）、PyPI。第一次 `--release` 時要再連一次 Google Maven（Android lint）。建映像還要連 Docker Hub 和 Ubuntu archive。proxy 見[在 proxy 後面](#在-proxy-後面)。

## 測試

```sh
./tests/run-all.sh                                         # 離線：檢查器、runtime 輔助模組、proxy 轉換、doctor（假 docker）＋改名一致性檢查
./tests/smoke-build.sh --accept-android-sdk-licenses     # 用 Docker 完整打包教學範例（第一次要你互動接受授權）
```

存活偵測測試裡 Java 的部分，需要 PATH 上有 JDK；沒有的話會略過。

## 換 Python 版本

打包映像用 Ubuntu 22.04 的 Python 3.10，當作 Chaquopy 建置時的直譯器。Chaquopy 要求這個版本的主、次版號跟應用程式一致。

如果你要用 3.12 之類的版本：

1. 把 `builder/versions.env` 的 `BASE_IMAGE` 換成內建該版本的基底映像，例如 `ubuntu:24.04` 是 3.12。
2. 把 `BUILD_PYTHON_VERSION` 改成同一版。
3. 再跑 `./kahlali-build …`，打包映像會自動重建。

注意原生套件的問題，例如 opencv 只有 cp310。請先用檢查器的 `--python 3.12` 跑一次，看依賴表。

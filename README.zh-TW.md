<p align="center"><img src="docs/assets/kahlali-logo.svg" width="120" alt="Kahlali"></p>

# Kahlali 移植包 v0.1（Python）：把 Linux 上的程式變成 Android 應用程式

[English](README.md)

你在 Linux 上有一支 Python 程式，可能是透過網路讀感測器資料、定時上報、一個小網頁，或在設備端做運算。這個移植包幫你把它打包成 APK，也就是 Android 應用程式的安裝檔，再交給 Kahlali 管理。

在 Kahlali 主控台上傳 APK、按一下鎖定之後：

- 設備一開機，你的程式就會執行。
- 程式結束、崩潰或被殺掉時，Kahlali 會重新啟動它。
- 螢幕固定顯示它的畫面。容器版的螢幕是虛擬的，要在電腦上用 scrcpy 看；scrcpy 是把 Android 畫面顯示在電腦視窗裡的工具。

如果你熟悉 Linux，這相當於 systemd 的 `Restart=always`，再加上把螢幕固定在這個程式上的 kiosk 模式。

我們不替你改程式。我們給你一個移植檢查器，列出搬到 Android 上要改的地方；還有 Python 專案範本、容器化的打包環境，以及教學範例。Android 工具鏈跑在容器裡，所以你不用裝 JDK，也不用裝 Android SDK。

## 快速開始

你需要 x86_64 Linux、macOS 或 Windows 10/11 加 WSL2 上的 Docker，Docker 要有約 4 GB 記憶體。另外要有 git，以及給檢查器用的 Python 3.8 以上。

首先，取得移植包。請 clone 到家目錄底下，你的專案也放在家目錄：

```sh
git clone https://github.com/kahlali/kahlali-porting-kit.git kahlali-porting-kit
cd kahlali-porting-kit
```

接著，用 `./kahlali-build doctor examples/cpu-temp-dash/kahlali` 檢查這台機器。它會列出常見會卡住你的地方，請先修好標 ✗ 的項目。

然後，由你自己接受 Google 的 Android SDK 授權，只要一次。同一次執行也會把教學範例打包好。請在終端機裡執行，因為要互動回答：

```sh
./kahlali-build --accept-android-sdk-licenses examples/cpu-temp-dash/kahlali
```

APK 會放在 `examples/cpu-temp-dash/kahlali/dist/`。之後每次打包，只要 `./kahlali-build examples/cpu-temp-dash/kahlali`。

最後，在 Kahlali 主控台打開 應用 › 受管應用程式，上傳 APK 並鎖定。主控台把交給 Kahlali 管理的應用程式叫做「受管應用程式」。

換成你自己的程式時：先跑 `./bin/kahlali-port-check path/to/your-linux-app`，看哪些地方要改。再用 `./kahlali-build --init myapp` 產生 `cel-app.toml`，然後 `./kahlali-build myapp` 打包出 `myapp/dist/*.apk`。

每一步的完整說明見[詳細說明](docs/details.zh-TW.md#快速開始)，也包括 CI、不能連網的機器和更新移植包。

## 主要限制

- **程式卡住。** Kahlali 看得到程式結束。程式卡住但沒有結束時，要你的工作迴圈呼叫 `cel_port.alive()` 才偵測得到。見[程式卡住：存活偵測](docs/details.zh-TW.md#程式卡住存活偵測)。
- **打包主機。** ARM 的 Linux 不能打包。Apple silicon 走模擬，比 x86_64 慢好幾倍。見[支援的打包主機](docs/details.zh-TW.md#支援的打包主機)。
- **SDK 授權。** Google 的 Android SDK 授權要由你自己接受，打包工具不會替你接受。
- **第一次執行。** 需要網路，以及約 3.2 GB 磁碟，另外留 5 GB 餘裕。見[需求](docs/details.zh-TW.md#需求)和[在 proxy 後面](docs/details.zh-TW.md#在-proxy-後面)。
- **Python 3.10。** 打包映像用 3.10，因為 opencv、scipy 在這一版有 Android 原生版本。3.10 的上游支援已在 2026-10-01 結束。見[選 Chaquopy 的理由](docs/details.zh-TW.md#選-chaquopy-的理由2026-11-12-以官方來源查證)。
- **原始碼讀得到。** 拿到 APK 的人讀得到你的 Python 原始碼，請不要把密碼、金鑰寫在裡面。
- **同一台裝多支應用程式。** 同一時間只有一支在前景顯示，其他的在背景執行，一樣受到監督。每支的 `ui_port` 要不一樣。見[專案檔](docs/details.zh-TW.md#專案檔)。
- **社群版。** 不含序列埠、GPIO、I2C／SPI 等周邊 IO，這些要談合作案。見[社群版包含什麼](docs/details.zh-TW.md#社群版包含什麼)。

## 看更多

- [詳細說明](docs/details.zh-TW.md)：這一頁沒寫的內容都在這裡。
- [你會拿到什麼](docs/details.zh-TW.md#你會拿到什麼)：檢查器、範本、打包環境、教學範例。
- [開發機](docs/details.zh-TW.md#開發機)與實測的打包時間。
- [環境檢查：doctor](docs/details.zh-TW.md#環境檢查doctor)
- [專案檔](docs/details.zh-TW.md#專案檔)（`cel-app.toml`）與[範本給你的 APK 長這樣](docs/details.zh-TW.md#範本給你的-apk-長這樣)
- [沒有畫面的程式](docs/details.zh-TW.md#沒有畫面的程式背景角色)
- [教學](docs/tutorial-python.zh-TW.md)：完整流程，也示範程式被 kill 之後自動重新啟動。
- [改產品名](docs/details.zh-TW.md#改產品名)、[測試](docs/details.zh-TW.md#測試)、[換 Python 版本](docs/details.zh-TW.md#換-python-版本)

## 授權

Apache License 2.0，Copyright (C) 2026 Hsin-Hsien Lee。見 [LICENSE](LICENSE)、[NOTICE](NOTICE)。你用範本產生的應用程式是你的。
第三方工具不包含在本 repo 裡，會在你這端下載，見[授權](docs/details.zh-TW.md#授權)和 [THIRD_PARTY.md](THIRD_PARTY.md)。
Android 是 Google LLC 的商標；Docker 是 Docker, Inc. 的商標。見 [TRADEMARK.md](https://github.com/kahlali/kahlali-container/blob/main/TRADEMARK.md)。

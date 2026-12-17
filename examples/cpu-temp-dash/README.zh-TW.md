# cpu-temp-dash（教學範例）

[English](README.md)

讀 CPU 溫度、定時 HTTP 上報、提供一個小網頁。原創程式，Apache-2.0。

| 目錄／檔案 | 內容 |
|---|---|
| `linux/` | Linux 原版：`cputemp.py`＋systemd unit（root、80 埠、/var、寫死 IP、GPIO LED） |
| `kahlali/` | 搬到 Kahlali 的版本：`src/cputemp_dash/`（改動處標 `PORT:`，展示 Kahlali 拉回的部分標 `KAHLALI:`）＋`cel-app.toml`；Linux 上也能跑 |
| `port-check-linux.md`／`.en.md` | 對 `linux/` 跑檢查器的報告（阻擋 2、要改 8） |
| `port-check-kahlali.md` | 對 `kahlali/` 跑的報告（0） |

Kahlali 版的網頁每秒更新、不重新載入，顯示：

- 現在時間、啟動時間、已執行多久；
- **This start（from Kahlali）**：Kahlali 放在啟動 intent 的 `cel.restart_reason`／`cel.restart_count`（`cel_port.restart_info()`）。在一般 Linux 或 Android 上會寫明不在 Kahlali 上；
- **Last exit（standard Android, not Kahlali）**：Android 記錄的上次結束原因（`cel_port.last_exit_info()`），任何 Android 裝置都有；
- 「Simulate crash #N」：按過幾次、什麼時候，以及最近幾次啟動。存在應用程式私有目錄的 `history.json`，重啟後還在。

`cel-app.toml` 打開了兩個存活偵測：`alive_timeout_s`（`report_loop()` 呼叫 `cel_port.alive()`）與 `ui_watchdog_s`（網頁要一直有回應）。

打包方式不變：`./kahlali-build examples/cpu-temp-dash/kahlali`（教學第 5 節）。

步驟見 [docs/tutorial-python.zh-TW.md](../../docs/tutorial-python.zh-TW.md)。

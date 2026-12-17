# cpu-temp-dash (tutorial sample)

[繁體中文](README.zh-TW.md)

Reads the CPU temperature, reports it over HTTP on a timer and serves a small web page. Original code, Apache-2.0.

| Directory / file | Contents |
|---|---|
| `linux/` | The original Linux program: `cputemp.py` + a systemd unit (root, port 80, /var, a hard-coded IP, a GPIO LED) |
| `kahlali/` | The version ported to Kahlali: `src/cputemp_dash/` (changes marked `PORT:`, parts that show Kahlali bringing the app back marked `KAHLALI:`) + `cel-app.toml`; it still runs on Linux |
| `port-check-linux.en.md` / `port-check-linux.md` | Checker report for `linux/` in English / Chinese (2 blockers, 8 changes) |
| `port-check-kahlali.md` | Checker report for `kahlali/` (0 findings; Chinese, the default report language) |

The page of the Kahlali version shows, and updates every second without reloading:

- the time now, when the program started and how long it has been running;
- **This start (from Kahlali)**: the `cel.restart_reason` / `cel.restart_count` that Kahlali put in the intent
  (`cel_port.restart_info()`). On plain Linux or Android it says that this is not Kahlali;
- **Last exit (standard Android, not Kahlali)**: the last process exit reason Android recorded
  (`cel_port.last_exit_info()`), which any Android device has;
- "Simulate crash #N": how many times it was pressed, when, and the latest starts. They are kept in `history.json` in
  the app's private directory, so they are still there after a restart.

Two liveness checks are on in `cel-app.toml`: `alive_timeout_s` (`report_loop()` calls `cel_port.alive()`) and
`ui_watchdog_s` (the page must keep answering).

Packaging is the same as before: `./kahlali-build examples/cpu-temp-dash/kahlali` (tutorial, section 5).

Step by step: [docs/tutorial-python.md](../../docs/tutorial-python.md).

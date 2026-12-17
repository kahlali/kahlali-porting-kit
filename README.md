<p align="center"><img src="docs/assets/kahlali-logo.svg" width="120" alt="Kahlali"></p>

# Kahlali Porting Kit v0.1 (Python): turn a Linux program into an Android app

[繁體中文](README.zh-TW.md)

You have a Python program running on Linux. It might read sensor data over the network, send reports, serve a small web page or do processing on the device. This kit packages it as an APK, the file an Android app is installed from, so that Kahlali can manage it.

Upload the APK in the Kahlali console and lock it. After that:

- your program starts when the device boots;
- when it ends, crashes or is killed, Kahlali restarts it;
- its screen stays in front. On the container edition the screen is virtual: you see it on your computer with scrcpy, a tool that shows an Android screen in a window.

If you know Linux: this is like systemd `Restart=always`, plus a kiosk mode that keeps the screen on this program.

We do not rewrite your program. We give you a porting checker that lists what does not carry over to Android, a Python project template, packaging in a container, and a tutorial sample. The Android toolchain runs inside the container, so you install no JDK and no Android SDK.

## Quick start

You need Docker on x86_64 Linux, macOS or Windows 10/11 with WSL2, with about 4 GB of memory for Docker. You also need git, and Python 3.8+ for the checker.

First, get the kit. Clone it under your home directory, and keep your projects there too:

```sh
git clone https://github.com/kahlali/kahlali-porting-kit.git kahlali-porting-kit
cd kahlali-porting-kit
```

Next, check this machine with `./kahlali-build doctor examples/cpu-temp-dash/kahlali`. It lists the common things that would stop you. Fix the ✗ items first.

Then accept Google's Android SDK licenses yourself, once. The same run builds the tutorial APK. Run it in a terminal, because the questions are interactive:

```sh
./kahlali-build --accept-android-sdk-licenses examples/cpu-temp-dash/kahlali
```

The APK ends up in `examples/cpu-temp-dash/kahlali/dist/`. After this, `./kahlali-build examples/cpu-temp-dash/kahlali` is all a build takes.

Finally, in the Kahlali console, open Apps > Managed app, upload the APK and lock it. The console calls an app you hand over to Kahlali a managed app.

For your own program: run `./bin/kahlali-port-check --lang en path/to/your-linux-app` to see what to change. Then `./kahlali-build --init myapp` creates a `cel-app.toml`, and `./kahlali-build myapp` builds `myapp/dist/*.apk`.

Each step is explained in [the details](docs/details.md#quick-start), including CI, offline machines and updating the kit.

## Main limits

- **Stuck programs.** Kahlali notices a program that ended. A program that is stuck but has not ended is only noticed if your work loop calls `cel_port.alive()`. See [Stuck programs](docs/details.md#stuck-programs-liveness-checks).
- **Build hosts.** Linux on ARM cannot build. Apple silicon builds under emulation, several times slower than x86_64. See [Supported build hosts](docs/details.md#supported-build-hosts).
- **SDK licenses.** You accept Google's Android SDK licenses yourself. The kit never accepts them for you.
- **First run.** It needs the network and about 3.2 GB of disk, plus 5 GB of headroom. See [Requirements](docs/details.md#requirements) and [Behind a proxy](docs/details.md#behind-a-proxy).
- **Python 3.10.** The builder uses 3.10 because opencv and scipy have Android builds there. Upstream support for 3.10 ended on 2026-10-01. See [Why Chaquopy](docs/details.md#why-chaquopy-checked-against-official-sources-2026-11-12).
- **Your source is readable.** Anyone who has the APK can read your Python source. Keep passwords and keys out of it.
- **Several apps on one device.** Only one is shown in the foreground. The others run in the background and are supervised the same way. Each one needs its own `ui_port`. See [Project file](docs/details.md#project-file).
- **Community edition.** Serial ports, GPIO, I2C/SPI and other peripheral IO are not included; they are partner projects. See [What the community edition includes](docs/details.md#what-the-community-edition-includes).

## Learn more

- [Details](docs/details.md): everything this page leaves out, in one place.
- [What you get](docs/details.md#what-you-get): the checker, the template, the builder and the sample.
- [Development machine](docs/details.md#development-machine) and measured build times.
- [Checking your machine: doctor](docs/details.md#checking-your-machine-doctor)
- [Project file](docs/details.md#project-file) (`cel-app.toml`) and [what the template APK contains](docs/details.md#what-the-template-apk-contains)
- [Programs without a screen](docs/details.md#programs-without-a-screen-background-role)
- [Tutorial](docs/tutorial-python.md): the full walk-through, including the automatic restart after a kill.
- [Renaming](docs/details.md#renaming), [Tests](docs/details.md#tests), [Changing the Python version](docs/details.md#changing-the-python-version)

## License

Apache License 2.0, Copyright (C) 2026 Hsin-Hsien Lee. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The apps you build are yours.
Third-party tools are not included in this repository; they are downloaded to your own machine; see [License](docs/details.md#license) and [THIRD_PARTY.md](THIRD_PARTY.md).
Android is a trademark of Google LLC. Docker is a trademark of Docker, Inc. See [TRADEMARK.md](https://github.com/kahlali/kahlali-container/blob/main/TRADEMARK.md).

# 第三方工具／Third-party tools

本 repo **不含**任何第三方程式碼或二進位。下面這些在**使用者端**由打包環境從官方來源下載；各自授權。
This repository contains **no** third-party code or binaries. The tools below are downloaded on the user's machine from
their official sources by the packaging environment; each keeps its own license.

查證日期／Checked: 2026-11-12. 實測建置（x86_64 Linux 主機）用的版本與 SHA-256 / versions and SHA-256 from the test build (x86_64 Linux host):

| 工具 Tool | 版本 Version | 授權 License | 來源 Source | SHA-256 / 備註 |
|---|---|---|---|---|
| Ubuntu base image | 22.04 | various (Ubuntu) | Docker Hub `ubuntu:22.04` | `74b12b11ffa550fba1929ad4d8d16533c34f6612728469671afba1b03b66881c` (manifest digest at build time; tag moves) |
| OpenJDK (Ubuntu pkg `openjdk-17-jdk-headless`) | 17.0.21 | GPL-2.0 with Classpath Exception | Ubuntu archive | apt-verified |
| Python (Ubuntu pkg `python3`) — Chaquopy build interpreter | 3.10.12 | PSF-2.0 | Ubuntu archive | apt-verified |
| tomli (Ubuntu pkg `python3-tomli`) | 1.2.x | MIT | Ubuntu archive | apt-verified |
| Gradle | 9.4.1 | Apache-2.0 | https://services.gradle.org/distributions/gradle-9.4.1-bin.zip | `2ab2958f2a1e51120c326cad6f385153bb11ee93b3c216c5fccebfdfbb7ec6cb` (checked in Dockerfile) |
| Android command-line tools | 15859902 | Android SDK License (accepted by the user) | https://dl.google.com/android/repository/commandlinetools-linux-15859902_latest.zip | `4e4c464f145a7512b57d088ac6c278c03c9eea610886b35a5e0804e74eedf583` (checked by cel_build.py) |
| Android SDK Platform 36, Build-Tools 36.0.0, Platform-Tools 37.0.1 | — | Android SDK License | `sdkmanager` / Android Gradle plugin (Google repository) | verified by sdkmanager |
| Android Gradle plugin | 9.2.1 | Apache-2.0 | Google Maven | `gradle-9.2.1.jar` `582e85078b60eb80669223b34b58200ba034654b2edb1cf9621e62fde7dfc0a3` |
| Chaquopy Gradle plugin | 17.2.0 | MIT (Copyright Chaquo Ltd and contributors) | Maven Central `com.chaquo.python:gradle` | `gradle-17.2.0.jar` `c2a057a7aaa8946400f75f9d3c7400ec92b9833c7101605c47c25af02799ed16` |
| Chaquopy Python runtime (CPython 3.10.22 for Android) | 3.10.22-0 | PSF-2.0 (CPython) + MIT (Chaquopy) | Maven Central `com.chaquo.python:target` | arm64-v8a `0598a69c6d0cb24b70770168487af9965814ec93a2ac752a019c6a154110e4b9`; x86_64 `9a2ce45d207d5e90a8e017e228e154c4d9fd64d56da5f5a24f0c4feb377b13a4`; stdlib-pyc `a787f604f3320825e15914bc789d10fec5703921c5a645bf0a4c866332100eb9` |
| pip packages you list | — | each package's own | PyPI; native builds from https://chaquo.com/pypi-13.1/ | your responsibility before shipping |

這些也會被打進你的 APK（隨 APK 散布的是你）：Chaquopy runtime（MIT）、CPython 3.10 與它內含的 OpenSSL／SQLite／libffi 等（各自授權，見 CPython 授權文件）、你 pip 裝的套件。
These end up inside your APK (you distribute them): the Chaquopy runtime (MIT), CPython 3.10 and the libraries it bundles
(OpenSSL, SQLite, libffi, ... each under its own license, see CPython's license document), and the pip packages you add.

## 選工具的查證來源／Sources for the toolchain choice

- Chaquopy versions (17.2: Python 3.10–3.15, AGP 7.3–9.5, minSdk 24): https://chaquo.com/chaquopy/doc/current/versions.html
- Chaquopy Android guide (default Python 3.10; build Python major.minor must match; ABIs; stdout/stderr → Logcat): https://chaquo.com/chaquopy/doc/current/android.html
- Chaquopy license (MIT): https://github.com/chaquo/chaquopy/blob/master/LICENSE.txt
- Chaquopy native package repository (numpy 1.26.2 up to cp313; opencv-python 4.5.1.48 cp310 only): https://chaquo.com/pypi-13.1/
- CPython "Using Python on Android" (embedded only; recommends Briefcase, Buildozer, Chaquopy, …): https://docs.python.org/3/using/android.html
- BeeWare Briefcase 0.4.7, BSD-3-Clause: https://pypi.org/project/briefcase/
- python-for-android 2026.5.9, MIT: https://pypi.org/project/python-for-android/
- Android command-line tools checksum: https://developer.android.com/studio#command-line-tools-only
- Gradle checksum: https://services.gradle.org/distributions/gradle-9.4.1-bin.zip.sha256

- Python 3.10: upstream support ended 2026-10-01 (checked 2026-11-25): https://devguide.python.org/versions/
- Chaquopy 17: pip runs with `--only-binary` (no sdists); 16 KB pages supported by Chaquopy itself, many existing Android wheels fail to load there (checked 2026-11-25): https://chaquo.com/chaquopy/doc/current/changelog.html , https://github.com/chaquo/chaquopy/issues/1171

Note (2026-11-12): `sdkmanager` now prints a deprecation warning pointing to the new "Android CLI" (`android sdk`).
It still works; switching is a v0.2 item.

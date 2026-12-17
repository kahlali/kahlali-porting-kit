#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Builds the tutorial example APK end to end (needs Docker and network). First run: pass
# --accept-android-sdk-licenses and answer Google's SDK licenses yourself.
set -e
cd "$(dirname "$0")/.."
./kahlali-build "$@" examples/cpu-temp-dash/kahlali
ls -l examples/cpu-temp-dash/kahlali/dist/

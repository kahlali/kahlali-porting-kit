#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Offline tests (no Docker, no device, no network): checker, runtime helper, brand, and kahlali-build doctor
# (tests/test_doctor.py runs doctor against a fake PATH with docker/curl shims).
set -e
cd "$(dirname "$0")/.."
python3 tools/apply-brand.py --check
python3 -m unittest discover -s port_check/tests "$@"
python3 -m unittest discover -s tests -p 'test_*.py' "$@"

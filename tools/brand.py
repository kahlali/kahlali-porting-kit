# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Load brand.toml (kit root). Shared by the checker, the builder and apply-brand.py. Stdlib only, Python 3.8+."""
import os
import re
from pathlib import Path

KEYS = ("java_package", "runtime_module", "app_config")
DEFAULTS = {"java_package": "com.coreedgelab.cel.port", "runtime_module": "cel_port",
            "app_config": "cel-app.toml"}
_LINE = re.compile(r'^\s*([a-z_]+)\s*=\s*"([^"]*)"\s*(#.*)?$')
_VALID = {
    "java_package": re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+"),
    "runtime_module": re.compile(r"[a-z_][a-z0-9_]*"),
    "app_config": re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.toml"),
}


def parse(text):
    out = {}
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def find(start=None):
    """brand.toml path: $CEL_BRAND_FILE, else walk up from `start` (default: this file)."""
    env = os.environ.get("CEL_BRAND_FILE")
    if env:
        return Path(env)
    p = Path(start or __file__).resolve()
    for d in [p] + list(p.parents):
        if (d / "brand.toml").is_file():
            return d / "brand.toml"
    return None


def load(path=None, start=None):
    path = Path(path) if path else find(start)
    b = dict(DEFAULTS)
    if path and path.is_file():
        b.update(parse(path.read_text(encoding="utf-8")))
    for k in KEYS:
        if not _VALID[k].fullmatch(b[k]):
            raise ValueError(f"brand.toml: {k} = {b[k]!r} is not valid")
    return b

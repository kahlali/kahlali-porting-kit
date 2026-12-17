# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""kahlali-port-check: find Linux-only habits in a Python project before turning it into an APK for Kahlali.

  kahlali-port-check PATH [--lang zh|en] [--json out.json] [--md out.md] [--python 3.10] [--abi arm64-v8a ...]
                         [--fail-on blocker|change|never] [--include-comments]

Exit code: 0 = nothing at/above --fail-on, 1 = findings at/above it, 2 = usage error.
"""
import argparse
import json
import sys

from . import __version__
from . import rules as R
from .report import to_markdown
from .scan import scan, summarize


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kahlali-port-check", description=__doc__.split("\n")[0])
    ap.add_argument("path")
    ap.add_argument("--lang", choices=("zh", "en"), default="zh")
    ap.add_argument("--json", metavar="FILE", help="also write the JSON result ('-' = stdout instead of Markdown)")
    ap.add_argument("--md", metavar="FILE", help="write Markdown to FILE instead of stdout")
    ap.add_argument("--python", default="3.10", help="target Python minor version (default 3.10, Chaquopy default)")
    ap.add_argument("--abi", action="append", help="target ABI (default arm64-v8a); repeat for more")
    ap.add_argument("--fail-on", choices=("blocker", "change", "never"), default="blocker")
    ap.add_argument("--include-comments", action="store_true", help="also scan comment-only lines")
    ap.add_argument("--version", action="version", version="%(prog)s " + __version__)
    a = ap.parse_args(argv)
    abis = tuple(x.replace("-", "_") for x in (a.abi or ["arm64-v8a"]))
    try:
        res = scan(a.path, a.python, abis, a.include_comments)
    except FileNotFoundError as e:
        print(f"kahlali-port-check: {e}", file=sys.stderr)
        return 2
    res["version"] = __version__
    if a.json == "-":
        json.dump(res, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
        md = to_markdown(res, a.lang)
        if a.md:
            with open(a.md, "w", encoding="utf-8") as f:
                f.write(md)
        else:
            sys.stdout.write(md)
    s = summarize(res)
    if a.fail_on == "never":
        return 0
    n = s[R.BLOCKER] + (s[R.CHANGE] if a.fail_on == "change" else 0)
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())

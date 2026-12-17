#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Propagate brand.toml to the files that must spell the names literally.

  python3 tools/apply-brand.py            apply: rewrite text files, rename config files, move the runtime module
  python3 tools/apply-brand.py --check    exit 1 if brand.toml and the tree disagree (used by tests/run-all.sh)
  python3 tools/apply-brand.py --dry-run  show what would change

The last applied values are kept in tools/brand.applied (same format as brand.toml).
Generated things (the APK's Java package, starter tokens) are not rewritten here: the builder fills them from
brand.toml at build time.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brand as B  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "tools" / "brand.applied"
SKIP_DIRS = {".git", "dist", ".kahlali-build", "__pycache__", ".gradle", "build"}
SKIP_FILES = {ROOT / "brand.toml", STATE}
TEXT_EXT = {".py", ".md", ".toml", ".txt", ".sh", ".gradle", ".java", ".xml", ".json", ".properties", ".service", ""}
RUNTIME_PARENT = ROOT / "template" / "python-chaquopy" / "runtime"


def files():
    for p in sorted(ROOT.rglob("*")):
        if any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts) or not p.is_file() or p in SKIP_FILES:
            continue
        if p.suffix in TEXT_EXT or p.name in ("Dockerfile", "NOTICE", "kahlali-build", ".dockerignore", ".gitignore"):
            yield p


def substitutions(old, new):
    subs = []
    if old["java_package"] != new["java_package"]:
        subs.append((re.compile(re.escape(old["java_package"]) + r"(?![\w])"), new["java_package"]))
    if old["runtime_module"] != new["runtime_module"]:
        subs.append((re.compile(r"\b" + re.escape(old["runtime_module"]) + r"\b"), new["runtime_module"]))
    if old["app_config"] != new["app_config"]:
        subs.append((re.compile(r"(?<![\w.-])" + re.escape(old["app_config"]) + r"(?![\w-])"), new["app_config"]))
    return subs


def check(new):
    errs = []
    applied = B.load(STATE) if STATE.is_file() else None
    if applied != new:
        errs.append(f"brand.toml differs from tools/brand.applied ({applied} vs {new}): run tools/apply-brand.py")
    if not (RUNTIME_PARENT / new["runtime_module"] / "__init__.py").is_file():
        errs.append(f"runtime module dir missing: {RUNTIME_PARENT.relative_to(ROOT)}/{new['runtime_module']}")
    if not (ROOT / "template" / "python-chaquopy" / "starter" / new["app_config"]).is_file():
        errs.append(f"starter config missing: template/python-chaquopy/starter/{new['app_config']}")
    java = list((ROOT / "template" / "python-chaquopy" / "app" / "src" / "main" / "java").rglob("*.java"))
    for p in java:
        if "package @JAVA_PACKAGE@;" not in p.read_text():
            errs.append(f"{p.relative_to(ROOT)}: must declare 'package @JAVA_PACKAGE@;' (filled at build time)")
    return errs


def apply(new, dry):
    old = B.load(STATE) if STATE.is_file() else dict(B.DEFAULTS)
    subs = substitutions(old, new)
    changed = []
    for p in files():
        t = p.read_text(encoding="utf-8", errors="surrogateescape")
        t2 = t
        for rx, rep in subs:
            t2 = rx.sub(rep, t2)
        if t2 != t:
            changed.append(str(p.relative_to(ROOT)))
            if not dry:
                p.write_text(t2, encoding="utf-8", errors="surrogateescape")
    moves = []
    if old["app_config"] != new["app_config"]:
        for p in list(ROOT.rglob(old["app_config"])):
            if not any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
                moves.append((p, p.with_name(new["app_config"])))
    if old["runtime_module"] != new["runtime_module"]:
        moves.append((RUNTIME_PARENT / old["runtime_module"], RUNTIME_PARENT / new["runtime_module"]))
    for a, b in moves:
        print(f"move {a.relative_to(ROOT)} -> {b.relative_to(ROOT)}")
        if not dry:
            a.rename(b)
    for c in changed:
        print("rewrite", c)
    if not dry:
        STATE.write_text("# written by tools/apply-brand.py - last applied brand.toml values\n" +
                         "".join(f'{k} = "{new[k]}"\n' for k in B.KEYS), encoding="utf-8")
    print(f"{'would change' if dry else 'changed'} {len(changed)} files, {len(moves)} moves")


def main(argv):
    new = B.load(ROOT / "brand.toml")
    if "--check" in argv:
        errs = check(new)
        for e in errs:
            print("apply-brand --check:", e, file=sys.stderr)
        return 1 if errs else 0
    apply(new, "--dry-run" in argv)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

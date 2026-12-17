# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Walk a Linux project, apply rules, check Python dependencies. Offline, stdlib only."""
import json
import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path

from . import rules as R

SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv", "env", ".tox", ".mypy_cache",
             ".pytest_cache", "build", "dist", ".gradle", ".idea", ".kahlali-build"}
MAX_BYTES = 1_000_000
IGNORE_MARK = "kahlali-port-check: ignore"
DATA = Path(__file__).with_name("data") / "chaquopy-native-packages.json"


@dataclass
class Finding:
    rule: str
    category: str
    severity: str
    file: str
    line: int
    text: str
    match: str
    community: str


def _is_text_candidate(p: Path):
    ext = p.suffix.lower()
    if ext in R.CODE_EXT or ext in R.CONF_EXT:
        return True
    if p.name in ("crontab", "Dockerfile", "Makefile") or p.name.startswith("requirements"):
        return True
    if ext == "":
        try:
            with open(p, "rb") as f:
                return f.read(2) == b"#!"
        except OSError:
            return False
    return False


def iter_files(root: Path):
    if root.is_file():
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if _is_text_candidate(p):
                try:
                    if p.stat().st_size <= MAX_BYTES:
                        yield p
                except OSError:
                    pass


def _applies(rule, p: Path):
    ext = p.suffix.lower()
    if rule.exts is not None:
        return ext in rule.exts
    if rule.id == "SYS-CRON":
        return True
    # Markdown / plain text docs are noisy (they describe paths); only scan them for nothing by default.
    if ext in (".md", ".txt") and not p.name.startswith("requirements"):
        return False
    if p.name.startswith("requirements"):
        return False
    return True


def _is_comment_only(line, ext):
    s = line.lstrip()
    if ext in (".py", ".sh", ".bash", ".service", ".timer", ".socket", ".conf", ".cfg", ".ini", ".toml", ".yaml", ".yml", ".env", "") \
            and s.startswith("#") and not s.startswith("#!"):
        return True
    if ext in (".c", ".h", ".cc", ".cpp", ".hpp", ".js", ".ts", ".go", ".rs") and s.startswith(("//", "/*", "*")):
        return True
    return False


HASH_COMMENT_EXT = {".sh", ".bash", ".service", ".timer", ".socket", ".conf", ".cfg", ".ini", ".toml", ".yaml", ".yml",
                    ".env", ""}


def _python_code_lines(text):
    """Python source with comments and docstrings blanked (line numbers kept). Falls back to the raw text when
    the file does not tokenize (Python 2, syntax errors)."""
    import io
    import tokenize
    lines = text.splitlines()
    out = [list(l) for l in lines]

    def blank(srow, scol, erow, ecol):
        for r in range(srow, erow + 1):
            if r - 1 >= len(out):
                break
            row = out[r - 1]
            a = scol if r == srow else 0
            b = ecol if r == erow else len(row)
            for c in range(a, min(b, len(row))):
                row[c] = " "
    try:
        prev = tokenize.ENCODING
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                blank(*tok.start, *tok.end)
                continue
            if tok.type == tokenize.NL:
                continue
            if tok.type == tokenize.STRING and prev in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
                                                       tokenize.ENCODING):
                blank(*tok.start, *tok.end)           # docstring / bare string statement
            prev = tok.type
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return lines
    return ["".join(r) for r in out]


def _strip_hash_comment(line):
    """Drop a trailing '# ...' that is outside quotes (shell, ini, toml, unit files)."""
    q = None
    for i, ch in enumerate(line):
        if q:
            if ch == q:
                q = None
        elif ch in "'\"":
            q = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def scan_file(p: Path, root: Path, include_comments=False):
    out = []
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    rel = str(p.relative_to(root)) if p != root else p.name
    ext = p.suffix.lower()
    active = [r for r in R.ALL_RULES if _applies(r, p)]
    # A file that *is* a crontab: every schedule line matters; elsewhere the 5-field cron regex is too loose.
    is_crontab = p.name == "crontab" or "cron" in p.parts[-2:-1] or ext == "" and "cron" in p.name
    raw_lines = text.splitlines()
    if include_comments:
        code_lines = raw_lines
    elif ext in (".py", ".pyw") or (ext == "" and raw_lines and "python" in raw_lines[0]):
        code_lines = _python_code_lines(text)
    else:
        code_lines = raw_lines
    done_rules = set()
    for i, raw in enumerate(raw_lines, 1):
        if IGNORE_MARK in raw:
            continue
        if not include_comments and _is_comment_only(raw, ext):
            continue
        line = code_lines[i - 1] if i - 1 < len(code_lines) else raw
        if not include_comments and ext in HASH_COMMENT_EXT:
            line = _strip_hash_comment(line)
        if not line.strip():
            continue
        seen = set()
        for rule in active:
            if rule.id in done_rules:
                continue
            for idx, rx in enumerate(rule.compiled()):
                if rule.id == "SYS-CRON" and idx == 2 and not is_crontab:
                    continue
                for m in rx.finditer(line):
                    if rule.check and not rule.check(m, line):
                        continue
                    key = (rule.id, m.group(0))
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(Finding(rule.id, rule.category, rule.severity, rel, i, raw.strip()[:200],
                                       m.group(0)[:80], rule.community))
                    if rule.once_per_file:
                        done_rules.add(rule.id)
                    break
    return out


# ---------------------------------------------------------------- dependencies

def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


_REQ_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def parse_requirement(spec):
    spec = spec.split("#", 1)[0].split(";", 1)[0].strip()
    if not spec or spec.startswith(("-", "git+", "http:", "https:", "file:")):
        return None
    m = _REQ_RE.match(spec)
    if not m:
        return None
    return _norm(m.group(1)), m.group(3).strip()


def find_requirements(root: Path):
    """Yield (file, line, name, version_spec)."""
    files = []
    if root.is_dir():
        for p in sorted(root.rglob("requirements*.txt")):
            if not any(part in SKIP_DIRS for part in p.relative_to(root).parts):
                files.append(p)
        pyproject = root / "pyproject.toml"
    else:
        pyproject = None
    for p in files:
        for i, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
            r = parse_requirement(line)
            if r:
                yield str(p.relative_to(root)), i, r[0], r[1]
    if pyproject and pyproject.is_file():
        txt = pyproject.read_text(errors="replace")
        m = re.search(r"(?ms)^\s*dependencies\s*=\s*\[(.*?)\]", txt)
        if m:
            start = txt[:m.start(1)].count("\n") + 1
            for j, raw in enumerate(m.group(1).splitlines()):
                for s in re.findall(r"""['"]([^'"]+)['"]""", raw):
                    r = parse_requirement(s)
                    if r:
                        yield "pyproject.toml", start + j, r[0], r[1]


def load_native_snapshot():
    with open(DATA, encoding="utf-8") as f:
        d = json.load(f)
    return d, {_norm(k): v for k, v in d["packages"].items()}


def _pinned_version(spec):
    m = re.match(r"^==\s*([\w.]+)$", spec.replace(" ", ""))
    return m.group(1) if m else None


def _vkey(v):
    return [int(x) if x.isdigit() else 0 for x in re.split(r"[.]", v)]


def check_dependencies(root: Path, python="3.10", abis=("arm64_v8a",)):
    _, native = load_native_snapshot()
    out = []
    for file, line, name, spec in find_requirements(root):
        entry = {"file": file, "line": line, "package": name, "spec": spec}
        if name in R.LINUX_ONLY_PACKAGES:
            entry.update(status="linux-only", severity=R.BLOCKER if R.LINUX_ONLY_PACKAGES[name] != "SYS-SYSTEMCTL" else R.CHANGE,
                         rule=R.LINUX_ONLY_PACKAGES[name])
        elif name in native:
            per_py = native[name]
            got = per_py.get(python)
            if got and all(a in got for a in abis):
                avail = min((got[a] for a in abis), key=_vkey)
                entry.update(status="native-available", available=avail, severity=R.INFO)
                pin = _pinned_version(spec)
                if pin and _vkey(pin) != _vkey(avail):
                    entry.update(status="native-version", severity=R.CHANGE)
            else:
                pys = sorted((k for k, v in per_py.items() if all(a in v for a in abis)), key=_vkey)
                entry.update(status="native-other-python", pythons=pys, severity=R.BLOCKER if not pys else R.CHANGE)
        else:
            entry.update(status="pypi", severity=R.INFO)
        out.append(entry)
    return out


# ---------------------------------------------------------------- top level

def scan(root, python="3.10", abis=("arm64_v8a",), include_comments=False):
    shown = str(root)                 # report the path as the user gave it (no absolute home paths in reports)
    root = Path(root).resolve()
    if not root.exists():
        raise FileNotFoundError(f"{shown}: no such file or directory")
    findings = []
    nfiles = 0
    for p in iter_files(root):
        nfiles += 1
        findings.extend(scan_file(p, root if root.is_dir() else root.parent, include_comments))
    findings.sort(key=lambda f: (R.SEVERITY_ORDER[f.severity], f.rule, f.file, f.line))
    deps = check_dependencies(root, python, abis) if root.is_dir() else []
    snap, _ = load_native_snapshot()
    return {
        "tool": "kahlali-port-check",
        "root": shown,
        "python": python,
        "abis": list(abis),
        "files_scanned": nfiles,
        "native_snapshot": {"source": snap["source"], "fetched": snap["fetched"]},
        "findings": [asdict(f) for f in findings],
        "dependencies": deps,
    }


def summarize(result):
    sev = {R.BLOCKER: 0, R.CHANGE: 0, R.INFO: 0}
    for f in result["findings"]:
        sev[f["severity"]] += 1
    for d in result["dependencies"]:
        sev[d["severity"]] += 1
    return sev

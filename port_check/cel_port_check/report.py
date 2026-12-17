# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Markdown report (zh / en)."""
from collections import OrderedDict

from . import rules as R
from .scan import summarize

RULES = {r.id: r for r in R.ALL_RULES}

T = {
    "zh": {
        "title": "Kahlali 移植檢查報告", "root": "掃描目錄", "files": "檔案數", "python": "目標 Python",
        "summary": "摘要", "blocker": "阻擋（不改不能跑）", "change": "要改", "info": "提示",
        "community": "community 版", "comm_yes": "有對應（Kahlali）", "comm_android": "用標準 Android API",
        "comm_no": "**不提供，屬合作案**", "where": "位置", "advice": "做法", "deps": "Python 依賴",
        "pkg": "套件", "spec": "版本條件", "status": "判定", "none": "沒有找到需要處理的項目。",
        "st_linux-only": "Linux／硬體專屬（見 {rule}）",
        "st_native-available": "Chaquopy 提供原生版 {available}",
        "st_native-version": "Chaquopy 只提供 {available}，跟你鎖的版本不同 → 改用 {available} 或自行編 wheel",
        "st_native-other-python": "Chaquopy 有原生版，但不支援 Python {python}；可用：{pythons}",
        "st_pypi": "不在原生套件清單：純 Python 且 PyPI 上有 wheel 的可直接用（只有 sdist 的不行）；含 C 擴充要自行編 wheel",
        "snapshot": "原生套件清單：{source}（離線快照 {fetched}）",
        "more": "…另外 {n} 處",
        "next": "下一步：照 docs/tutorial-python.zh-TW.md 用範本打包；阻擋項先處理。",
    },
    "en": {
        "title": "Kahlali porting report", "root": "Scanned", "files": "Files", "python": "Target Python",
        "summary": "Summary", "blocker": "Blocker (will not run as is)", "change": "Change needed", "info": "Info",
        "community": "Community edition", "comm_yes": "Covered (Kahlali)", "comm_android": "Standard Android API",
        "comm_no": "**Not provided - partner project**", "where": "Where", "advice": "What to do",
        "deps": "Python dependencies", "pkg": "Package", "spec": "Spec", "status": "Verdict",
        "none": "Nothing to change was found.",
        "st_linux-only": "Linux/hardware specific (see {rule})",
        "st_native-available": "Chaquopy ships a native build {available}",
        "st_native-version": "Chaquopy only ships {available}, not your pinned version -> use {available} or build the wheel",
        "st_native-other-python": "Chaquopy has native builds but not for Python {python}; available for: {pythons}",
        "st_pypi": "Not in the native list: pure-Python packages with a wheel on PyPI work as is (sdist-only ones do not); C extensions need a wheel build",
        "snapshot": "Native package list: {source} (offline snapshot {fetched})",
        "more": "...{n} more",
        "next": "Next: package with the template as in docs/tutorial-python.md; fix blockers first.",
    },
}

MAX_LOC = 12


def _comm(rule, t):
    return {"yes": t["comm_yes"], "android": t["comm_android"], "no": t["comm_no"]}[rule.community]


def to_markdown(result, lang="zh"):
    t = T[lang]
    s = summarize(result)
    out = [f"# {t['title']}", ""]
    out.append(f"- {t['root']}: `{result['root']}`")
    out.append(f"- {t['files']}: {result['files_scanned']}　{t['python']}: {result['python']} ({', '.join(result['abis'])})")
    out.append(f"- {t['snapshot'].format(**result['native_snapshot'])}")
    out.append("")
    out.append(f"## {t['summary']}")
    out.append("")
    out.append(f"| {t['blocker']} | {t['change']} | {t['info']} |")
    out.append("|---|---|---|")
    out.append(f"| {s[R.BLOCKER]} | {s[R.CHANGE]} | {s[R.INFO]} |")
    out.append("")
    groups = OrderedDict()
    for f in result["findings"]:
        groups.setdefault(f["rule"], []).append(f)
    if not groups and not result["dependencies"]:
        out.append(t["none"])
    for rid, fs in groups.items():
        rule = RULES[rid]
        title = rule.title_zh if lang == "zh" else rule.title_en
        advice = rule.advice_zh if lang == "zh" else rule.advice_en
        out.append(f"### [{t[rule.severity]}] {rid} — {title}")
        out.append("")
        out.append(f"- {t['community']}: {_comm(rule, t)}")
        out.append(f"- {t['advice']}: {advice}")
        out.append(f"- {t['where']}:")
        for f in fs[:MAX_LOC]:
            out.append(f"  - `{f['file']}:{f['line']}` — `{f['text'].replace('`', '´')}`")
        if len(fs) > MAX_LOC:
            out.append("  - " + t["more"].format(n=len(fs) - MAX_LOC))
        out.append("")
    if result["dependencies"]:
        out.append(f"## {t['deps']}")
        out.append("")
        out.append(f"| {t['pkg']} | {t['spec']} | {t['status']} | |")
        out.append("|---|---|---|---|")
        for d in result["dependencies"]:
            st = t["st_" + d["status"]].format(rule=d.get("rule", ""), available=d.get("available", ""),
                                               python=result["python"], pythons=", ".join(d.get("pythons", [])) or "-")
            out.append(f"| `{d['package']}` | `{d['spec'] or '-'}` | {st} | {t[d['severity']]} |")
        out.append("")
    out.append(t["next"])
    out.append("")
    return "\n".join(out)

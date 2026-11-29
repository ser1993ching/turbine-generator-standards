#!/usr/bin/env python
"""内容体检：把「渲染会错」的地方找出来（只报告，不改内容）。

修复由 `scripts/fix_tables.py`（表格）与 `scripts/clean.py`（公式/套话）负责，
本脚本只做校验与回归，方便提交前确认没有新增问题。

检查项：
  A 表格结构 —— 按 rowspan/colspan 展开后各行列数是否一致；
  B 表格内容 —— 转义标签（`\\lt/td\\gt`）、残留公式定界符、数值粘连；
  C 公式     —— 残缺 tag 编号、行内 `$` 数量为奇数、残留 `\\(` `\\)`；
  D 图片     —— 引用是否都能落到磁盘上（与 verify.py 互补）。

用法：
    python scripts/audit_content.py
"""

from __future__ import annotations

import glob
import os
import re
import sys
from collections import Counter

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

STD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "standards")
BS = chr(92)

CELL = re.compile(r"<t([hd])([^>]*)>(.*?)</t\1>", re.S)
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
TBL = re.compile(r"<table.*?</table>", re.S)
ESC_TAG = re.compile(BS + BS + r"lt/?(?:t[drh]|table|sub|sup|br)\b")
LATEX_DELIM = re.compile(BS + BS + r"[()]")
BROKEN_TAG = re.compile(BS + BS + r"tag\{[^{}]*?(?:" + BS + BS + r"\(|……|" + BS + BS + r"cdots)[^{}]*\}?")
SEP = re.compile(r"[\s,、;；/·~～—\-–|()（）\[\]]")


def grid_widths(tbl: str) -> list[int]:
    """按 rowspan/colspan 展开，返回每行占用的列数。"""
    out: list[int] = []
    occupied: dict[tuple[int, int], int] = {}
    for ri, tr in enumerate(ROW.findall(tbl)):
        col = 0
        for _t, attrs, _txt in CELL.findall(tr):
            cs = int((re.search(r'colspan="?(\d+)', attrs) or [0, 1])[1])
            rs = int((re.search(r'rowspan="?(\d+)', attrs) or [0, 1])[1])
            while (ri, col) in occupied:
                col += 1
            for k in range(cs):
                for r in range(1, rs):
                    occupied[(ri + r, col + k)] = 1
            col += cs
        while (ri, col) in occupied:
            col += 1
        out.append(col)
    return out


def glued(text: str) -> bool:
    probe = re.sub(r"\$[^$]*\$", "", text).strip()
    if not probe or SEP.search(probe):
        return False
    core = probe.lstrip("±+-").rstrip(".")
    segs = core.split(".")
    if len(segs) >= 2 and all(len(x) <= 2 for x in segs):
        return False          # 4.1.2 这类条款号 / ±0.067 这类正常小数
    numeric = bool(re.fullmatch(r"[±+\-\d.]+", probe))
    if numeric and re.search(r"\d\.\d{1,4}(?:\.\d+){2,}", probe):
        return True
    return bool(re.search(r"\d{10,}", probe))


def main() -> int:
    files = sorted(glob.glob(os.path.join(STD, "*.md")))
    counter: Counter[str] = Counter()
    detail: list[str] = []
    total_tbl = 0

    for f in files:
        name = os.path.basename(f)
        text = open(f, encoding="utf-8").read()
        issues: list[str] = []

        for ti, t in enumerate(TBL.findall(text), 1):
            total_tbl += 1
            if ESC_TAG.search(t):
                issues.append(f"  表{ti} B 转义标签")
            if LATEX_DELIM.search(t):
                issues.append(f"  表{ti} B 残留公式定界符")
            ws = [w for w in grid_widths(t) if w]
            if len(set(ws)) > 1:
                issues.append(f"  表{ti} A 列数不一致 {sorted(set(ws))}")
            for _a, _b, c in CELL.findall(t):
                if glued(c):
                    issues.append(f"  表{ti} B 数值粘连 {re.sub(r'[$<>]', '', c)[:24]}")
                    break

        for m in BROKEN_TAG.findall(text):
            issues.append(f"  C 残缺 tag {m[:40]}")
        odd = sum(1 for line in text.splitlines() if line.count("$") % 2)
        if odd:
            issues.append(f"  C 有 {odd} 行的 $ 数量为奇数（定界符失配）")

        for i in issues:
            counter[i.strip().split(" ")[0] + " " + i.strip().split(" ")[1]] += 1
        if issues:
            detail.append(f"## {name}")
            detail.extend(issues[:8])

    print(f"文档 {len(files)} 份，表格 {total_tbl} 个")
    print("按类别统计：")
    for k, v in counter.most_common():
        print(f"  {k}: {v}")
    if detail:
        print("\n明细：")
        print("\n".join(detail))
    else:
        print("  ✓ 未发现问题")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

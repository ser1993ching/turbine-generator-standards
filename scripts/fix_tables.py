#!/usr/bin/env python
"""修复 MinerU `vlm` 模型搞坏的表格：只重解析出问题的那几页，用 `pipeline` 模型重出表格。

为什么这么做
------------
实测对比：`vlm` 偶尔会把表格标记吞进公式块，产出一堆转义标签（`\\lt/td\\gt\\lttd\\gt`），
或把多行内容粘成一个单元格；同一页用 `pipeline`（MinerU 自带的表格结构识别）能完整还原。
所以：不整篇重转，只把「坏表所在的那一页」抽出来单独解析，替换表格 HTML。

产物
----
`scripts/table_fixes.json`：
    { "<标准id>": [ {"sha1": "<原表 HTML 的 sha1>", "why": "...", "new": "<table>...</table>"} ] }
`clean.py` 在清洗后按 sha1 命中就替换。这样修复是「可复现的补丁」，
而不是手改输出文件 —— 重跑 clean.py 不会把修复冲掉。

用法
----
    python scripts/fix_tables.py --dry-run     # 只报告，不消耗额度
    python scripts/fix_tables.py               # 重解析 + 写补丁
    python scripts/fix_tables.py --only "GBT 1029-2005"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / "scripts"))

from inventory import SOURCE_DIR, build  # noqa: E402

STD_DIR = PROJECT_DIR / "standards"
RAW_DIR = PROJECT_DIR / "_raw"
WORK_DIR = PROJECT_DIR / "_reparse"
FIX_JSON = PROJECT_DIR / "scripts" / "table_fixes.json"
PYTHON = Path(r"C:\ProgramData\miniconda3\python.exe")
MINERU_API = Path(r"E:\code\MinerU\mineru_api.py")
MINERU_ENV = Path(r"E:\code\MinerU\.env")

CELL = re.compile(r"<t([hd])([^>]*)>(.*?)</t\1>", re.S)
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
TBL = re.compile(r"<table.*?</table>", re.S)
NUM = re.compile(r"(?:表|Table)\s*([\d.]+)")
SEP = re.compile(r"[\s,、;；/·~～—\-–|()（）\[\]]")
BS = chr(92)
ESC_TAG = re.compile(BS + BS + r"lt/?(?:t[drh]|table|sub|sup|br)\b")
LATEX_DELIM = re.compile(BS + BS + r"[()]")


def table_digest(tbl: str) -> str:
    return hashlib.sha1(tbl.encode("utf-8")).hexdigest()[:16]


def widths(tbl: str) -> list[int]:
    """逐行列出「列宽之和」（td/th 个数，colspan 累加），不含 rowspan 展开。

    表格里用 rowspan 跨行是合法的，所以不追求全表一致；这里只用来判断
    「这一行是不是明显比别的行少了内容」。
    """
    out = []
    for tr in ROW.findall(tbl):
        n = 0
        for _t, attrs, _txt in CELL.findall(tr):
            cs = re.search(r'colspan="?(\d+)', attrs)
            n += int(cs.group(1)) if cs else 1
        out.append(n)
    return out


def grid_widths(tbl: str) -> list[int]:
    """按 rowspan/colspan 展开成真实网格，返回每行占用的列数。

    合并单元格（rowspan）在 HTML 里不重复出现，所以必须把上方 rowspan 占用的
    列算进来，否则会把正常的合并表格误判成「列数不一致」。
    """
    out: list[int] = []
    occupied: dict[tuple[int, int], int] = {}  # (row, col) -> 被跨行占位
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


def is_broken(tbl: str) -> str | None:
    if ESC_TAG.search(tbl):
        return "转义标签"
    if LATEX_DELIM.search(tbl):
        return "残留公式定界符"
    ws = [w for w in grid_widths(tbl) if w]
    if ws and len(set(ws)) > 1:
        return f"列数不一致 {sorted(set(ws))}"
    for tr in ROW.findall(tbl):
        cells = [t.strip() for _a, _b, t in CELL.findall(tr)]
        for c in cells:
            # 数值粘连：多个值被拼成一串，如 `0.080.050.08`、`100105110115120`。
            # 先排除「条款号/表号引用」（如 4.1.2、8.10.2），否则会大面积误判。
            probe = re.sub(r"\$[^$]*\$", "", c).strip()
            if not probe or SEP.search(probe):
                continue
            core = probe.lstrip("±+-").rstrip(".")
            segs = core.split(".")
            if len(segs) >= 2 and all(len(x) <= 2 for x in segs):
                continue  # 4.1.2 / 8.10.2 这类条款号、以及 ±0.067 这类正常小数
            numeric = bool(re.fullmatch(r"[±+\-]?[\d.]+", probe))
            if (numeric and re.search(r"\d\.\d{1,4}(?:\.\d+){2,}", probe)) or re.search(r"\d{10,}", probe):
                return f"数值粘连 {probe[:20]}"
    return None


def normalize_pipeline_table(html: str) -> str:
    """规范化 pipeline 输出：去掉 rowspan=1/colspan=1，首行转 th，补 thead/tbody。"""
    rows = ROW.findall(html)
    if not rows:
        return html

    def clean(attrs: str) -> str:
        """重建属性：丢弃值为 1 的 rowspan/colspan，其余统一加引号。

        注意不能写成 `colspan=\"?1\"?`——那样会把 `colspan="18"` 吃成 `8`。
        """
        out = []
        for name in ("rowspan", "colspan"):
            m = re.search(name + r'''\s*=\s*["\']?(\d+)["\']?''', attrs)
            if m and m.group(1) != "1":
                out.append(f'{name}="{m.group(1)}"')
        return " ".join(out)

    parts: list[str] = []
    for i, tr in enumerate(rows):
        cells = CELL.findall(tr)
        if not cells:
            continue
        tag = "th" if i == 0 else "td"
        seg = []
        for _t, attrs, txt in cells:
            a = clean(attrs)
            seg.append(f"<{tag}{(' ' + a) if a else ''}>{txt.strip()}</{tag}>")
        parts.append("<tr>" + "".join(seg) + "</tr>")
    if not parts:
        return html
    return f"<table><thead>{parts[0]}</thead><tbody>{''.join(parts[1:])}</tbody></table>"


def caption_number(text: str, pos: int) -> str:
    head = text[:pos].rstrip()
    if not head:
        return ""
    last = head.splitlines()[-1].strip()
    m = NUM.match(last)
    return m.group(1) if m else ""


def load_content_list(entry: dict) -> list[dict]:
    stem = Path(entry["file"]).stem
    p = RAW_DIR / stem / f"{stem}_content_list.json"
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return [d for d in data if d.get("type") == "table"]


def reparse_pages(entry: dict, pages: list[int]) -> str:
    """重解析指定页（1 基）；同签名已存在则直接用缓存，不重复消耗额度。

    注意：每套页组必须用**独立的输出目录**，否则 mineru_api 的断点续跑（.state）
    会拿着上一次的分析结果直接返回，造成「上传的是第 26 页、拿回的是第 42 页」的错位。
    同时显式传 `--no-resume`，双保险。
    """
    import pypdfium2 as pdfium

    src = SOURCE_DIR / entry["file"]
    WORK_DIR.mkdir(exist_ok=True)
    tag = re.sub(r"[^0-9A-Za-z]+", "_", entry["id"])
    stem = tag + "_p" + "_".join(str(p) for p in pages)
    sig = WORK_DIR / f"{stem}.json"
    out_dir = WORK_DIR / "out"

    if sig.exists():
        rec = json.loads(sig.read_text(encoding="utf-8"))
        cached = Path(rec.get("md", ""))
        if cached.exists():
            print("   （命中缓存，不再上传）")
            return cached.read_text(encoding="utf-8")

    small = WORK_DIR / f"{stem}.pdf"
    doc = pdfium.PdfDocument(str(src))
    out = pdfium.PdfDocument.new()
    out.import_pages(doc, [p - 1 for p in pages])
    out.save(str(small))
    out.close()
    doc.close()

    cmd = [str(PYTHON), str(MINERU_API), str(small),
           "--output", str(out_dir), "--env-file", str(MINERU_ENV),
           "--model", "pipeline", "--no-postprocess", "--no-markers",
           "--no-resume"]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError((proc.stdout or "")[-1200:] + (proc.stderr or "")[-1200:])
    md = out_dir / small.stem / f"{small.stem}.md"
    if not md.exists():
        raise RuntimeError(f"未生成结果：{md}")
    sig.write_text(json.dumps({"pages": pages, "md": str(md)}, ensure_ascii=False),
                   encoding="utf-8")
    return md.read_text(encoding="utf-8")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    entries = build()["entries"]
    if args.only:
        entries = [e for e in entries if e["id"] in set(args.only)]

    fixes: dict[str, list[dict]] = {}
    if FIX_JSON.exists():
        fixes = json.loads(FIX_JSON.read_text(encoding="utf-8"))

    fixed_total = 0
    for e in entries:
        out_md = STD_DIR / f"{e['id']} {e['title']}.md".replace("/", "-")
        if not out_md.exists():
            continue
        text = out_md.read_text(encoding="utf-8")

        broken = []
        for m in TBL.finditer(text):
            why = is_broken(m.group(0))
            if why:
                broken.append((m.start(), m.group(0), why, caption_number(text, m.start())))
        if not broken:
            continue

        print(f"\n## {e['id']}  坏表 {len(broken)} 个")
        for _pos, tbl, why, num in broken:
            print(f"   - 表{num or '?'}  {why}  len={len(tbl)}")
        if args.dry_run:
            continue

        blocks = load_content_list(e)
        pages: list[int] = []
        for _pos, _tbl, _why, num in broken:
            if not num:
                print(f"   ! 表? 无表号，定位不到页码，跳过")
                continue
            pat = re.compile(r"\s*(?:表|Table)\s*" + re.escape(num) + r"(?![\d.])")
            hit = next((b for b in blocks
                        if pat.match("".join(b.get("table_caption") or []))), None)
            if hit is None:
                print(f"   ! 表{num} 在 content_list 里找不到页码，跳过")
                continue
            pg = int(hit["page_idx"]) + 1
            if pg not in pages:
                pages.append(pg)
        if not pages:
            continue

        print(f"   重解析页 {pages}（pipeline）...")
        try:
            new_md = reparse_pages(e, pages)
        except Exception as exc:  # noqa: BLE001
            print(f"   ✗ 解析失败：{exc}")
            continue
        new_tables = TBL.findall(new_md)
        print(f"   pipeline 返回 {len(new_tables)} 个表")

        per_doc = fixes.setdefault(e["id"], [])
        for _pos, tbl, why, num in broken:
            # 1) 按「表号」在新 md 里定位
            cand = None
            if num:
                for m in re.finditer(r"(?:表|Table)\s*" + re.escape(num) + r"(?![\d.])", new_md):
                    t = TBL.search(new_md, m.end())
                    if t and t.start() - m.end() < 600:
                        cand = t.group(0)
                        break
            # 2) 该页只有一个表就直接用
            if cand is None and len(new_tables) == 1:
                cand = new_tables[0]
            if cand is None:
                print(f"   ! 表{num or '?'} 在新结果中定位失败，跳过")
                continue

            fixed = normalize_pipeline_table(cand)
            old_rows, new_rows = len(ROW.findall(tbl)), len(ROW.findall(fixed))
            old_cells = len(CELL.findall(tbl))
            new_cells = len(CELL.findall(fixed))
            # 用「单元格总数」而不是行数判断是否丢内容：坏表的 <tr> 可能是嵌套虚增的
            if new_cells < old_cells * 0.8:
                print(f"   ! 表{num} 重解析后单元格变少（{old_cells}→{new_cells}），跳过")
                continue

            digest = table_digest(tbl)
            per_doc = [f for f in per_doc if f["sha1"] != digest]
            per_doc.append({"sha1": digest, "why": why, "num": num, "new": fixed})
            fixes[e["id"]] = per_doc
            fixed_total += 1
            print(f"   ✓ 表{num or '?'} 已登记修复（{old_rows} 行 → {new_rows} 行）")

    if not args.dry_run:
        FIX_JSON.write_text(json.dumps(fixes, ensure_ascii=False, indent=1), encoding="utf-8")
        n = sum(len(v) for v in fixes.values())
        print(f"\n补丁表已写入 {FIX_JSON.name}，共 {n} 条；共新登记 {fixed_total} 条")
        print("接着跑：python scripts/clean.py && python scripts/build_index.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

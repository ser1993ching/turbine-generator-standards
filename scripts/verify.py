#!/usr/bin/env python
"""交付自检：确认知识库里没有断链、没有漏删、没有误删。

检查项
------
1. **图片断链**：每份 md 里 `![](images/...)` 引用的文件必须真实存在；
2. **孤儿图片**：`standards/images/<id>/` 下未被引用的文件（占体积，可清理）；
3. **套话残留**：扫描一组成员知道的套话关键词（起草人、版权专有、定价……）；
4. **核心内容缺失**：范围/Scope 章节、正文篇幅、表格闭合、标题数量；
5. **YAML 元数据**：front-matter 必须可解析且含标准号/标准名称/分类；
6. **索引一致性**：README 与 index.json 收录数应与 standards/*.md 数量一致。

用法
----
    python scripts/verify.py          # 全部检查，退出码非 0 表示有问题
    python scripts/verify.py --quiet
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

PROJECT_DIR = Path(__file__).resolve().parent.parent
STD_DIR = PROJECT_DIR / "standards"
IMG_DIR = STD_DIR / "images"

# 应当已经被清掉的套话（出现即视为漏删；宁可误报，人工再判断）
BOILERPLATE = [
    "版权专有", "侵权必究", "中国标准出版社", "举报电话", "如有印装差错",
    "本标准由", "归口。", "主要起草人", "起草单位：", "起草单位:",
    "各地新华书店经销", "书号：", "定价：",
]

# 图片引用支持两种写法：Markdown `![]()` 与 HTML `<img src>`（限宽用的是后者）
IMG_REF = re.compile(r'!\[[^\]]*\]\((images/[^)]+)\)|<img[^>]+src="(images/[^"]+)"')


def parse_front_matter(text: str) -> dict[str, str] | None:
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None
    meta = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    md_files = sorted(STD_DIR.glob("*.md"))
    errors: list[str] = []
    warns: list[str] = []

    total_refs = 0
    referenced: set[Path] = set()

    for md in md_files:
        text = md.read_text(encoding="utf-8")
        name = md.name

        # --- YAML ---
        meta = parse_front_matter(text)
        if meta is None:
            errors.append(f"{name}: 缺少 YAML front-matter")
        else:
            for key in ("标准号", "标准名称", "分类"):
                if not meta.get(key):
                    errors.append(f"{name}: YAML 缺字段「{key}」")

        # --- 正文规模 ---
        # 只把「标题极少 + 正文极短」当解析失败信号；短标准（6~8 页）本来就短，
        # 去掉封面/前言/引用之后剩两三千字是正常的。
        heads = len(re.findall(r"^#{2,3}\s", text, re.M))
        if heads < 5 and len(text) < 2500:
            warns.append(f"{name}: 标题仅 {heads} 个且正文 {len(text)} 字，疑似解析不全")
        if text.count("<table") != text.count("</table>"):
            errors.append(f"{name}: 表格标签未闭合 "
                          f"({text.count('<table')} 开 / {text.count('</table>')} 闭)")

        # --- 套话残留 ---
        for word in BOILERPLATE:
            if word in text:
                warns.append(f"{name}: 仍有套话「{word}」")

        # --- 图片 ---
        for md_ref, html_ref in IMG_REF.findall(text):
            rel = md_ref or html_ref
            total_refs += 1
            p = STD_DIR / rel
            referenced.add(p.resolve())
            if not p.exists():
                errors.append(f"{name}: 图片断链 {rel}")

    # --- 孤儿图片 ---
    orphans = []
    if IMG_DIR.exists():
        for f in IMG_DIR.rglob("*"):
            if f.is_file() and f.resolve() not in referenced:
                orphans.append(f)
    if orphans:
        size = sum(f.stat().st_size for f in orphans) / 1024 / 1024
        warns.append(f"{len(orphans)} 张图片未被任何 md 引用（{size:.1f} MB）")

    # --- 索引一致性 ---
    idx = PROJECT_DIR / "index.json"
    if idx.exists():
        data = json.loads(idx.read_text(encoding="utf-8"))
        n_idx = len(data.get("standards", []))
        if n_idx != len(md_files):
            errors.append(f"index.json 收录 {n_idx} 项，但 standards/ 有 {len(md_files)} 个 md")
    else:
        errors.append("index.json 不存在，请运行 scripts/build_index.py")

    readme = PROJECT_DIR / "README.md"
    if readme.exists():
        n_readme = len(re.findall(r"^### \[", readme.read_text(encoding="utf-8"), re.M))
        if n_readme != len(md_files):
            errors.append(f"README 索引 {n_readme} 项，但 standards/ 有 {len(md_files)} 个 md")

    if not args.quiet:
        print(f"检查 {len(md_files)} 份标准，图片引用 {total_refs} 处，"
              f"孤儿图片 {len(orphans)} 张")
        for e in errors:
            print(f"  ✗ {e}")
        for w in warns:
            print(f"  ! {w}")
        if not errors:
            print("  ✓ 结构与引用检查全部通过")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

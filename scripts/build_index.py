#!/usr/bin/env python
"""生成总索引目录（README.md）与机器可读索引（index.json）。

索引里每一项都自动抽取该标准的「范围」章节首段作为一句话摘要，
这样 AI 或人只需读 README 就能判断该查哪一份标准，不必逐份打开。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / "scripts"))

from inventory import CATEGORIES, build  # noqa: E402

OUT_DIR = PROJECT_DIR / "standards"
README = PROJECT_DIR / "README.md"


def md_filename(entry: dict) -> str:
    stem = f"{entry['id']} {entry['title']}".replace("/", "-")
    return f"{stem}.md"


def link_for(entry: dict) -> str:
    """GitHub / Gitee 都能正确解析的链接：只用百分号编码，不依赖 <> 语法。"""
    return quote(f"standards/{md_filename(entry)}")


_ANCHOR_STRIP = re.compile(r"[、，：（）()《》〈〉「」【】,.。:;；!！?？'\"`~@#$%^&*+=|\\/<>]")


def anchor_for(text: str) -> str:
    """GitHub 风格的标题锚点：去标点、空格转连字符、小写。

    不这样处理的话，`运行、维护与故障诊断` 生成的链接 `#运行、维护与故障诊断`
    在 GitHub 上会 404（GitHub 会把 `、` 剥掉）。
    """
    s = _ANCHOR_STRIP.sub("", text).strip().lower()
    return re.sub(r"\s+", "-", s)


def parse_front_matter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


def extract_scope(text: str) -> str:
    """抽取「范围 / Scope」章节首段，压成一句摘要。

    章节标题在不同标准里写法各异（`1 范围`、`1.1 范围`、`1 范围和定义`、`1 Scope`），
    所以先把所有候选标题找出来，再逐个试：第一个有正文的就是它。
    """
    lines = text.split("\n")
    head_pat = re.compile(
        r"^#{1,4}\s*(?:\d+(?:\.\d+)*)?\s*[、.]?\s*"
        r"(?:主题内容与|主要内容与)?\s*(范围|适用范围|Scope|Application)\s*"
        r"(?:和定义|及定义|与定义|and definitions)?\s*$",
        re.I,
    )
    candidates = [i + 1 for i, line in enumerate(lines) if head_pat.match(line.strip())]

    for start in candidates:
        # 取最多 3 个非空段落（有些标准的「范围」首段只有「本部分：」四个字）。
        # 若「1 范围」下直接就是「1.1 总则」等子标题，则继续往本章内找第一段正文，
        # 一旦遇到不属于第 1 章的标题就停，不会串到其他章。
        buf: list[str] = []
        for line in lines[start:]:
            s = line.strip()
            if not s:
                continue
            if s.startswith("#"):
                if re.match(r"^#{1,4}\s*1(?:\.\d+)*[\s、.]", s) or re.match(r"^#{1,4}\s*1\.\d+", s):
                    continue
                break
            if s.startswith("<!--"):
                break
            buf.append(s)
            if len("".join(buf)) > 120 or len(buf) >= 3:
                break
        text_scope = re.sub(r"\s+", " ", "".join(buf)).strip()
        if len(text_scope) < 4:
            continue
        # 截断到句末，避免半句
        if len(text_scope) > 110:
            cut = max(text_scope.find("。"), text_scope.find(". "))
            if 20 < cut <= 130:
                text_scope = text_scope[: cut + 1]
            else:
                text_scope = text_scope[:110].rstrip() + "…"
        return text_scope
    return ""


def main() -> int:
    data = build()
    entries = data["entries"]

    rows = []
    for e in entries:
        path = OUT_DIR / md_filename(e)
        if not path.exists():
            print(f"  ! 缺少输出：{path.name}（跳过索引项）")
            continue
        text = path.read_text(encoding="utf-8")
        meta = parse_front_matter(text)
        imgs = list((OUT_DIR / "images" / e["id"]).glob("*")) if (OUT_DIR / "images" / e["id"]).exists() else []
        rows.append({
            "id": e["id"],
            "title": e["title"],
            "cat": e["cat"],
            "cat_name": CATEGORIES[e["cat"]],
            "file": f"standards/{md_filename(e)}",
            "link": link_for(e),
            "std_no": meta.get("标准号", e["id"]),
            "publish": meta.get("发布日期", ""),
            "implement": meta.get("实施日期", ""),
            "replaces": meta.get("代替", ""),
            "relation": meta.get("采用关系", ""),
            "scope": extract_scope(text),
            "chars": len(text),
            "tables": text.count("<table"),
            "images": len(imgs),
            "source_pdf": e["file"],
            "note": e.get("note", ""),
        })

    # ---------------- README ----------------
    out: list[str] = []
    A = out.append
    A("# 汽轮发电机标准库（Markdown 知识库）")
    A("")
    A("面向 AI 问答的汽轮发电机行业标准本地知识库。原始 PDF 经 MinerU 云端 OCR/版面解析"
      "转成 Markdown：**保留全部条款、表格、公式与插图**；剔除封面、版权页、目次、前言、"
      "规范性引用文件、参考文献、起草单位等不承载技术信息的套话。表格经 `pipeline` 模型"
      "二次校正，公式编号做了修复，插图统一限宽到 390px，公式按 GitHub 的渲染规则逐条校正（规则见 "
      "[docs/清洗规则.md](docs/清洗规则.md)）。")
    A("")
    total_chars = sum(r["chars"] for r in rows)
    A(f"> **收录** {len(rows)} 项标准 ｜ 约 {total_chars / 10000:.1f} 万字 ｜ "
      f"{sum(r['tables'] for r in rows)} 张表格 ｜ {sum(r['images'] for r in rows)} 张插图 ｜ "
      f"一份标准一个 `.md` 文件")
    A("")
    A("> 镜像仓库：[GitHub](https://github.com/ser1993ching/turbine-generator-standards) ｜ "
      "[Gitee](https://gitee.com/yangwei01/turbine-generator-standards)")
    A("")
    A("## 怎么用")
    A("")
    A("- **AI 问答 / RAG**：先读本文件定位标准，再把 `standards/` 下对应的 `.md` 整篇喂给模型；"
      "文件开头有 YAML 元数据（标准号、发布/实施日期、代替关系、采用关系），可直接作为检索过滤条件。")
    A("- **人工查阅**：正文保留了 `<!-- 第 x-y 页 -->` 页码锚点，可回溯到纸质原件页码。")
    A("- **增补/更新标准**：把 PDF 放进 `inventory.py` 里登记 → `scripts/convert.py` → "
      "`scripts/clean.py` → `scripts/build_index.py`，索引自动重建。详见 [docs/维护流程.md](docs/维护流程.md)。")
    A("")
    A("## 目录")
    A("")
    A("| 分类 | 数量 |")
    A("|---|---|")
    for key, name in CATEGORIES.items():
        cnt = sum(1 for r in rows if r["cat"] == key)
        if cnt:
            A(f"| [{name}](#{anchor_for(name)}) | {cnt} |")
    A(f"| **合计** | **{len(rows)}** |")
    A("")

    for key, name in CATEGORIES.items():
        group = [r for r in rows if r["cat"] == key]
        if not group:
            continue
        A(f"## {name}")
        A("")
        for r in group:
            extra = []
            if r["implement"]:
                extra.append(f"实施 {r['implement']}")
            if r["relation"]:
                extra.append(r["relation"])
            if r["replaces"]:
                extra.append(f"代替 {r['replaces']}")
            tail = f"（{'；'.join(extra)}）" if extra else ""
            A(f"### [{r['std_no']} {r['title']}]({r['link']})")
            A("")
            if r["scope"]:
                A(f"{r['scope']}")
                A("")
            A(f"<sub>{r['file']} ｜ {r['chars']} 字 ｜ 表格 {r['tables']} ｜ 插图 {r['images']}{tail}</sub>")
            A("")
        A("")

    A("---")
    A("")
    A("## 来源与去重")
    A("")
    A(f"原始 PDF 目录：`{data['source_dir']}`，共 {data['stats']['source_total']} 个文件；"
      f"去掉被新版代替与重复拷贝后入库 {data['stats']['kept']} 项。"
      "**同一标准存在多个版本时，一律只收最新版**。逐条决策见 "
      "[docs/来源与去重.md](docs/来源与去重.md)。")
    A("")
    A("## 声明")
    A("")
    A("本仓库仅作技术资料检索索引使用，标准正文版权归各自发布机构所有。"
      "工程判定请以正式出版的标准原件为准。")
    A("")

    README.write_text("\n".join(out), encoding="utf-8", newline="\n")

    # ---------------- index.json ----------------
    (PROJECT_DIR / "index.json").write_text(
        json.dumps({
            "generated_from": "scripts/build_index.py",
            "source_dir": data["source_dir"],
            "stats": {
                "count": len(rows),
                "chars": total_chars,
                "tables": sum(r["tables"] for r in rows),
                "images": sum(r["images"] for r in rows),
            },
            "categories": CATEGORIES,
            "standards": rows,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )

    # ---------------- docs/来源与去重.md ----------------
    docs = PROJECT_DIR / "docs"
    docs.mkdir(exist_ok=True)
    src: list[str] = []
    S = src.append
    S("# 来源与去重决策")
    S("")
    S(f"原始 PDF 目录：`{data['source_dir']}`")
    S("")
    S(f"共 {data['stats']['source_total']} 个 PDF 文件：**入库 {data['stats']['kept']} 项**，"
      f"排除 {data['stats']['excluded']} 项（被新版代替 / 同一标准的重复拷贝）。")
    S("")
    S("本表由 `scripts/build_index.py` 根据 `scripts/inventory.py` 自动生成，"
      "修改收录范围请改 `inventory.py`。")
    S("")
    S("## 入库清单")
    S("")
    S("| 分类 | 标准 | 文件 | 说明 |")
    S("|---|---|---|---|")
    for r in rows:
        S(f"| {r['cat_name']} | {r['std_no']} {r['title']} | `{r['source_pdf']}` | {r['note'] or '—'} |")
    S("")
    S("## 已排除")
    S("")
    S("| 文件 | 排除理由 |")
    S("|---|---|")
    for e in data["excluded"]:
        S(f"| `{e['file']}` | {e['reason']} |")
    S("")
    (docs / "来源与去重.md").write_text("\n".join(src), encoding="utf-8")

    print(f"索引已生成：{README}（{len(rows)} 项）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

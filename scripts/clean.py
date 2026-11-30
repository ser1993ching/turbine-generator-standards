#!/usr/bin/env python
"""把 MinerU 原始产物清洗成「可直接做知识库」的 Markdown。

清洗边界（务必遵守，改动前先看 ``docs/清洗规则.md``）
-----------------------------------------------------
**只删「出版物套话」和「重复的导航结构」，任何技术内容一律保留。**

删除项：
1. MinerU 注入的 ``<style>`` 块（渲染辅助，非文档内容）；
2. 封面页：标准名称横幅、标准号、发布/实施日期、发布单位；
3. 版权页 / 出版物信息：中国标准出版社、地址、电话、开本印张、书号、定价、
   「版权专有 侵权必究」「举报电话」「如有印装差错」等；
4. 目次（正文标题已构成导航，目次属重复信息）；
5. 前言中的程序性套话：「本标准按照 GB/T 1.1—2009 给出的规则起草」
   「本标准由×××提出」「本标准由×××归口」「主要起草单位」「主要起草人」
   「参加起草单位」「本标准所代替标准的历次版本发布情况」以外的署名段落；
6. 与文档标题重复的正文首标题（如 前言之后再次出现的标准名称）。

**不删除**（明确保护）：
- 范围、规范性引用文件、术语和定义、正文全部条款、附录、参考文献；
- 前言中的「代替×××」「与前一版相比主要变化」「采用国际标准（IDT/MOD/NEQ）」
  与「一致性对应关系文件」——这些是判断标准适用性的关键信息；
- 表格、公式、图片及其引用；
- ``<!-- 第 x-y 页 -->`` 页码锚点（渲染不可见，用于回溯原文页码）。

每个被删行都会写入审计日志，便于逐条复核，避免"静默删除核心内容"。

用法
----
    python scripts/clean.py --dry-run          # 只报告，不落盘
    python scripts/clean.py                    # 清洗到 standards/
    python scripts/clean.py --only GBT 755-2019
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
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

from inventory import CATEGORIES, build  # noqa: E402

RAW_DIR = PROJECT_DIR / "_raw"
OUT_DIR = PROJECT_DIR / "standards"
IMG_DIR = OUT_DIR / "images"
REPORT_DIR = PROJECT_DIR / "_meta" / "clean_report"

# --------------------------------------------------------------------------- #
# 规则：全部使用 fullmatch，宁可漏删也不误删（误删无法回滚，漏删可迭代）
# --------------------------------------------------------------------------- #
GLOBAL_DROP = [
    # ---- 出版社 / 版权页 ----
    (r"版权专有\s*侵权必究[。.]?", "版权声明"),
    (r"版权专有\s*翻印必究[。.]?", "版权声明"),
    (r"中国标准出版社.*", "出版社"),
    (r"(?:学兔兔|标准分享网|标准下载网|标准下载站)\s*.*", "来源水印"),
    (r".{0,20}www\.[a-z0-9\-]+\.(?:com|cn|net|org).{0,20}", "网址水印"),
    (r"如有印装差错.*调换", "印刷差错声明"),
    (r"举报电话[:：].*", "举报电话"),
    (r"书\s*号[:：].*", "书号"),
    (r"定\s*价[:：].*\s*元", "定价"),
    (r"中国标准出版社(出版发行|秦皇岛印刷厂印刷)?", "出版社"),
    (r"各地新华书店经销", "发行渠道"),
    (r"网\s*址\s*www\.spc\.net\.cn", "出版社网址"),
    (r"总编室[:：].*", "出版社电话"),
    (r"发行中心[:：].*", "出版社电话"),
    (r"读者服务部[:：].*", "出版社电话"),
    (r"开本\s*\d+\s*[×x]\s*\d+.*", "开本印张"),
    (r"\d{4}\s*年\s*\d+\s*月第[一二三四]版.*", "版次"),
    (r"北京市[^\n]{4,40}\d{6}\s*[)）]?", "地址"),
    # ---- 前言程序性套话 ----
    (r"本(?:标准|文件|部分|规范|导则)(?:是|系)?按照\s*GB/T\s*1\.1[^。]*?(?:起草|编写|制定)的?[。.]?",
     "起草依据GB/T 1.1"),
    (r"本(?:标准|文件|部分|规范|导则)(?:是|系)?按照\s*《?标准化工作导则》?[^。]*起草的?[。.]?", "起草依据导则"),
    (r"本(?:标准|文件|部分|规范|导则)由[^。]{2,60}提\s*出[。.]?", "提出单位"),
    (r"本(?:标准|文件|部分|规范|导则)由[^。]{2,60}归\s*口[。.]?", "归口单位"),
    (r"本(?:标准|文件|部分|规范|导则)(?:主要|负责)?起\s*草单位[:：].*", "起草单位"),
    (r"本(?:标准|文件|部分|规范|导则)(?:参加|主要参加)起草单位[:：].*", "参加起草单位"),
    (r"本(?:标准|文件|部分|规范|导则)(?:主要)?起草人[:：].*", "起草人"),
    (r"本(?:标准|文件|部分|规范|导则)在执行过程中的意见或建议反馈至.*", "意见反馈地址"),
    # ---- 封面残留 ----
    (r"中华人民共和国", "封面国名"),
    (r"(国家|机械行业|电力行业|石油化工行业|工程建设)标准", "封面标准类型"),
    (r"\d{4}\s*[-—–]\s*\d{2}\s*[-—–]\s*\d{2}\s*发\s*布", "发布日期"),
    (r"\d{4}\s*[-—–]\s*\d{2}\s*[-—–]\s*\d{2}\s*实\s*施", "实施日期"),
    (r"中华人民共和国[^。]{2,40}(委员会|部|总局|局)\s*发\s*布", "发布单位"),
    (r".{0,20}(?:部|总局|委员会)\s*发\s*布", "发布单位"),
    (r"[IⅠ]\s*C\s*S\s*\d+\.\d+.*", "ICS 分类号"),
    (r"CCS\s+[A-Z]\s*\d+.*", "CCS 分类号"),
]

# 标题级规则：整行匹配即丢弃该标题行
GLOBAL_DROP_HEADING = [
    (r"(?i)(#{1,4})\s*中华人民共和国(国家|机械行业|电力行业|石油化工行业)?标准", "封面横幅标题"),
    (r"(?i)(#{1,4})\s*目\s*[次录]", "目次标题"),
]

# 正文起点锚点：命中即认为「之前的都是封面/前置页」
BODY_ANCHOR = re.compile(
    r"^#{1,4}\s*(前\s*言|引\s*言|目\s*[次录]|SOMMAIRE|CONTENTS?|范\s*围|1\s*范\s*围|1\s*\.\s*范围|"
    r"1\s*应用范围|1\s*(?:主题内容与|主要内容与)?适用范围|第\s*1\s*章)", re.I
)

# 目次标题（中/英/法）
TOC_HEADING = re.compile(
    r"^#{1,4}\s*(?:目\s*[次录]|SOMMAIRE|CONTENTS?|Table\s+of\s+contents|Содержание)\s*$",
    re.I,
)

# 目次条目特征（用于定位目次区间终点）：
#   1) `1 范围 …… 1` / `前言....III` / `附录 A …… 5`（带点线或 …）
#   2) `F.1 产品合格证 35`（OCR 丢掉点线，只剩单个空格 + 页码）
#      这种情况必须同时要求「行首是条款号」才认，否则正文里以数字结尾的行会被误吃。
TOC_LINE = re.compile(r"^(.*?)(?:[.。·⋅…]{2,}|\s{2,})\s*([IVXivx\u2160-\u217F]+|\d{1,3})\s*$")
TOC_LINE_NOPAGE = re.compile(
    r"^(?:\d+(?:\.\d+)*|[A-Z](?:\.\d+)+|附录\s*[A-Z]|第\s*\d+\s*章|参考文献|参考文件)"
    r"\s+(?:\S.*?\s+)?(\d{1,3})\s*$"
)


TOC_LINE_DOT = re.compile(r"^.{1,60}?\s*[·⋅]\s*$")  # 只有中点、没有页码的目次条目
# 双栏目次被 MinerU 拆开后，页码会单独成行：`· 12` / `· III`
TOC_LINE_PAGENUM = re.compile(r"^[·⋅]\s*(?:\d{1,3}|[IVXivx\u2160-\u217F]{1,6})\s*$")


def _is_toc_entry(s: str) -> bool:
    return bool(TOC_LINE.match(s) or TOC_LINE_NOPAGE.match(s)
                or TOC_LINE_DOT.match(s) or TOC_LINE_PAGENUM.match(s))

# 尾部套话块：IEC 标准末尾的读者问卷/邮资回函（中/英/法）。
# 这类块一旦出现，后面不会再有条款，所以直接截断到文末。
DISPLAY_BLOCK = re.compile(r"(?<!\\)\$\$([\s\S]+?)(?<!\\)\$\$")  # 块级公式

TAIL_CUT = [
    re.compile(r"(?i)^the IEC would like to offer you the best quality standards possible"),
    re.compile(r"(?i)^la CEI ambitionne de vous offrir les meilleures normes possibles"),
    re.compile(r"(?i)^(?:IEC\s+)?customer service cent(?:re|er)\s*\(CSC\)"),
    re.compile(r"(?i)^centre du service client[eè]le\s*\(CSC\)"),
    re.compile(r"(?i)^(?:reader'?s? (?:survey|questionnaire)|questionnaire)\s*$"),
]

# 尾部截断的保护阀：文中后面若还有编号条款，说明不是文末，不能截
NUMBERED_HEADING = re.compile(r"^#{1,4}\s*\d+(?:\.\d+)*\s*\S")


IMG_REF = re.compile(r"(!\[[^\]]*\])\((images/[^)]+)\)")

# 句子级套话：可能和核心内容挤在同一行（例如前言里「——改…。本标准由××提出。」），
# 所以不能删整行，只能把句子挖掉。
SENTENCE_DROP = [
    # 本标准/本文件/本部分 由×××提出 / 归口 / 归档 / 负责解释 / 负责起草 …
    (re.compile(r"本(?:标准|文件|部分|规范|导则)由[^。．]{2,200}?"
                r"(?:提出并归口|提出、归口并解释|提出并解释|提\s*出|归\s*口|归\s*档"
                r"|负责解释|负责起草|负责修订|组织起草)[^。．]{0,80}[。．]?"),
     "提出/归口/起草方"),
    (re.compile(r"本(?:标准|文件|部分|规范|导则)在执行过程中的意见或建议反馈至[^。．]*[。．]?"),
     "意见反馈地址"),
    # 本部分负责起草单位：… / 本部分参加起草单位：…
    (re.compile(r"本(?:标准|文件|部分|规范|导则)(?:负责|主要|参加|主要参加)?起草单位"
                r"[：:；;][^。．]*[。．]?"), "起草单位"),
    (re.compile(r"本(?:标准|文件|部分|规范|导则)主要起草人[：:]?[^。．]*[。．]?"), "起草人"),
    (re.compile(r"本(?:标准|文件|部分|规范|导则)由[^。．]{2,200}?(?:负责起草|负责修订)"
                r"[^。．]{0,120}[。．]?"), "起草方"),
]
# MinerU 在图片 alt 文字为空时会输出 "](images/xxx.jpg)"（丢失！[] 前缀），需修复
BROKEN_IMG = re.compile(r"^\]\((images/[^)]+)\)\s*$", re.M)
TABLE_STYLE = re.compile(r'(<table)\s+style="[^"]*"')

# --------------------------------------------------------------------------- #
# 章节级删除：整节去掉（前言 / 规范性引用文件 / 参考文献）
# 这三类是“查标准”时不需要的导航信息，已于 YAML 里保留代替关系/采用关系。
# 若要保留某一类，把它从下面的列表里注掉即可。
# --------------------------------------------------------------------------- #
DROP_SECTIONS = [
    (re.compile(r"^#{1,4}\s*(?:前\s*言|Foreword|AVANT-PROPOS|PR[ÉE]AMBULE)\s*$", re.I), "前言"),
    (re.compile(r"^#{1,4}\s*(?:\d+(?:\.\d+)*\.?\s*)?"
                r"(?:规范性引用文件|引用标准|引用文件|Normative references?"
                r"|R[ée]f[ée]rences normatives)\s*$", re.I), "规范性引用文件"),
    (re.compile(r"^#{1,4}\s*(?:\d+(?:\.\d+)*\.?\s*)?"
                r"(?:参考文献|Bibliography|Bibliographie|References)\s*$", re.I), "参考文献"),
]

# 修复无法渲染的公式编号：`\tag{……(1}` / `\tag{\( \cdots\cdots(4) \}` → `\tag{1}`
BROKEN_TAG = re.compile(r"\\tag\{([^{}]*)\}?")


def fix_math_tags(text: str, audit: list[str]) -> tuple[str, int]:
    """把残缺的 tag 标记收干净。

    MinerU 会把公式编号误识别成「tag + 一串点线 + 括号编号」，中间还夹着残缺的
    行内公式定界符；这类内容会让 KaTeX / MathJax 报错，并把后面的正文当公式吞掉。
    正常编号（tag 1、tag A.1）一概不动。
    """
    n = 0

    def repl(m: re.Match) -> str:
        nonlocal n
        body = m.group(1)
        if not re.search(r"\\\(|……|\\cdots|\\\.\.\.|\\\\", body):
            return m.group(0)
        num = re.search(r"(\d+)", body)
        n += 1
        return f"\\tag{{{num.group(1)}}}" if num else ""

    out = BROKEN_TAG.sub(repl, text)
    if n:
        audit.append(f"[公式] 修复残缺 \\tag 编号 {n} 处")
    return out, n


# 所有公式（块级 + 行内），用于逐个体检/修复公式体
MATH_SPAN = re.compile(
    r"(?<!\\)\$\$[\s\S]+?(?<!\\)\$\$|(?<!\\)\$(?!\$)(?:\\.|[^$\\\n])*?(?<!\\)\$(?!\$)"
)


def fix_math_tokens(text: str, audit: list[str]) -> tuple[str, int]:
    """修 MinerU 在公式体内部留下的「不合法 LaTeX」。

    这几种写法 KaTeX / MathJax 会直接报错，公式位置变成红字错误：
      - 公式里又套了一层 `\\(` `\\)` 定界符（跟外层 `$` 重复）；
      - `\\stackrel{\\left.}{}` / `\\stackrel{\\right.}{}` —— `\\left.` 没有配对的
        `\\right.`，属于 OCR 残留，视觉上本来就不显示任何东西；
      - `\\text{...}` 里出现 `^` `_`（文本模式不认，`_` 改成 `\\_`、`^` 直接去掉）；
      - 花括号/`\\left`/`\\right` 不配对（只补够或删多，不动内容）。
    """
    n = 0

    def unescaped_count(body: str, ch: str) -> int:
        """数不被反斜杠转义的括号：`\\{` 是字面大括号，不参与配对计算。"""
        return sum(1 for i, c in enumerate(body) if c == ch and (i == 0 or body[i - 1] != "\\"))

    def fix_text_args(body: str) -> str:
        """`\\text{...}` 是文本模式，里面的 `^` `_` 不合法；花括号可能嵌套，手工配对。"""
        nonlocal n
        out = []
        i = 0
        while True:
            j = body.find("\\text", i)
            if j < 0:
                out.append(body[i:])
                break
            k = j + 5
            while k < len(body) and body[k] in " \t":
                k += 1
            if k >= len(body) or body[k] != "{":
                out.append(body[i:k])
                i = k
                continue
            depth = 0
            end = k
            while end < len(body):
                if body[end] == "{" and (end == 0 or body[end - 1] != "\\"):
                    depth += 1
                elif body[end] == "}" and (end == 0 or body[end - 1] != "\\"):
                    depth -= 1
                    if depth == 0:
                        break
                end += 1
            inner = body[k + 1:end]
            fixed = inner.replace("^", "").replace("_", "\\_")
            if fixed != inner:
                n += 1
            out.append(body[i:k + 1])
            out.append(fixed)
            out.append("}")
            i = end + 1
        return "".join(out)

    def balance(body: str) -> str:
        nonlocal n
        out = body
        left, right = "\\left", "\\right"
        if len(re.findall(r"\\left(?![a-zA-Z])", out)) != len(re.findall(r"\\right(?![a-zA-Z])", out)):
            out = out.replace(left + ".", "").replace(right + ".", "")
            n += 1
        opens, closes = unescaped_count(out, "{"), unescaped_count(out, "}")
        if opens != closes:
            n += 1
            if closes > opens:                      # 删掉多余的 }
                for _ in range(closes - opens):
                    i = out.rfind("}")
                    out = out[:i] + out[i + 1:]
            else:                                   # 补上缺少的 }
                out = out + "}" * (opens - closes)
        return out

    def repair(m: re.Match) -> str:
        nonlocal n
        span = m.group(0)
        block = span.startswith("$$")
        body = span[2:-2] if block else span[1:-1]
        new = body
        if "\\(" in new or "\\)" in new:
            new = new.replace("\\(", "").replace("\\)", "")
            n += 1
        for cmd in ("left", "right"):
            new = re.sub(r"\\stackrel\s*\{\s*\\" + cmd + r"\.\s*\}\s*\{\s*\}", "", new)
        new = fix_text_args(new)
        new = balance(new)
        if new == body:
            return span
        return ("$$" + new + "$$") if block else ("$" + new + "$")

    out = MATH_SPAN.sub(repair, text)
    if n:
        audit.append(f"[公式] 修复公式体内的不合法 LaTeX {n} 处")
    return out, n


def fix_math_spacing(text: str, audit: list[str]) -> tuple[str, int]:
    """让行内公式满足 GitHub / Gitee 的渲染前置条件。

    实测（GitHub 官方 /markdown 接口，见 docs/清洗规则.md）：
      ✗ `甲：$x$`  `甲，$x$`  `甲（$x$）`  —— 定界符紧贴中文或中文标点，整段被当普通文本
      ✓ `甲： $x$`  `甲 $x$`                —— 开定界符前必须是空白、行首或单元格起点
      ✗ `$x$5`  `$x$mm`                    —— 闭定界符后紧跟数字/字母，同样不渲染
      ✓ `$x$，`  `$x$%`  `<td>$x$</td>`     —— 后接标点或位于单元格首，正常渲染

    PDF 转出来的公式几乎都是「中文+标点+公式」紧贴，因此只在必要时补空格：
    开定界符前一个字符既非空白也非 `>` 时补一个空格；闭定界符后紧跟数字或
    ASCII 字母时补一个空格；定界符内侧的多余空白去掉。数学内容一个字符不动。
    """
    n = 0
    display = re.compile(r"(?<!\\)\$\$[\s\S]+?(?<!\\)\$\$")
    inline = re.compile(r"(?<!\\)\$(?!\$)((?:\\.|[^$\\\n])*?)(?<!\\)\$(?!\$)")

    def wrap(chunk: str) -> str:
        nonlocal n
        out: list[str] = []
        pos = 0
        for m in inline.finditer(chunk):
            body = m.group(1)
            if not body.strip():
                continue
            head = chunk[pos:m.start()]
            fixed = body.strip()
            # 行内公式里的 `_` 会被 Markdown 当成强调标记：像 `\mathrm{T}_{1}` 这种
            # 「`_` 两侧都是标点」的下划线同时满足开启/闭合条件，同一段落里出现两处
            # 就会配成 `<em>`，整段公式失效（实测见 docs/清洗规则.md）。
            # 写成 HTML 实体 `&#95;` 后，GitHub 先解码再交给 MathJax，渲染结果不变。
            if "_" in fixed:
                shielded = re.sub(r"(?<=[^\w\s])_(?=[^\w\s])", "&#95;", fixed)
                if shielded != fixed:
                    n += 1
                    fixed = shielded
            prev = head[-1:] or ""
            lead = " " if prev and not prev.isspace() and prev != ">" else ""
            after = chunk[m.end():m.end() + 1]
            tail = " " if after and after.isascii() and after.isalnum() else ""
            if lead or tail or fixed != body:
                n += 1
            out.append(head)
            out.append(f"{lead}${fixed}${tail}")
            pos = m.end()
        out.append(chunk[pos:])
        return "".join(out)

    # 块级公式不参与（自成一段，本身即可渲染），按块级公式切成若干段分别处理
    pieces: list[str] = []
    last = 0
    for m in display.finditer(text):
        pieces.append(wrap(text[last:m.start()]))
        pieces.append(m.group(0))
        last = m.end()
    pieces.append(wrap(text[last:]))
    result = "".join(pieces)
    if n:
        audit.append(f"[公式] 修正定界符与中文紧贴（GitHub 不渲染）{n} 处")
    return result, n


def fix_math_blocks(text: str, audit: list[str]) -> tuple[str, int]:
    """修两类「整块不渲染」的公式（实测见 docs/清洗规则.md）：

    1. 行内 `$...$` 里出现 `\\begin{array}` 等环境 —— GitHub 压根不把行内公式里的
       环境当公式，直接当普通文本输出；改成块级 `$$...$$` 才能渲染。
    2. `$$...$$` 块的首行以 `- `（负号+空格）开头时，会被当成无序列表，整块解散；
       在行首插一个空组 `{}`（TeX 里不产生任何字符）就能避开。
    """
    n = 0

    def fix_body(body: str) -> str:
        nonlocal n
        lines = body.split("\n")
        for i, ln in enumerate(lines):
            if re.match(r"^\s*(?:[-+*]|\d+[.)])\s+\S", ln):
                lines[i] = re.sub(r"^(\s*)", r"\1{}", ln)
                n += 1
        return "\n".join(lines)

    def block_repl(m: re.Match) -> str:
        return f"$${fix_body(m.group(1))}$$"

    text = DISPLAY_BLOCK.sub(block_repl, text)

    def inline_repl(m: re.Match) -> str:
        nonlocal n
        body = m.group(1).strip()
        if "\\begin{" not in body:
            return m.group(0)
        n += 1
        return f"\n\n$$\n{fix_body(body)}\n$$\n\n"

    text = re.sub(r"(?<!\\)\$(?!\$)((?:\\.|[^$\\\n])*?)(?<!\\)\$(?!\$)", inline_repl, text)
    if n:
        audit.append(f"[公式] 行内环境公式改块级 / 块级行首列表标记转义 {n} 处")
    return text, n


def drop_sections(lines: list[str], audit: list[str]) -> list[str]:
    """按标题层级整节删除（前言 / 规范性引用文件 / 参考文献）。"""
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        hit = next((why for pat, why in DROP_SECTIONS if pat.match(line.strip())), None)
        if hit is None:
            out.append(line)
            i += 1
            continue
        level = len(line) - len(line.lstrip("#"))
        j = i + 1
        while j < n:
            s = lines[j].strip()
            if s.startswith("#"):
                lv = len(s) - len(s.lstrip("#"))
                if lv <= level:
                    break
            j += 1
        audit.append(f"[整节删除:{hit}] {line.strip()}（共 {j - i} 行）")
        i = j
    return out


def _fullmatch(line: str) -> tuple[str, str] | None:
    s = line.strip()
    if not s:
        return None
    for pat, why in GLOBAL_DROP:
        if re.fullmatch(pat, s):
            return pat, why
    return None


def extract_meta(entry: dict, preamble: list[str], body: str) -> dict:
    """从前置页与正文抽取元数据。"""
    joined = "\n".join(preamble)
    meta: dict[str, str] = {}

    # 标准号：优先用「GB/T 11021—2014」式行，其次用清单里的 id
    m = re.search(r"^((?:GB|JB|DL|IEC|IEEE|GOST|NB|NEA)[^\n]{0,40}?[—\-–]\s*\d{4})", joined, re.M)
    if m:
        meta["标准号"] = re.sub(r"\s+", " ", m.group(1)).strip()
    else:
        meta["标准号"] = entry["id"].replace("_", " ")

    meta["标准名称"] = entry["title"]

    # 英文名：前置页里的纯拉丁标题行
    for line in preamble:
        s = line.strip().lstrip("#").strip()
        if len(s) > 12 and re.fullmatch(r"[A-Za-z0-9 ,;:()\-–—/.'’&%\[\]]+", s) \
                and not s.upper().startswith(("ICS", "CCS")) and s.count(" ") >= 3:
            meta["英文名称"] = s
            break

    # 发布/实施
    for line in preamble:
        m = re.search(r"(\d{4}\s*[-—–]\s*\d{2}\s*[-—–]\s*\d{2})\s*发\s*布", line)
        if m:
            meta["发布日期"] = re.sub(r"\s", "", m.group(1)).replace("—", "-").replace("–", "-")
        m = re.search(r"(\d{4}\s*[-—–]\s*\d{2}\s*[-—–]\s*\d{2})\s*实\s*施", line)
        if m:
            meta["实施日期"] = re.sub(r"\s", "", m.group(1)).replace("—", "-").replace("–", "-")

    # 发布单位
    for line in preamble:
        m = re.fullmatch(r"(中华人民共和国[^。]{2,40}(?:委员会|部|总局|局)|中国[^。]{2,30}(?:协会|学会|联合会))\s*发\s*布",
                         line.strip(), re.M)
        if m:
            meta["发布单位"] = m.group(1)
            break
    else:
        for line in preamble:
            if re.fullmatch(r"(国家能源局|国家标准化管理委员会|国家市场监督管理总局"
                            r"|国家发展和改革委员会|国家质量监督检验检疫总局)", line.strip()):
                meta["发布单位"] = line.strip()
                break

    # 中文数字日期：「二〇二三年三月」→ 2023-03
    _CN = {c: i for i, c in enumerate("〇一二三四五六七八九")}
    _CN["零"] = 0
    for line in preamble:
        m = re.fullmatch(r"([〇零一二三四五六七八九]{4})\s*年\s*([〇零一二三四五六七八九十]{1,3})\s*月",
                         line.strip())
        if not m:
            continue
        year = "".join(str(_CN[c]) for c in m.group(1))
        mon_txt = m.group(2)
        if mon_txt == "十":
            month = 10
        elif mon_txt.startswith("十"):
            month = 10 + _CN[mon_txt[1]]
        elif mon_txt.endswith("十"):
            month = _CN[mon_txt[0]] * 10
        else:
            month = int("".join(str(_CN[c]) for c in mon_txt))
        meta["发布日期"] = f"{year}-{month:02d}"
        break

    # 代替标准
    m = re.search(r"代\s*替\s*((?:GB|JB|DL|IEC|IEEE)[^\n《]{0,40}?[—\-–]\s*\d{4})", joined)
    if m:
        meta["代替"] = re.sub(r"\s+", " ", m.group(1)).strip()
    else:
        m = re.search(r"本标准代替\s*((?:GB|JB|DL|IEC|IEEE)[^\n《]{0,40}?[—\-–]\s*\d{4})", body)
        if m:
            meta["代替"] = re.sub(r"\s+", " ", m.group(1)).strip()

    # 采用国际标准关系
    m = re.search(r"(等同采用|修改采用|非等效采用)\s*((?:IEC|ISO|IEEE|EN)\s*[\d.\-:]+)", body)
    if m:
        rel = {"等同采用": "IDT", "修改采用": "MOD", "非等效采用": "NEQ"}[m.group(1)]
        meta["采用关系"] = f"{m.group(2).strip()} {rel}"
    else:
        m = re.search(r"\((IEC|ISO)\s*([\d.\-:]+)\s*,\s*(IDT|MOD|NEQ)\)", joined)
        if m:
            meta["采用关系"] = f"{m.group(1)} {m.group(2)} {m.group(3)}"

    # ---- 外文标准：从封面/前言捕获摘要、关键词、代替关系 ----
    m = re.search(r"^Abstract:\s*(.+)$", joined, re.M)
    if m:
        abstract_text = m.group(1).strip()
        kw = re.search(r"\s*Keywords?:\s*(.+)$", abstract_text)
        if kw:
            meta["关键词"] = kw.group(1).strip()
            abstract_text = abstract_text[: kw.start()].strip()
        meta["摘要"] = abstract_text
    m = re.search(r"^Keywords?:\s*(.+)$", joined, re.M)
    if m and "关键词" not in meta:
        meta["关键词"] = m.group(1).strip()
    m = re.search(r"(?:new |this )edition cancels? and replaces? the ([a-z]+) edition published in (\d{4})",
                  joined, re.I)
    if m:
        meta["代替"] = f"{m.group(1)} 版（{m.group(2)}）"
    m = re.search(r"IN PLACE OF\s+(.+)$", joined, re.M)
    if m:
        meta["代替"] = m.group(1).strip()
    m = re.search(r"^Edition\s+([\d.]+)\s+(\d{4}-\d{2})", joined, re.M)
    if m:
        meta["发布日期"] = m.group(2)

    return meta


def _toc_continuation(lines: list[str], i: int) -> bool:
    """判断 lines[i] 是否为「因换行而被切断的目次条目」。

    这类行自身不带页码点线（例如长标题被排版折行），但下一非空行是正常目次条目。
    只有这种情况下才允许删它 —— 避免把正文的编号条款误当成目次吃掉。
    """
    for j in range(i + 1, min(i + 4, len(lines))):
        nxt = lines[j].strip()
        if not nxt:
            continue
        return _is_toc_entry(nxt)
    return False


def strip_toc(lines: list[str], audit: list[str]) -> list[str]:
    """删除「目次/目录」整节：标题行 + 后续形如「1 范围....1」的条目，直到下一个标题。"""
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if TOC_HEADING.match(line.strip()):
            audit.append(f"[目次] 整节删除（标题：{line.strip()}）")
            i += 1
            dropped = 0
            while i < n:
                s = lines[i].strip()
                if not s:
                    i += 1
                    continue
                if s.startswith("#"):
                    break
                if _is_toc_entry(s) or re.match(r"^附录\s*[A-Z]", s) or _toc_continuation(lines, i):
                    dropped += 1
                    i += 1
                    continue
                break
            audit.append(f"[目次] 删除条目 {dropped} 行")
            continue
        out.append(line)
        i += 1
    return out


def clean_document(entry: dict, text: str) -> tuple[str, dict, list[str]]:
    audit: list[str] = []
    text = text.replace("\r\n", "\n")

    # 1) 去掉 MinerU 注入的 <style> 块
    text, n_style = re.subn(r"<style>.*?</style>\s*", "", text, flags=re.S)
    if n_style:
        audit.append(f"[渲染] 删除注入样式块 {n_style} 处")

    lines = text.split("\n")

    # 2) 定位正文起点，切出前置页（仅用于抽取元数据 + 丢弃封面）
    #    优先使用 inventory 里为该文档显式指定的 body_start（外文标准统一切到第 1 章）
    anchor_re = BODY_ANCHOR
    if entry.get("body_start"):
        anchor_re = re.compile(entry["body_start"])
    anchor_idx = None
    for idx, line in enumerate(lines):
        if anchor_re.match(line.strip()):
            anchor_idx = idx
            break

    if anchor_idx is None:
        preamble, body_lines = [], lines
        audit.append("[封面] 未找到正文起点锚点，保留全部内容（仅做套话过滤）")
    elif anchor_re is not BODY_ANCHOR:
        # inventory 里显式指定了 body_start（外文标准）：信任显式声明，不受行数阈值限制
        preamble, body_lines = lines[:anchor_idx], lines[anchor_idx:]
        audit.append(f"[封面] 显式 body_start 命中，切除前置页 {anchor_idx} 行")
    elif anchor_idx > 80:
        preamble, body_lines = [], lines
        audit.append(f"[封面] 前置页 {anchor_idx} 行超过 80 行阈值，放弃整体切除（仅做套话过滤）")
    else:
        preamble, body_lines = lines[:anchor_idx], lines[anchor_idx:]
        audit.append(f"[封面] 切除前置页 {anchor_idx} 行")

    meta = extract_meta(entry, preamble, "\n".join(body_lines))
    shown = 0
    for line in preamble:
        if not line.strip():
            continue
        shown += 1
        if shown <= 40:
            audit.append(f"[封面] - {line.strip()[:160]}")
        elif shown == 41:
            audit.append("[封面] ...（其余前置页行已省略，总数见上行）")

    # 3) 删目次
    body_lines = strip_toc(body_lines, audit)

    # 3.5) 整节删除前言 / 规范性引用文件 / 参考文献
    body_lines = drop_sections(body_lines, audit)

    # 4) 逐行套话过滤（表格内部的行不动，避免破坏表格）
    out: list[str] = []
    in_table = False
    for line in body_lines:
        s = line.strip()
        if "<table" in s:
            in_table = True
        if in_table:
            out.append(line)
            if "</table>" in s:
                in_table = False
            continue
        hit_h = None
        for pat, why in GLOBAL_DROP_HEADING:
            if re.fullmatch(pat, s):
                hit_h = why
                break
        if hit_h:
            audit.append(f"[套话:{hit_h}] - {s}")
            continue
        hit = _fullmatch(line)
        if hit:
            audit.append(f"[套话:{hit[1]}] - {s}")
            continue
        # 4.5) 句子级挖删：套话可能和核心内容同行，只能挖句子
        stripped = line
        for pat, why in SENTENCE_DROP:
            new_stripped, n_sent = pat.subn("", stripped)
            if n_sent:
                audit.append(f"[套话句:{why}] 挖除 {n_sent} 句（原行：{s[:80]}）")
                stripped = new_stripped
        if stripped is not line and not stripped.strip():
            continue
        out.append(stripped if stripped.strip() else line)

    # 5) 正文首标题与文档标题重复 → 删除
    #    条件：出现在第一个带编号条款（如「## 1 范围」）之前，且文字与标题一致。
    #    这一层挡的是「封面标题 / 前言之后重复出现的标准名称」。
    title_norm = re.sub(r"\s+", "", entry["title"])
    cleaned: list[str] = []
    seen_clause = False
    for line in out:
        s = line.strip()
        if NUMBERED_HEADING.match(s):
            seen_clause = True
        m = re.fullmatch(r"#{1,4}\s*(.+?)\s*", s)
        if (not seen_clause and m and re.sub(r"\s+", "", m.group(1)) == title_norm):
            audit.append(f"[重复] - {s}")
            continue
        cleaned.append(line)
    out = cleaned

    # 7) 尾部套话块（IEC 读者问卷等）→ 截断到文末
    cut_at = None
    for i, line in enumerate(out):
        if any(p.match(line.strip()) for p in TAIL_CUT):
            cut_at = i
            break
    if cut_at is not None:
        rest = out[cut_at + 1:]
        if any(NUMBERED_HEADING.match(x.strip()) for x in rest):
            audit.append(f"[尾部] 第 {cut_at + 1} 行命中问卷特征，但其后仍有编号条款，不截断")
            out = [x for x in out if not any(p.match(x.strip()) for p in TAIL_CUT)]
        else:
            audit.append(f"[尾部] 自第 {cut_at + 1} 行起截断（问卷/回函），删除 {len(out) - cut_at} 行")
            out = out[:cut_at]

    # 6) 冗余样式属性（表格内联 style 对阅读无价值，但保留表格结构）
    joined = "\n".join(out)
    joined, n_style_attr = TABLE_STYLE.subn(r"\1", joined)
    if n_style_attr:
        audit.append(f"[表格] 去除内联样式属性 {n_style_attr} 处")

    # 6.5) 修复 MinerU 丢失的图片前缀 "](images/x.jpg)" → "![](images/x.jpg)"
    joined, n_broken = BROKEN_IMG.subn(r"![](\1)", joined)
    if n_broken:
        audit.append(f"[图片] 修复缺失方括号的图片引用 {n_broken} 处")

    # 6.55) 表格补丁先应用：补丁是按「原表 HTML 的 sha1」定位的，一旦后面的公式修复
    #       改了表格里的字符，sha1 对不上就白改了（坏表里的转义标签会落在公式里）。
    joined, _ = apply_table_fixes(entry["id"], joined, audit)

    joined, _ = fix_math_tags(joined, audit)

    # 6.7) 行内环境公式（\\begin{array} 等）改块级；块级行首列表标记转义
    joined, _ = fix_math_blocks(joined, audit)

    # 6.75) 修公式体内不合法的 LaTeX（嵌套定界符、残缺 env、括号不配对）
    joined, _ = fix_math_tokens(joined, audit)

    # 6.8) 行内公式定界符与中文紧贴时 GitHub/Gitee 不渲染，补空白
    joined, _ = fix_math_spacing(joined, audit)

    # 7) 收敛空行
    joined = re.sub(r"\n{3,}", "\n\n", joined).strip() + "\n"

    # 8) 组装：YAML front-matter + 主标题 + 正文
    lines_out = ["---"]
    lines_out.append(f"标准号: {meta.get('标准号', entry['id'])}")
    lines_out.append(f"标准名称: {entry['title']}")
    if meta.get("英文名称"):
        lines_out.append(f"英文名称: {meta['英文名称']}")
    lines_out.append(f"分类: {CATEGORIES[entry['cat']]}")
    if meta.get("发布日期"):
        lines_out.append(f"发布日期: {meta['发布日期']}")
    if meta.get("实施日期"):
        lines_out.append(f"实施日期: {meta['实施日期']}")
    if meta.get("代替"):
        lines_out.append(f"代替: {meta['代替']}")
    if meta.get("采用关系"):
        lines_out.append(f"采用关系: {meta['采用关系']}")
    if meta.get("发布单位"):
        lines_out.append(f"发布单位: {meta['发布单位']}")
    if meta.get("摘要"):
        lines_out.append(f"摘要: {meta['摘要']}")
    if meta.get("关键词"):
        lines_out.append(f"关键词: {meta['关键词']}")
    lines_out.append(f"原始文件: {entry['file']}")
    lines_out.append("---")
    lines_out.append("")
    lines_out.append(f"# {meta.get('标准号', entry['id'])} {entry['title']}")
    lines_out.append("")
    lines_out.append(joined)

    return "\n".join(lines_out), meta, audit


IMG_MAX_WIDTH = 390   # 正文图片显示宽度上限（px）；原图更窄则保持原始宽度

# 两种图片写法都要处理：Markdown `![alt](images/x.jpg)` 与表格里的 `<img src="images/x.jpg"/>`
MD_IMG = re.compile(r"!\[([^\]]*)\]\((images/[^)]+)\)")
HTML_IMG = re.compile(r"<img\b([^>]*?)src=\"(images/[^\"]+)\"([^>]*?)/?>", re.I)


def _img_width(path: Path) -> int | None:
    """读图片像素宽；读不到就返回 None（调用方回退到纯 Markdown 语法）。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size[0]
    except Exception:
        return None


def rewrite_images(text: str, img_id: str, img_index: dict | None = None) -> tuple[str, int]:
    """把图片引用改写成「带宽度限制的 HTML <img>」。

    为什么要用 HTML：Markdown 的 `![]()` 没有宽度语法，GitHub 上会按原图像素显示，
    1200px 宽的扫描图在正文里撑得很大。`<img width="...">` 在 GitHub / Gitee /
    Typora / VSCode 都能生效（`<style>` 注入在 GitHub 会被过滤，靠不住）。
    表格单元格里的图片 MinerU 本来就输出成 `<img>`，这里同样补上宽度。

    同时把 `images/xxx.jpg` 改写成 `images/<标准id>/xxx.jpg`，避免不同标准同名覆盖。
    """
    n = 0

    def build(name: str, alt_text: str) -> str:
        nonlocal n
        n += 1
        new_path = f"images/{img_id}/{name}"
        width = None
        if img_index and name in img_index:
            width = _img_width(img_index[name])
        extra = f' alt="{alt_text}"' if alt_text else ""
        if width is None:
            return f'<img src="{new_path}"{extra} />'
        return f'<img src="{new_path}"{extra} width="{min(width, IMG_MAX_WIDTH)}" />'

    def md_repl(m: re.Match) -> str:
        return build(Path(m.group(2)).name, m.group(1))

    def html_repl(m: re.Match) -> str:
        return build(Path(m.group(2)).name, "")

    text = MD_IMG.sub(md_repl, text)
    text, _ = HTML_IMG.subn(html_repl, text)
    return text, n


# 独占一行的图片（MinerU 的插图都是这种）
IMG_LINE = re.compile(r"^\s*(<img\b[^>]*/>)\s*$")


def normalize_image_lines(text: str) -> str:
    """让「独占一行的图片」前后各有一个空行。

    GitHub 遇到「整行只有一个图片」时会把它包成独立段落，紧接着的行就落在
    段落外面（HTML 裸露区），那里的 `$...$` 不会被当成公式 —— 图片后面的图注、
    符号说明里的公式就渲染不出来。加一个空行后这些文字回到正常段落，公式恢复。
    """
    out: list[str] = []
    for line in text.split("\n"):
        m = IMG_LINE.match(line)
        if m:
            if out and out[-1].strip():
                out.append("")
            out.append(m.group(1))
            continue
        if out and IMG_LINE.match(out[-1]) and line.strip():
            out.append("")
        out.append(line)
    return "\n".join(out)


TABLE_FIX_JSON = PROJECT_DIR / "scripts" / "table_fixes.json"


def apply_table_fixes(doc_id: str, text: str, audit: list[str]) -> tuple[str, int]:
    """应用 scripts/table_fixes.json 里的表格补丁（用 sha1 定位，不依赖位置）。"""
    if not TABLE_FIX_JSON.exists():
        return text, 0
    import hashlib

    fixes = json.loads(TABLE_FIX_JSON.read_text(encoding="utf-8")).get(doc_id) or []
    if not fixes:
        return text, 0
    by_sha = {f["sha1"]: f for f in fixes}
    n = 0

    def repl(m: re.Match) -> str:
        nonlocal n
        sha = hashlib.sha1(m.group(0).encode("utf-8")).hexdigest()[:16]
        f = by_sha.get(sha)
        if not f:
            return m.group(0)
        n += 1
        audit.append(f"[表格] 替换损坏表（{f.get('why', '')}，表{f.get('num') or '?'}）")
        # 补丁表是 clean_document 之后才注入的，公式定界符规则要再跑一次
        fixed, _ = fix_math_spacing(f["new"], [])
        return fixed

    return re.sub(r"<table.*?</table>", repl, text, flags=re.S), n


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep-existing", action="store_true",
                    help="已存在的输出不覆盖")
    args = ap.parse_args(argv)

    data = build()
    entries = data["entries"]
    if args.only:
        entries = [e for e in entries if e["id"] in set(args.only)]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not args.dry_run:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)

    done, skipped, problems = 0, [], []
    for e in entries:
        stem = Path(e["file"]).stem
        src_md = RAW_DIR / stem / f"{stem}.md"
        if not src_md.exists():
            skipped.append((e["id"], "原始 md 不存在"))
            continue

        text = src_md.read_text(encoding="utf-8")
        cleaned, meta, audit = clean_document(e, text)
        # 图片：先建立「文件名 → 实际路径」索引（MinerU 把图放在 images/part_0001/ 下）
        src_img = RAW_DIR / stem / "images"
        img_index: dict[str, Path] = {}
        if src_img.exists():
            for f in src_img.rglob("*"):
                if f.is_file():
                    img_index.setdefault(f.name, f)
        cleaned, n_img = rewrite_images(cleaned, e["id"], img_index)
        audit.append(f"[图片] 改写引用 {n_img} 处 → images/{e['id']}/（限宽 {IMG_MAX_WIDTH}px）")
        # 独占一行的图片前后补空行，否则图注里的公式在 GitHub 上不会被解析
        cleaned = normalize_image_lines(cleaned)

        out_md = OUT_DIR / f"{e['id']} {e['title']}.md".replace("/", "-")
        if not args.dry_run:
            out_md.write_text(cleaned, encoding="utf-8", newline="\n")
            # 图片：只复制 md 里真正引用到的（MinerU 会把页面装饰/裁图也抽出来，
            # 未引用的图会在仓库里白占几十 MB）；并展平到 images/<id>/。
            wanted = {Path(p).name for p in re.findall(r"images/[^)\"]+", cleaned)}
            dst_img = IMG_DIR / e["id"]
            copied = 0
            if dst_img.exists():
                shutil.rmtree(dst_img)
            if src_img.exists() and wanted:
                dst_img.mkdir(parents=True, exist_ok=True)
                for f in src_img.rglob("*"):
                    if f.is_file() and f.name in wanted:
                        shutil.copy2(f, dst_img / f.name)
                        copied += 1
            audit.append(f"[图片] 复制引用到的图片 {copied}/{len(wanted)} 张（其余未引用的丢弃）")
            REPORT_DIR.mkdir(parents=True, exist_ok=True)
            (REPORT_DIR / f"{e['id'].replace('/', '-')}.log").write_text(
                "\n".join(audit) + "\n", encoding="utf-8", newline="\n")

        # 完整性体检：正文章节数、表格数、图片数
        heads = len(re.findall(r"^#{2,3}\s", cleaned, re.M))
        tables = cleaned.count("<table")
        imgs = n_img
        chars = len(cleaned)
        if heads < 3:
            problems.append((e["id"], f"标题数仅 {heads}，可能解析失败"))
        if chars < 1500:
            problems.append((e["id"], f"正文字符数仅 {chars}，疑似内容缺失"))

        print(f"  {'○' if args.dry_run else '✓'} {e['id']:<22} "
              f"{chars:>7} 字  标题 {heads:>3}  表 {tables:>3}  图 {imgs:>3}  "
              f"审计 {len(audit):>3} 条")
        done += 1

    print(f"\n清洗完成 {done} 项")
    for sid, why in skipped:
        print(f"  ! 跳过 {sid}: {why}")
    if problems:
        print("  ⚠ 需人工复核：")
        for sid, why in problems:
            print(f"    - {sid}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

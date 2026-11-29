#!/usr/bin/env python
"""源 PDF 清单与去重决策。

本脚本是「哪些标准入库、哪些被新版替代」的唯一事实来源（single source of truth）。
转换脚本 convert.py 与索引脚本 build_index.py 都从这里读取决策，避免多处维护漂移。

用法：
    python scripts/inventory.py            # 打印清单与统计
    python scripts/inventory.py --json     # 输出 JSON（供其它脚本消费）
    python scripts/inventory.py --keep-list # 只输出待转换文件的绝对路径（一行一个）
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Windows 控制台默认 GBK，强制 UTF-8 避免中文乱码
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SOURCE_DIR = Path(r"D:\Desktop\0-市场配合项目资料\！！通用文件\00-国标")
PROJECT_DIR = Path(__file__).resolve().parent.parent
META_DIR = PROJECT_DIR / "_meta"

# --------------------------------------------------------------------------- #
# 分类：用于生成索引目录
# --------------------------------------------------------------------------- #
CATEGORIES = {
    "base": "基础通用标准",
    "generator": "发电机本体与试验",
    "excitation": "励磁系统",
    "operation": "运行、维护与故障诊断",
    "vibration": "振动与噪声",
    "material": "材料与关键部件",
    "oversight": "监造、水汽与反事故措施",
}

# --------------------------------------------------------------------------- #
# 清单：keep=True 入库；keep=False 被代替/重复，不入库
#   id    —— 规范化标识（也是输出文件名前缀）
#   title —— 标准中文名（去掉标准号）
# --------------------------------------------------------------------------- #
ENTRIES: list[dict] = [
    # ---------------- 基础通用 ----------------
    dict(id="GBT 755-2019", title="旋转电机 定额和性能", cat="base",
         file="GBT 755-2019 旋转电机 定额和性能.pdf",
         note="代替 GB/T 755-2008，故 2008 版不入库"),
    dict(id="IEC 60034-1-2010", title="旋转电机 性能与定额", cat="base",
         file="IEC 60034-1-2010 旋转电机_性能与定额.pdf", lang="en",
         body_start=r"^#{1,4}\s*1\s*Scope$",
         note="外文标准：正文起点显式切到第 1 章，其前的 IEC 版权页/目次/前言程序性条款一并归为套话"),
    dict(id="GBT 997-2008", title="旋转电机结构型式、安装型式及接线盒位置的分类（IM代码）", cat="base",
         file="GB_T 997-2008 旋转电机结构型式、安装型式及接线盒位置的分类(IM代码).pdf"),
    dict(id="GBT 11021-2014", title="电气绝缘 耐热性和表示方法", cat="base",
         file="GB_T 11021-2014 电气绝缘 耐热性和表示方法.pdf",
         note="代替 GB/T 11021-2007，故 2007 版不入库"),
    dict(id="GBT 11348.1-1999", title="旋转机械转轴径向振动的测量和评定 第1部分：总则", cat="base",
         file="GB_T 11348.1-1999 旋转机械转轴径向振动的测量和评定第1部分：总则.PDF"),
    dict(id="GBT 20160-2006", title="旋转电机绝缘电阻测试", cat="base",
         file="GB_T 20160-2006 旋转电机绝缘电阻测试.pdf"),
    dict(id="GBT 30121-2013", title="工业铂热电阻及铂感温元件", cat="base",
         file="GBT 30121-2013 工业铂热电阻及铂感温元件.pdf"),
    dict(id="Q-TORSION", title="关于汽轮发电机轴系扭应力设计准则", cat="base",
         file="关于汽轮发电机轴系扭应力设计准则.pdf"),

    # ---------------- 发电机本体与试验 ----------------
    dict(id="GBT 7064-2017", title="隐极同步发电机技术要求", cat="generator",
         file="GB_T 7064-2017 隐极同步发电机技术要求(OCR).pdf",
         note="代替 GB/T 7064-2008；同名文件另有纯扫描版，(OCR) 版带文字层，解析质量更好"),
    dict(id="IEC 60034-3-2005", title="隐极同步发电机技术要求（IEC 60034-3）", cat="generator",
         file="IEC 60034-3-2005 隐极同步发电机技术要求.pdf", lang="en",
         body_start=r"^#{1,4}\s*1\s*Scope$"),
    dict(id="IEEE C50.13-2005", title="Cylindrical-Rotor 50 and 60 Hz Synchronous Generators Rated 10 MVA and Above", cat="generator",
         file="IEEE C50.13-2005_ Cylindrical-Rotor 50 and 60 Hz Synchronous Generators Rated 10 MVA and Above.pdf",
         lang="en", body_start=r"^#{1,4}\s*1\.\s*Scope$"),
    dict(id="IEEE 115-2009", title="Test procedures for synchronous machines", cat="generator",
         file="IEEE 115-2009 Test procedures for synchronous machines.pdf",
         lang="en", body_start=r"^#{1,4}\s*1\.\s*Overview$"),
    dict(id="GOST 533-2000", title="Synchronous machines (GOST 533-2000, English)", cat="generator",
         file="GOST 533-2000 ENG.pdf",
         lang="en", body_start=r"^#{1,4}\s*1\s*Scope$"),
    dict(id="GBT 1029-2005", title="三相同步电机试验方法", cat="generator",
         file="GB_T 1029-2005 三相同步电机试验方法.pdf"),
    dict(id="GBT 20833-2007", title="旋转电机定子线棒及绕组局部放电的测量方法及评定导则", cat="generator",
         file="GB_T 20833-2007 旋转电机定子线棒及绕组局部放电的测量方法及评定导则.PDF"),

    # ---------------- 励磁系统 ----------------
    dict(id="DLT 843-2010", title="大型汽轮发电机励磁系统技术条件", cat="excitation",
         file="DL_T 843-2010 大型汽轮发电机励磁系统技术条件.pdf"),
    dict(id="GBT 7409.3-2007", title="同步电机励磁系统 大、中型同步发电机励磁系统技术要求", cat="excitation",
         file="GB_T 7409.3-2007 同步电机励磁系统 大、中型同步发电机励磁系统技术要求.pdf"),
    dict(id="JBT 7784-1995", title="透平同步发电机用交流励磁机 技术条件", cat="excitation",
         file="JB_T 7784-1995 透平同步发电机用交流励磁机 技术条件.pdf"),

    # ---------------- 运行、维护与故障诊断 ----------------
    dict(id="DLT 1164-2012", title="汽轮发电机运行导则", cat="operation",
         file="DL_T 1164-2012 汽轮发电机运行导则.pdf"),
    dict(id="DLT 970-2023", title="大型汽轮发电机非正常及特殊运行及维护导则", cat="operation",
         file="DL_T 970-2023 大型汽轮发电机非正常及特殊运行及维护导则.pdf",
         note="代替 DL/T 970-2005，故 2005 版不入库"),
    dict(id="JBT 10499-2005", title="透平型发电机非正常运行工况设计和应用导则", cat="operation",
         file="JB_T 10499-2005_透平型发电机非正常运行工况设计和应用导则.pdf"),
    dict(id="DLT 1525-2016", title="隐极同步发电机转子匝间短路故障诊断导则", cat="operation",
         file="DL_T 1525-2016 隐极同步发电机转子匝间短路故障诊断导则.pdf"),
    dict(id="JBT 8446-2013", title="隐极式同步发电机转子匝间短路测定方法", cat="operation",
         file="JB_T 8446-2013 隐极式同步发电机转子匝间短路测定方法.pdf",
         note="代替 JB/T 8446-2005，故两个 2005 版副本均不入库"),
    dict(id="JBT 8445-1996", title="三相同步发电机负序电流承受能力 试验方法", cat="operation",
         file="JB_T 8445-1996 三相同步发电机负序电流承受能力 试验方法.pdf"),
    dict(id="JBT 8439-2008", title="使用于高海拔地区的高压交流电机防电晕技术要求", cat="operation",
         file="JB_T 8439-2008 使用于高海拔地区的高压交流电机防电晕技术要求.pdf"),

    # ---------------- 振动与噪声 ----------------
    dict(id="GBT 6075.1-2012", title="机械振动 在非旋转部件上测量评价机器的振动 第1部分：总则", cat="vibration",
         file="振动噪声/GB_T 6075.1-2012 机械振动.在非旋转部件上测量评价机器的振动.第1部分：总则.pdf"),
    dict(id="GBT 6075.2-2012", title="机械振动 在非旋转部件上测量和评价机器的振动 第2部分", cat="vibration",
         file="振动噪声/GB_T 6075.2-2012 机械振动在非旋转部件上测量和评价机器的机械振动.第2部分.pdf"),
    dict(id="GBT 10069.1-2006", title="旋转电机噪声测定方法及限值 第1部分：旋转电机噪声测定方法", cat="vibration",
         file="振动噪声/GB_T 10069.1-2006 旋转电机噪声测定方法及限值 第1部分旋转电机噪声测定方法.pdf"),
    dict(id="GBT 10069.3-2008", title="旋转电机噪声测定方法及限值 第3部分：噪声限值", cat="vibration",
         file="振动噪声/GB_T 10069.3-2008 旋转电机噪声测定方法及限值 第３部分：噪声限值.pdf"),
    dict(id="GBT 20140-2016", title="隐极同步发电机定子绕组端部动态特性和振动测量方法及评定", cat="vibration",
         file="振动噪声/GB_T 20140-2016 隐极同步发电机定子绕组端部动态特性和振动测量方法及评定.pdf",
         note="代替 GB/T 20140-2006，故 2006 版不入库"),
    dict(id="GBT 7441-2008", title="汽轮机及被驱动机械发出的空间噪声的测量", cat="vibration",
         file="振动噪声/GB_T 7441-2008 汽轮机及被驱动机械发出的空间噪声的测量.pdf"),
    dict(id="JBT 10392-2013", title="透平型发电机定子机座、铁心动态特性和振动试验方法及评定", cat="vibration",
         file="振动噪声/JB_T 10392-2013 透平型发电机定子机座、铁心动态特性和振动试验方法及评定.pdf"),

    # ---------------- 材料与关键部件 ----------------
    dict(id="GBT 5231-2012", title="加工铜及铜合金牌号和化学成分", cat="material",
         file="材料/GB_T 5231-2012 加工铜及铜合金牌号和化学成分.pdf"),
    dict(id="GBT 5584.1-2009", title="电工用铜、铝及其合金扁线 第1部分：一般规定", cat="material",
         file="材料/GB_T 5584.1-2009 电工用铜、铝及其合金扁线 第1部分：一般规定.pdf"),
    dict(id="GBT 5584.2-2009", title="电工用铜、铝及其合金扁线 第2部分：铜扁线", cat="material",
         file="材料/GB_T 5584.2-2009 电工用铜、铝及其合金扁线 第2部分 铜扁线.pdf"),
    dict(id="GBT 6418-2008", title="铜基钎料", cat="material",
         file="材料/GB_T 6418-2008 铜基钎料.pdf"),
    dict(id="JBT 1268-2014", title="汽轮发电机Mn18Cr5系无磁性护环锻件 技术条件", cat="material",
         file="材料/JB_T 1268-2014 汽轮发电机Mn18Cr5系无磁性护环锻件 技术条件.pdf"),
    dict(id="JBT 1269-2014", title="汽轮发电机磁性环锻件技术条件", cat="material",
         file="材料/JB_T 1269-2014 汽轮发电机磁性环锻件技术条件.pdf"),
    dict(id="JBT 7030-2014", title="汽轮发电机Mn18Cr18N无磁性护环锻件 技术条件", cat="material",
         file="材料/JB_T 7030-2014 汽轮发电机Mn18Cr18N无磁性护环锻件 技术条件.pdf"),
    dict(id="JBT 7026-2004", title="50MW以下汽轮发电机转子锻件技术条件", cat="material",
         file="材料/JB_T 7026-2004 50MW以下汽轮发电机转子锻件技术条件.pdf"),
    dict(id="JBT 7029-2004", title="50MW以下汽轮发电机无磁性护环锻件技术条件", cat="material",
         file="材料/JB_T 7029-2004 50MW以下汽轮发电机无磁性护环锻件技术条件.pdf"),
    dict(id="JBT 8706-2014", title="50MW～200MW汽轮发电机无中心孔转子锻件技术条件", cat="material",
         file="材料/JB_T 8706-2014 50MW～200MW汽轮发电机无中心孔转子锻件技术条件.pdf"),
    dict(id="JBT 4272-1994", title="汽轮机锡基合金轴瓦技术条件", cat="material",
         file="JB_T 4272-1994 汽轮机锡基合金轴瓦技术条件.pdf"),
    dict(id="JBT 6229-2005", title="透平发电机转子气体内冷通风道检验方法及限值", cat="material",
         file="JB_T 6229-2005 透平发电机转子气体内冷通风道检验方法及限值.pdf"),

    # ---------------- 监造、水汽与反事故措施 ----------------
    dict(id="DLT 586-2008", title="电力设备监造技术导则", cat="oversight",
         file="DL_T 586-2008 电力设备监造技术导则.pdf"),
    dict(id="GBT 12145-2016", title="火力发电机组及蒸汽动力设备水汽质量标准", cat="oversight",
         file="GB_T 12145-2016 火力发电机组及蒸汽动力设备水汽质量标准.pdf"),
    dict(id="NEA 二十五项反措-2023", title="防止电力生产事故的二十五项重点要求（2023版）", cat="oversight",
         file="防止电力生产事故的二十五项重点要求-2023版.pdf"),
]

# --------------------------------------------------------------------------- #
# 被排除的文件：不转换，但必须留下理由，保证可追溯
# --------------------------------------------------------------------------- #
EXCLUDED: list[dict] = [
    dict(file="DL_T 970-2005 汽轮发电机非正常运行导则.pdf",
         reason="被 DL/T 970-2023 代替"),
    dict(file="GB_T 11021-2007 电气绝缘 耐热性分级.pdf",
         reason="被 GB/T 11021-2014 代替"),
    dict(file="GB_T 755-2008 旋转电机 定额和性能.pdf",
         reason="被 GB/T 755-2019 代替"),
    dict(file="GB_T 7064-2008 隐极同步发电机技术要求.pdf",
         reason="被 GB/T 7064-2017 代替"),
    dict(file="GB_T 7064-2017 隐极同步发电机技术要求.pdf",
         reason="与 (OCR) 版为同一标准，纯扫描无文字层，保留文字层版本"),
    dict(file="振动噪声/GB_T 20140-2006 透平型发电机定子绕组端部动态特性和振动试验方法及评定 1.pdf",
         reason="被 GB/T 20140-2016 代替"),
    dict(file="JB_T 8446-2005 隐极式同步发电机转子匝间短路测定方法.pdf",
         reason="被 JB/T 8446-2013 代替"),
    dict(file="JB_T 8446-2005_隐极式同步发电机转子匝间短路测定方法.pdf",
         reason="被 JB/T 8446-2013 代替（同一 2005 版的重复拷贝）"),
    dict(file="中国国电集团公司二十五项重点反事故措施.pdf",
         reason="被《防止电力生产事故的二十五项重点要求（2023版）》整体覆盖，属企业早期版本"),
]


def build() -> dict:
    """组装清单，校验文件存在性与分类合法性。"""
    missing = []
    items = []
    for e in ENTRIES:
        src = SOURCE_DIR / e["file"]
        if not src.exists():
            missing.append(e["file"])
        if e["cat"] not in CATEGORIES:
            raise SystemExit(f"未知分类 {e['cat']}（{e['file']}）")
        items.append({**e, "src": str(src)})

    ids = [e["id"] for e in ENTRIES]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise SystemExit(f"id 重复：{sorted(dup)}")

    if missing:
        raise SystemExit("以下文件不存在：\n  " + "\n  ".join(missing))

    total = len(ENTRIES) + len(EXCLUDED)
    return {
        "source_dir": str(SOURCE_DIR),
        "categories": CATEGORIES,
        "entries": items,
        "excluded": EXCLUDED,
        "stats": {"source_total": total, "kept": len(ENTRIES), "excluded": len(EXCLUDED)},
    }


def main(argv: list[str]) -> int:
    data = build()
    if "--json" in argv:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if "--keep-list" in argv:
        for e in data["entries"]:
            print(e["src"])
        return 0

    print(f"源目录：{data['source_dir']}")
    print(f"源文件 {data['stats']['source_total']} 个 → 入库 {data['stats']['kept']}，"
          f"排除 {data['stats']['excluded']}")
    for key, name in CATEGORIES.items():
        group = [e for e in data["entries"] if e["cat"] == key]
        print(f"\n[{name}] {len(group)} 项")
        for e in group:
            note = f"  ← {e['note']}" if e.get("note") else ""
            print(f"  {e['id']:<24} {e['title']}{note}")
    print("\n[已排除]")
    for e in data["excluded"]:
        print(f"  {e['file']}\n      理由：{e['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

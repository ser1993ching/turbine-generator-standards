#!/usr/bin/env python
"""批量调用 MinerU 官方 API，把标准 PDF 转成 Markdown。

设计要点
--------
* **不重新实现 API 逻辑**：直接以子进程调用 ``E:/code/MinerU/mineru_api.py``。
  该脚本已处理拆分/批量上传/轮询/合并/图片去重/断点续跑，且带完整测试。
* **一文件一进程**：单文件失败（扫描件质量差、超时）不影响其它文件；
  子进程之间互不共享状态，天然可并行。
* **断点续跑**：以 ``_raw/<stem>/<stem>.md`` 是否存在且非空判断已完成，
  重复运行只补失败的。
* **Token 从 MinerU 工作区的 .env 读取**，不复制进本仓库，避免密钥入库。

用法
----
    python scripts/convert.py                  # 转换所有未完成的
    python scripts/convert.py --workers 4      # 4 并发
    python scripts/convert.py --only GBT-755-2019
    python scripts/convert.py --force          # 忽略已有产物，强制重转
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / "scripts"))

from inventory import build  # noqa: E402

PYTHON = Path(r"C:\ProgramData\miniconda3\python.exe")
MINERU_API = Path(r"E:\code\MinerU\mineru_api.py")
MINERU_ENV = Path(r"E:\code\MinerU\.env")
RAW_DIR = PROJECT_DIR / "_raw"
META_DIR = PROJECT_DIR / "_meta"
LOG_DIR = META_DIR / "logs"

_print_lock = threading.Lock()


def log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


def md_path(entry: dict) -> Path:
    """MinerU 产物位置：_raw/<源文件 stem>/<源文件 stem>.md"""
    stem = Path(entry["file"]).stem
    return RAW_DIR / stem / f"{stem}.md"


def is_done(entry: dict) -> bool:
    p = md_path(entry)
    return p.exists() and p.stat().st_size > 500


def convert_one(entry: dict, *, model: str, force: bool) -> dict:
    t0 = time.time()
    name = entry["id"]
    if not force and is_done(entry):
        return {"id": name, "status": "cached", "sec": 0.0}

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOG_DIR / f"{entry['id'].replace(' ', '_').replace('/', '_')}.log"
    cmd = [
        str(PYTHON), str(MINERU_API), entry["src"],
        "--output", str(RAW_DIR),
        "--env-file", str(MINERU_ENV),
        "--model", model,
        "--log-file", str(log_file),
    ]
    if entry.get("lang") == "en":
        cmd += ["--language", "en"]

    log(f"  ▶ {name} 开始")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=7200)
        ok = proc.returncode == 0 and is_done(entry)
        status = "ok" if ok else "failed"
        if not ok:
            log(f"  ✗ {name} 失败（rc={proc.returncode}），详见 {log_file}")
    except subprocess.TimeoutExpired:
        ok, status = False, "timeout"
        log(f"  ✗ {name} 超时")
    sec = time.time() - t0
    log(f"  {'✓' if ok else '✗'} {name} {status} {sec:.0f}s")
    return {"id": name, "status": status, "sec": round(sec, 1)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3, help="并发文件数（默认 3）")
    ap.add_argument("--only", nargs="*", default=None, help="只处理指定 id")
    ap.add_argument("--force", action="store_true", help="忽略已有产物强制重转")
    ap.add_argument("--model", default="vlm", choices=["pipeline", "vlm"])
    args = ap.parse_args(argv)

    data = build()
    entries = data["entries"]
    if args.only:
        wanted = set(args.only)
        entries = [e for e in entries if e["id"] in wanted]
        unknown = wanted - {e["id"] for e in entries}
        if unknown:
            raise SystemExit(f"未知 id：{sorted(unknown)}")

    todo = [e for e in entries if args.force or not is_done(e)]
    log(f"共 {len(entries)} 项，待转换 {len(todo)} 项，已有 {len(entries) - len(todo)} 项，"
        f"并发 {args.workers}")
    if not todo:
        return 0

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(convert_one, e, model=args.model, force=args.force): e
                   for e in todo}
        for fut in as_completed(futures):
            results.append(fut.result())

    META_DIR.mkdir(parents=True, exist_ok=True)
    report = META_DIR / "convert_report.json"
    report.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    bad = [r for r in results if r["status"] not in ("ok", "cached")]
    log(f"\n完成 {len(results) - len(bad)}/{len(results)}")
    if bad:
        log("失败项：")
        for r in bad:
            log(f"  {r['id']}  ({r['status']})")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

"""M2 端到端验收：合并 / 拆分 / 提取页 / 删页 / 旋转 / 压缩 / 加解密 / 水印 / 页码 / 纸张 / 提图。

用法：先启动服务（或设 PDFHUB_TEST_BASE），再 python tests/test_m2.py
"""

import io
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import pymupdf
import requests

BASE = os.getenv("PDFHUB_TEST_BASE", "http://127.0.0.1:8765")
HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "samples"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)

passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def wait_job(s, job_id, timeout=180):
    deadline = time.time() + timeout
    job = {}
    while time.time() < deadline:
        job = s.get(f"{BASE}/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.4)
    return job


def run(s, paths, kind, options=None):
    files = [("files", (p.name, p.read_bytes())) for p in paths]
    r = s.post(f"{BASE}/api/jobs", files=files,
               data={"type": kind, "options": json.dumps(options or {})})
    if not r.ok:
        return {"status": "rejected", "error": r.json().get("detail", "")}, None
    job = wait_job(s, r.json()["id"])
    data = None
    if job["status"] == "done" and job.get("download"):
        data = s.get(BASE + job["download"]).content
    return job, data


def pdf(data):
    return pymupdf.open(stream=data, filetype="pdf")


def main():
    s = requests.Session()
    s.post(f"{BASE}/api/session", json={"name": "M2测试", "emp_no": "T003"})

    report = SAMPLES / "report.pdf"
    scanned = SAMPLES / "scanned.pdf"
    if not report.exists():
        print("缺样本，先运行 tests/make_pdf_samples.py")
        return 1
    pages = pymupdf.open(str(report)).page_count

    # --- 合并 ---
    job, data = run(s, [report, report], "tool_merge", {})
    check("合并：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            check("合并后页数翻倍", d.page_count == pages * 2, f"{d.page_count} 页")

    # --- 合并参数校验 ---
    job, _ = run(s, [report], "tool_merge", {})
    check("合并只给 1 个文件被拒绝", job["status"] == "rejected" and "至少" in job["error"],
          job.get("error", "")[:40])

    # --- 拆分（每页一份）---
    job, data = run(s, [report], "tool_split", {"mode": "single"})
    check("拆分：任务完成", job["status"] == "done", job.get("error", ""))
    if data and zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = [n for n in zf.namelist() if n.endswith(".pdf")]
        check("拆分产出与页数一致", len(names) == pages, f"{len(names)} 个")

    # --- 提取页 ---
    job, data = run(s, [report], "tool_extract", {"ranges": "2"})
    check("提取第 2 页：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            check("提取结果只有 1 页", d.page_count == 1, f"{d.page_count} 页")
            check("提取的是第 2 页（含表格）", "Widget" in d[0].get_text())

    # --- 删页 ---
    job, data = run(s, [report], "tool_delete", {"ranges": "1"})
    check("删除第 1 页：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            check("删页后剩余 1 页", d.page_count == pages - 1, f"{d.page_count} 页")

    # --- 页码越界 ---
    job, _ = run(s, [report], "tool_extract", {"ranges": "99"})
    check("页码越界给人话提示", job["status"] == "failed" and "超出" in (job.get("error") or ""),
          (job.get("error") or "")[:40])

    # --- 旋转 ---
    job, data = run(s, [report], "tool_rotate", {"angle": "90"})
    check("旋转：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            check("旋转角度已写入", d[0].rotation == 90, f"rotation={d[0].rotation}")

    # --- 压缩 ---
    job, data = run(s, [report], "tool_compress", {"level": "light"})
    check("压缩（轻度）：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            check("压缩后页数不变", d.page_count == pages, f"{d.page_count} 页")
        check("压缩提示了体积变化", "→" in (job.get("message") or ""), (job.get("message") or "")[:50])

    # --- 加密 → 解密 往返 ---
    job, enc = run(s, [report], "tool_encrypt", {"password": "abcd1234", "allow_print": "no"})
    check("加密：完成", job["status"] == "done", job.get("error", ""))
    locked_path = OUT / "locked_m2.pdf"
    if enc:
        locked_path.write_bytes(enc)
        with pymupdf.open(str(locked_path)) as d:
            check("加密后打开需要密码", d.needs_pass)
        job2, dec = run(s, [locked_path], "tool_decrypt", {"password": "abcd1234"})
        check("解密：完成", job2["status"] == "done", job2.get("error", ""))
        if dec:
            with pymupdf.open(stream=dec, filetype="pdf") as d:
                check("解密后不再需要密码", not d.needs_pass)
        job3, _ = run(s, [locked_path], "tool_decrypt", {"password": "wrongpass"})
        check("密码错误被拦截", job3["status"] == "failed" and "密码不正确" in (job3.get("error") or ""),
              (job3.get("error") or "")[:40])

    # --- 水印 ---
    job, data = run(s, [report], "tool_watermark", {"text": "内部资料", "style": "center"})
    check("水印：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            check("水印文字进入了页面", "内部资料" in d[0].get_text())
            check("水印没有破坏原文字", "Quarterly Report" in d[0].get_text())

    # --- 页码 ---
    job, data = run(s, [report], "tool_number", {"position": "bottom-center", "start": "5"})
    check("页码：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            text = d[0].get_text()
            check("页码按起始号渲染", "第 5 页" in text, text.strip().splitlines()[-1][:30])

    # --- 纸张统一 ---
    job, data = run(s, [report], "tool_resize", {"size": "a4", "mode": "fit"})
    check("统一纸张：完成", job["status"] == "done", job.get("error", ""))
    if data:
        with pdf(data) as d:
            w, h = round(d[0].rect.width), round(d[0].rect.height)
            check("页面已变成 A4", (w, h) == (595, 842), f"{w}x{h}")

    # --- 提取图片（扫描件里有一张图）---
    if scanned.exists():
        job, data = run(s, [scanned], "tool_images", {"min_kb": "4"})
        check("提取内嵌图片：完成", job["status"] == "done", job.get("error", ""))
        if data:
            check("图片下载为 ZIP 或单图",
                  zipfile.is_zipfile(io.BytesIO(data)) or data[:2] == b"\xff\xd8")

    # --- 纯文字 PDF 提图应给人话提示 ---
    job, _ = run(s, [report], "tool_images", {"min_kb": "50"})
    check("无图时提示清楚而非报错堆栈",
          job["status"] == "failed" and "没有提取到图片" in (job.get("error") or ""),
          (job.get("error") or "")[:50])

    print("\n" + "=" * 46)
    print(f"通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        print("失败项：" + "、".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

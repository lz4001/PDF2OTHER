"""M1 端到端验收：PDF → Word / Excel / PPT / 图片 / 文本，以及错误路径。

用法：先启动服务（或设 PDFHUB_TEST_BASE），再 python tests/test_m1.py
"""

import io
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import requests

BASE = os.getenv("PDFHUB_TEST_BASE", "http://127.0.0.1:8765")
HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "samples"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)

passed, failed = [], []


def check(name: str, ok: bool, detail: str = "") -> None:
    (passed if ok else failed).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def wait_job(s, job_id: str, timeout: float = 180) -> dict:
    deadline = time.time() + timeout
    job = {}
    while time.time() < deadline:
        job = s.get(f"{BASE}/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.5)
    return job


def run(s, path: Path, kind: str, options: dict) -> tuple[dict, bytes | None]:
    files = [("files", (path.name, path.read_bytes()))]
    r = s.post(f"{BASE}/api/jobs", files=files,
               data={"type": kind, "options": json.dumps(options)})
    if not r.ok:
        return {"status": "rejected", "error": r.json().get("detail", "")}, None
    job = wait_job(s, r.json()["id"])
    data = None
    if job["status"] == "done" and job.get("download"):
        data = s.get(BASE + job["download"]).content
    return job, data


def main() -> int:
    s = requests.Session()
    s.post(f"{BASE}/api/session", json={"name": "M1测试", "emp_no": "T002"})

    report = SAMPLES / "report.pdf"
    if not report.exists():
        print("缺样本，先运行 tests/make_pdf_samples.py")
        return 1

    # --- PDF → Word（可编辑）---
    job, data = run(s, report, "pdf_to_docx", {"mode": "editable"})
    check("PDF→Word 可编辑：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        (OUT / "report.docx").write_bytes(data)
        from docx import Document
        text = "\n".join(p.text for p in Document(OUT / "report.docx").paragraphs)
        check("Word 里能读到正文", "Quarterly Report" in text, text[:40].replace("\n", " "))

    # --- PDF → Word（版面保真）---
    job, data = run(s, report, "pdf_to_docx", {"mode": "layout"})
    check("PDF→Word 版面模式：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        (OUT / "report_layout.docx").write_bytes(data)
        from docx import Document
        doc = Document(OUT / "report_layout.docx")
        check("版面模式插入了页面图片", len(doc.inline_shapes) == 2, f"{len(doc.inline_shapes)} 张图")

    # --- PDF → Excel ---
    job, data = run(s, report, "pdf_to_xlsx", {})
    check("PDF→Excel：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        (OUT / "report.xlsx").write_bytes(data)
        from openpyxl import load_workbook
        wb = load_workbook(OUT / "report.xlsx")
        values = [str(c.value) for row in wb[wb.sheetnames[0]].iter_rows() for c in row if c.value]
        check("Excel 抓到了表格内容", "Widget" in values and "12" in values, str(values[:6]))

    # --- PDF → 文本 / Markdown ---
    job, data = run(s, report, "pdf_to_text", {"format": "txt"})
    check("PDF→TXT：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        check("TXT 内容正确", "quick brown fox" in data.decode("utf-8"))

    job, data = run(s, report, "pdf_to_text", {"format": "md"})
    check("PDF→Markdown：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        md = data.decode("utf-8")
        check("Markdown 生成了标题", md.lstrip().startswith("#"), md[:40].replace("\n", " "))

    # --- PDF → 图片（多页自动打包 ZIP）---
    job, data = run(s, report, "pdf_to_image", {"format": "png", "dpi": 100})
    check("PDF→图片：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        check("多页图片下载为 ZIP", zipfile.is_zipfile(io.BytesIO(data)))
        if zipfile.is_zipfile(io.BytesIO(data)):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = [n for n in zf.namelist() if n.lower().endswith(".png")]
            check("ZIP 内页数正确", len(names) == 2, str(names))

    # --- PDF → PPT ---
    job, data = run(s, report, "pdf_to_pptx", {})
    check("PDF→PPT：任务完成", job["status"] == "done", job.get("error", ""))
    if data:
        (OUT / "report.pptx").write_bytes(data)
        from pptx import Presentation
        prs = Presentation(OUT / "report.pptx")
        check("PPT 页数正确", len(prs.slides._sldIdLst) == 2, f"{len(prs.slides._sldIdLst)} 页")

    # --- 加密 PDF ---
    locked = SAMPLES / "locked.pdf"
    if locked.exists():
        job, _ = run(s, locked, "pdf_to_docx", {"mode": "editable"})
        check("加密 PDF 被拦截并给人话提示",
              job["status"] == "failed" and "加密" in (job.get("error") or ""),
              (job.get("error") or "")[:60])

    # --- 扫描件自动降级 ---
    scanned = SAMPLES / "scanned.pdf"
    if scanned.exists():
        job, data = run(s, scanned, "pdf_to_docx", {"mode": "editable"})
        check("扫描件自动改用版面模式",
              job["status"] == "done" and "扫描" in (job.get("message") or ""),
              (job.get("message") or job.get("error") or "")[:60])

    # --- 混合类型拒绝 ---
    files = [("files", ("report.pdf", report.read_bytes())),
             ("files", ("photo.jpg", report.read_bytes()))]
    r = s.post(f"{BASE}/api/jobs", files=files, data={"type": "auto", "options": "{}"})
    check("拒绝 PDF 与图片混选", r.status_code == 400, r.text[:80])

    print("\n" + "=" * 46)
    print(f"通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        print("失败项：" + "、".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

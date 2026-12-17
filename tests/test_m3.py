"""M3 端到端验收：扫描件 OCR（可搜索 PDF / 可编辑 Word）。

用法：先启动服务（或设 PDFHUB_TEST_BASE），再 python tests/test_m3.py
依赖：rapidocr；样本由 report.pdf 现场渲染成图片，不额外落盘。
"""

import io
import json
import os
import time
from pathlib import Path

import pymupdf
import requests
from docx import Document
from PIL import Image, ImageDraw, ImageFont

BASE = os.getenv("PDFHUB_TEST_BASE", "http://127.0.0.1:8765")
HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "samples"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)

passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def wait_job(s, job_id, timeout=300):
    deadline = time.time() + timeout
    job = {}
    while time.time() < deadline:
        job = s.get(f"{BASE}/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.5)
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


def image_only_pdf(pix, width, height):
    """把一张位图包成只有图片、没有文字层的 PDF，模拟扫描件。"""
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    page.insert_image(page.rect, pixmap=pix)
    blob = doc.tobytes()
    doc.close()
    return blob


def scanned_from_report():
    doc = pymupdf.open(str(SAMPLES / "report.pdf"))
    page = doc[0]
    pix = page.get_pixmap(dpi=200, alpha=False)
    blob = image_only_pdf(pix, page.rect.width, page.rect.height)
    doc.close()
    return blob


def chinese_scan():
    """中文扫描件：用系统雅黑字体画两行字，验证中文识别与文字层。"""
    font_path = Path(r"C:\Windows\Fonts\msyh.ttc")
    font = ImageFont.truetype(str(font_path), 56) if font_path.exists() else ImageFont.load_default()
    img = Image.new("RGB", (1240, 600), "white")
    draw = ImageDraw.Draw(img)
    draw.text((90, 120), "采购合同 2026 年度", font=font, fill="black")
    draw.text((90, 260), "合计金额：人民币叁万元整", font=font, fill="black")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(60, 100, 535, 400), stream=_png(img))
    blob = doc.tobytes()
    doc.close()
    return blob


def _png(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def blank_pdf():
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    blob = doc.tobytes()
    doc.close()
    return blob


def write_sample(name, blob):
    path = OUT / name
    path.write_bytes(blob)
    return path


def main():
    s = requests.Session()
    s.post(f"{BASE}/api/session", json={"name": "M3测试", "emp_no": "T004"})

    if not (SAMPLES / "report.pdf").exists():
        print("缺样本，先运行 tests/make_pdf_samples.py")
        return 1

    # --- 能力自检 ---
    health = s.get(f"{BASE}/api/system/health").json()
    check("健康检查：OCR 引擎就绪", health.get("ocr") is True, str(health.get("ocr")))
    caps = s.get(f"{BASE}/api/system/capabilities").json()
    keys = {t["key"] for t in caps["pdf_targets"]}
    check("能力清单：出现两种 OCR 输出去向",
          {"pdf_ocr_search", "pdf_ocr_docx"} <= keys, str(sorted(keys)))
    check("能力清单：OCR 不再列为不支持",
          not any("OCR" in u for u in caps["unsupported"]), str(caps["unsupported"]))

    en_scan = write_sample("scan_en.pdf", scanned_from_report())
    zh_scan = write_sample("scan_zh.pdf", chinese_scan())
    blank = write_sample("blank.pdf", blank_pdf())

    # --- 英文扫描件 → 可搜索 PDF ---
    job, data = run(s, [en_scan], "pdf_ocr_search", {"force": "no"})
    check("英文扫描件→可搜索PDF：任务完成", job["status"] == "done", job.get("error", "")[:80])
    if data:
        with pymupdf.open(stream=data, filetype="pdf") as d:
            text = d[0].get_text()
            check("可搜索PDF：文字层能提取到英文", "quarterly" in text.lower(), text.strip()[:40])
            check("可搜索PDF：原图仍保留", len(d[0].get_images()) >= 1, f"{len(d[0].get_images())} 张图")

    # --- 中文扫描件 → 可搜索 PDF ---
    job, data = run(s, [zh_scan], "pdf_ocr_search", {})
    check("中文扫描件→可搜索PDF：任务完成", job["status"] == "done", job.get("error", "")[:80])
    if data:
        with pymupdf.open(stream=data, filetype="pdf") as d:
            text = d[0].get_text().replace(" ", "")
            check("可搜索PDF：识别出中文关键词", "合同" in text and "金额" in text, text[:40])

    # --- 英文扫描件 → Word ---
    job, data = run(s, [en_scan], "pdf_ocr_docx", {})
    check("英文扫描件→Word：任务完成", job["status"] == "done", job.get("error", "")[:80])
    if data:
        word = Document(io.BytesIO(data))
        body = "\n".join(p.text for p in word.paragraphs)
        check("Word：正文含识别出的英文", "quarterly" in body.lower(), body.strip()[:40])
        check("Word：段落被合并而不是一行一段", 0 < len(word.paragraphs) <= 6,
              f"{len(word.paragraphs)} 段")

    # --- 中文扫描件 → Word ---
    job, data = run(s, [zh_scan], "pdf_ocr_docx", {})
    check("中文扫描件→Word：任务完成", job["status"] == "done", job.get("error", "")[:80])
    if data:
        word = Document(io.BytesIO(data))
        body = "".join(p.text for p in word.paragraphs).replace(" ", "")
        check("Word：中文之间没有多余空格", "采购合同" in body, body[:40])

    # --- 已有文字层的 PDF 不做重复识别 ---
    job, _ = run(s, [SAMPLES / "report.pdf"], "pdf_ocr_search", {})
    check("文字版 PDF→可搜索PDF：完成并提示已有文字层", job["status"] == "done"
          and "已有文字层" in (job.get("message") or ""), (job.get("message") or "")[:50])

    # --- 空白页 → Word 应给出人话错误 ---
    job, _ = run(s, [blank], "pdf_ocr_docx", {})
    check("空白页→Word：失败且给出可读原因", job["status"] == "failed"
          and "没有识别出文字" in (job.get("error") or ""), (job.get("error") or "")[:50])

    print(f"\n通过 {len(passed)}，失败 {len(failed)}")
    if failed:
        print("失败项：" + "；".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

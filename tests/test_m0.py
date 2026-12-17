"""M0 端到端验收：真实起服务、真实转换、校验产出 PDF。

用法：先启动服务（默认 8765，或设 PDFHUB_TEST_BASE），再 python tests/test_m0.py
"""

import json
import os
import sys
import time
from pathlib import Path

import requests
from PIL import Image

BASE = os.getenv("PDFHUB_TEST_BASE", "http://127.0.0.1:8765")
HERE = Path(__file__).resolve().parent
SAMPLES = HERE / "samples"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)

passed, failed = [], []


def check(name: str, ok: bool, detail: str = "") -> None:
    (passed if ok else failed).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def wait_job(s: requests.Session, job_id: str, timeout: float = 120) -> dict:
    deadline = time.time() + timeout
    job = {}
    while time.time() < deadline:
        job = s.get(f"{BASE}/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.4)
    return job


def upload(s: requests.Session, paths: list[Path], options: dict) -> requests.Response:
    files = [("files", (p.name, p.read_bytes())) for p in paths]
    return s.post(f"{BASE}/api/jobs", files=files,
                  data={"type": "auto", "options": json.dumps(options)})


def pdf_pages(content: bytes, path: Path) -> int:
    path.write_bytes(content)
    import pymupdf
    with pymupdf.open(path) as doc:
        return doc.page_count


def main() -> int:
    s = requests.Session()

    r = s.post(f"{BASE}/api/session", json={"name": "自动化测试", "emp_no": "T001"})
    check("轻量身份登录", r.ok, r.text[:120])
    if not r.ok:
        return 1

    me = s.get(f"{BASE}/api/me").json()
    check("读取当前用户", me.get("name") == "自动化测试", str(me))

    health = s.get(f"{BASE}/api/system/health").json()
    check("健康检查返回引擎信息", "pymupdf" in health.get("engine", {}) and health["workers"] >= 2,
          f"workers={health['workers']} free={health['disk']['free_gb']}G")
    office_ready = health.get("office_ready")

    # --- 图片 → PDF ---
    imgs = [SAMPLES / "alpha.png", SAMPLES / "photo.jpg", SAMPLES / "scan.bmp"]
    missing = [p.name for p in imgs if not p.exists()]
    if missing:
        print(f"缺样本：{missing}，先跑 tests/make_samples.py")
        return 1

    r = upload(s, imgs, {"page_size": "a4"})
    check("提交图片任务", r.ok, r.text[:200])
    if r.ok:
        job = wait_job(s, r.json()["id"])
        check("图片任务完成", job["status"] == "done", job.get("error", ""))
        if job["status"] == "done":
            dl = s.get(BASE + job["download"])
            pages = pdf_pages(dl.content, OUT / "images.pdf")
            check("图片 PDF 页数正确（3 页）", pages == 3, f"实际 {pages} 页")
            check("图片 PDF 体积合理", len(dl.content) > 20000, f"{len(dl.content)} 字节")

    # --- Office → PDF ---
    docx = SAMPLES / "contract.docx"
    if docx.exists() and office_ready:
        r = upload(s, [docx], {})
        check("提交 DOCX 任务", r.ok, r.text[:200])
        if r.ok:
            job = wait_job(s, r.json()["id"])
            check("DOCX 任务完成", job["status"] == "done", job.get("error", ""))
            if job["status"] == "done":
                dl = s.get(BASE + job["download"])
                pages = pdf_pages(dl.content, OUT / "contract.pdf")
                check("DOCX PDF 至少 1 页", pages >= 1, f"{pages} 页")
                text_ok = False
                import pymupdf
                with pymupdf.open(OUT / "contract.pdf") as doc:
                    text_ok = "PDFHub" in doc[0].get_text()
                check("DOCX PDF 文本可提取", text_ok)
    else:
        print("SKIP  DOCX 转换（无样本或 Office 不可用）")

    # --- 拒绝非法类型 ---
    txt = OUT / "note.txt"
    txt.write_text("hello", encoding="utf-8")
    r = upload(s, [txt], {})
    check("拒绝不支持的格式并给出人话提示",
          r.status_code == 400 and "不支持" in r.text, r.text[:160])

    # --- 拒绝混合类型 ---
    r = upload(s, [imgs[0], docx] if docx.exists() else [imgs[0], imgs[1]], {})
    if docx.exists():
        check("拒绝图片与 Office 混选", r.status_code == 400, r.text[:160])

    # --- 任务列表与删除 ---
    jobs = s.get(f"{BASE}/api/jobs").json()["jobs"]
    check("任务列表可读", len(jobs) >= 2, f"{len(jobs)} 条")
    if jobs:
        victim = next((j for j in jobs if j["status"] in ("done", "failed")), None)
        if victim:
            d = s.delete(f"{BASE}/api/jobs/{victim['id']}")
            check("删除任务", d.ok, d.text[:120])

    print("\n" + "=" * 46)
    print(f"通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        print("失败项：" + "、".join(failed))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

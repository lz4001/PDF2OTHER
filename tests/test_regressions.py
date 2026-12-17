"""回归测试：把这一轮查出来并修掉的 bug 钉住，别哪天又悄悄退回去。

用法：服务需带 PDFHUB_MAX_UPLOAD_MB=1 启动（否则上传上限那条会 SKIP）。
    python tests/test_regressions.py
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

import pymupdf
import requests

BASE = os.getenv("PDFHUB_TEST_BASE", "http://127.0.0.1:8765")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SAMPLES = HERE / "samples"
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))

passed, failed, skipped = [], [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def skip(name, why):
    skipped.append(name)
    print(f"SKIP  {name}  -> {why}")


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
        return {"status": "rejected", "code": r.status_code, "error": r.json().get("detail", "")}, None
    job = wait_job(s, r.json()["id"])
    data = None
    ctype = ""
    if job["status"] == "done" and job.get("download"):
        resp = s.get(BASE + job["download"])
        data, ctype = resp.content, resp.headers.get("content-type", "")
    return job, (data, ctype)


def main():
    s = requests.Session()
    s.post(f"{BASE}/api/session", json={"name": "回归测试", "emp_no": "T005"})
    report = SAMPLES / "report.pdf"
    if not report.exists():
        print("缺样本，先运行 tests/make_pdf_samples.py")
        return 1
    health = s.get(f"{BASE}/api/system/health").json()

    # 1. 下载 MIME 不能一律 application/pdf
    job, (data, ctype) = run(s, [report], "pdf_to_xlsx", {})
    check("Excel 下载：完成", job["status"] == "done", job.get("error", "")[:60])
    check("Excel 下载：Content-Type 不是 PDF", "pdf" not in ctype.lower(),
          f"{ctype}")

    # 2. 类型与扩展名不匹配要被拦在上传阶段
    fake = OUT / "looks_like_excel.xlsx"
    fake.write_bytes(report.read_bytes())
    job, _ = run(s, [fake], "pdf_to_docx", {})
    check("扩展名不符被拒（400）", job.get("status") == "rejected" and job.get("code") == 400,
          f"{job.get('code')} {job.get('error', '')[:40]}")
    check("拒绝文案说清原因", "不接收" in (job.get("error") or ""), (job.get("error") or "")[:40])

    # 3. 单次上传上限
    limit = health.get("max_upload_mb") or 0
    if limit <= 2:
        big = OUT / "big.pdf"
        big.write_bytes(report.read_bytes() + b"0" * (limit * 1024 * 1024 + 4096))
        job, _ = run(s, [big], "pdf_to_docx", {})
        check("超上限被拒（413）", job.get("status") == "rejected" and job.get("code") == 413,
              f"{job.get('code')} {job.get('error', '')[:40]}")
        big.unlink(missing_ok=True)
    else:
        skip("超上限被拒（413）", f"服务上限 {limit}MB，需以 PDFHUB_MAX_UPLOAD_MB=1 启动")

    # 4. output_name 不能把文件写到结果目录外面
    job, (data, _) = run(s, [report], "pdf_to_docx",
                         {"mode": "layout", "output_name": "..\\..\\evil.pdf"})
    check("路径穿越任务：正常完成", job["status"] == "done", job.get("error", "")[:60])
    if job["status"] == "done":
        name = job["outputs"][0]["name"]
        check("路径穿越：文件名被清洗", not name.startswith("..") and "/" not in name
              and "\\" not in name, name)
        leaked = list((ROOT / "data").rglob("evil.pdf"))
        check("路径穿越：数据目录外没有落文件", not leaked, str([str(p) for p in leaked][:2]))

    # 5. 原始文件被清掉后，重试要给准确提示，而不是底层报错
    job, _ = run(s, [report], "pdf_to_docx", {"mode": "layout"})
    if job["status"] == "done":
        from server.config import DATA_DIR

        hit = list(DATA_DIR.rglob(f"{job['id']}"))
        job_dir = next((p for p in hit if (p / "spec.json").exists()), None)
        if job_dir:
            shutil.rmtree(job_dir, ignore_errors=True)   # 模拟保留期到了被清理
        r = s.post(f"{BASE}/api/jobs/{job['id']}/retry")
        check("源文件没了：重试被拒（409）", r.status_code == 409, str(r.status_code))
        check("源文件没了：提示是重传", "重新上传" in r.text, r.text[:50])

    # 6. 过期清理要把数据库记录一起删，别留点开就 404 的僵尸任务
    from server.services import cleanup
    from server.store import db

    zombie_id = "regresszombie01"
    zdir = ROOT / "data" / "uploads" / "regress" / zombie_id
    zdir.mkdir(parents=True, exist_ok=True)
    (zdir / "spec.json").write_text("{}", encoding="utf-8")
    db.create_job(zombie_id, type="pdf_to_docx", status="done", uid="regress",
                  owner="回归", options="{}", file_count=1, job_dir=str(zdir))
    old = time.time() - 30 * 86400
    os.utime(zdir, (old, old))
    cleanup.sweep_once()
    check("过期清理：目录已删", not zdir.exists())
    check("过期清理：库记录也删了", db.get(zombie_id) is None)

    print(f"\n通过 {len(passed)}，失败 {len(failed)}" + (f"，跳过 {len(skipped)}" if skipped else ""))
    if failed:
        print("失败项：" + "；".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

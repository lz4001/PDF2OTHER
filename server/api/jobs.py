"""任务接口：上传 → 排队 → 查询 → 下载 → 重试/删除。"""

import asyncio
import json
import mimetypes
import shutil
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from ..config import MAX_UPLOAD_MB, MIN_FREE_GB, OUTPUT_DIR, TMP_DIR, UPLOAD_DIR
from ..converters.base import ConvertError
from ..converters.registry import CONVERTERS, LABELS, check_ext, detect_type, validate
from ..queue.scheduler import heavy_threshold_bytes
from ..services.cleanup import remove_job_dirs
from ..services.env_check import disk_free_gb
from ..services import watchdog
from ..store import db
from .session import require_user

router = APIRouter()
CHUNK = 1024 * 1024


def _out_dir(job: dict) -> Path:
    return OUTPUT_DIR / (job.get("uid") or "anon") / job["id"]


def _outputs(job: dict) -> list[Path]:
    d = _out_dir(job)
    if not d.exists():
        return []
    return sorted([p for p in d.iterdir() if p.is_file()], key=lambda p: p.name)


def _serialize(job: dict) -> dict:
    files = _outputs(job) if job["status"] == "done" else []
    return {
        "id": job["id"],
        "type": job["type"],
        "label": LABELS.get(job["type"], job["type"]),
        "status": job["status"],
        "progress": round(float(job["progress"] or 0), 3),
        "message": job["message"] or "",
        "error": job["error"] or "",
        "file_count": job["file_count"],
        "bytes_in": job["bytes_in"],
        "bytes_out": job["bytes_out"],
        "heavy": bool(job["heavy"]),
        "created_at": job["created_at"],
        "finished_at": job["finished_at"],
        "outputs": [{"name": p.name, "bytes": p.stat().st_size} for p in files],
        "download": f"/api/jobs/{job['id']}/download" if files else None,
    }


def _safe_name(name: str, used: set[str]) -> str:
    base = Path(name or "file").name.replace("\x00", "")[:120] or "file"
    stem, suffix = Path(base).stem, Path(base).suffix
    candidate, i = base, 1
    while candidate.lower() in used:
        candidate = f"{stem}_{i}{suffix}"
        i += 1
    used.add(candidate.lower())
    return candidate


@router.post("/jobs")
async def create_job(
    request: Request,
    files: list[UploadFile] = File(...),
    type: str = Form("auto"),
    options: str = Form("{}"),
):
    user = require_user(request)
    if not files:
        raise HTTPException(status_code=400, detail="没有收到文件")
    if disk_free_gb() < MIN_FREE_GB:
        raise HTTPException(status_code=507,
                            detail=f"服务器剩余空间不足 {MIN_FREE_GB}G，请先清理后再上传")

    names = [f.filename for f in files]
    try:
        kind = type if type in CONVERTERS else detect_type(names)
        if type in CONVERTERS:          # 类型是前端指定时，扩展名必须对得上
            check_ext(kind, names)
        validate(kind, len(names))
    except ConvertError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        opts = json.loads(options or "{}")
        if not isinstance(opts, dict):
            raise ValueError
    except Exception:
        raise HTTPException(status_code=400, detail="转换参数格式错误")

    job_id = uuid.uuid4().hex[:16]
    job_dir = UPLOAD_DIR / user["uid"] / job_id
    src_dir = job_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    out_dir = OUTPUT_DIR / user["uid"] / job_id
    out_dir.mkdir(parents=True, exist_ok=True)

    saved: list[str] = []
    used: set[str] = set()
    total = 0
    limit_bytes = MAX_UPLOAD_MB * 1024 * 1024
    try:
        for upload in files:
            name = _safe_name(upload.filename, used)
            target = src_dir / name
            with open(target, "wb") as fh:
                while chunk := await upload.read(CHUNK):
                    total += len(chunk)
                    # 光看磁盘剩余不够：一个人传几十 G 就能把共享机器塞满
                    if total > limit_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"单次上传上限 {MAX_UPLOAD_MB}MB，请拆分后再传")
                    fh.write(chunk)
            saved.append(name)
            await upload.close()
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        shutil.rmtree(out_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"文件保存失败：{exc}")

    if not saved:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="上传的文件都是空的")

    spec = {
        "job_id": job_id,
        "type": kind,
        "files": saved,
        "out_dir": str(out_dir),
        "options": opts,
    }
    (job_dir / "spec.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

    db.create_job(
        job_id, type=kind, status="pending", uid=user["uid"], owner=user["name"],
        options=json.dumps(opts, ensure_ascii=False), file_count=len(saved),
        bytes_in=total, job_dir=str(job_dir), heavy=1 if total > heavy_threshold_bytes() else 0,
    )
    return _serialize(db.get(job_id))


@router.get("/jobs")
def list_jobs(request: Request, limit: int = 60):
    user = require_user(request)
    return {"jobs": [_serialize(j) for j in db.list_jobs(uid=user["uid"], limit=max(1, min(limit, 200)))]}


@router.get("/jobs/stream")
async def stream_jobs(request: Request):
    user = require_user(request)
    uid = user["uid"]

    async def gen():
        # 这条长连接等于"页面还开着"：桌面版靠它判断能不能退出，
        # 比前端定时器可靠（后台标签的 setInterval 会被浏览器节流）
        watchdog.page_connected()
        try:
            last = ""
            while True:
                if await request.is_disconnected():
                    break
                payload = json.dumps({"jobs": [_serialize(j) for j in db.list_jobs(uid=uid, limit=60)]},
                                     ensure_ascii=False)
                yield f"data: {payload}\n\n" if payload != last else ": keep-alive\n\n"
                last = payload
                await asyncio.sleep(1.5)
        finally:
            watchdog.page_disconnected()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    user = require_user(request)
    job = db.get(job_id)
    if not job or job["uid"] != user["uid"]:
        raise HTTPException(status_code=404, detail="任务不存在")
    return _serialize(job)


@router.get("/jobs/{job_id}/download")
def download(job_id: str, request: Request):
    user = require_user(request)
    job = db.get(job_id)
    if not job or job["uid"] != user["uid"]:
        raise HTTPException(status_code=404, detail="任务不存在")
    outputs = _outputs(job)
    if not outputs:
        raise HTTPException(status_code=404, detail="结果文件已过期或被清理")

    if len(outputs) == 1:
        f = outputs[0]
        # 不能一律按 PDF 下发：Excel / 图片 / Word 会被浏览器当 PDF 处理
        media = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        return FileResponse(str(f), filename=f.name, media_type=media)

    # 文件名带随机后缀：同一任务并发点两次，不能共用一个缓存文件
    zip_path = TMP_DIR / f"{job_id}-{uuid.uuid4().hex[:8]}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in outputs:
            zf.write(f, arcname=f.name)
    return FileResponse(str(zip_path), filename=f"{job_id}.zip", media_type="application/zip",
                        background=BackgroundTask(lambda p: Path(p).unlink(missing_ok=True), zip_path))


@router.post("/jobs/{job_id}/retry")
def retry(job_id: str, request: Request):
    user = require_user(request)
    job = db.get(job_id)
    if not job or job["uid"] != user["uid"]:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] not in ("failed", "done"):
        raise HTTPException(status_code=409, detail="任务还在队列中，不能重试")

    job_dir = Path(job["job_dir"])
    if not (job_dir / "spec.json").exists():
        raise HTTPException(status_code=409,
                            detail="原始文件已过期清理，不能重试，请重新上传")
    for name in ("result.json", "progress.json"):
        (job_dir / name).unlink(missing_ok=True)
    shutil.rmtree(_out_dir(job), ignore_errors=True)
    _out_dir(job).mkdir(parents=True, exist_ok=True)

    db.update(job_id, status="pending", progress=0, error=None, message=None,
              bytes_out=0, started_at=None, finished_at=None)
    return _serialize(db.get(job_id))


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str, request: Request):
    user = require_user(request)
    job = db.get(job_id)
    if not job or job["uid"] != user["uid"]:
        raise HTTPException(status_code=404, detail="任务不存在")
    if job["status"] == "running":
        raise HTTPException(status_code=409, detail="任务正在运行，请等它结束")
    remove_job_dirs(job["job_dir"], _out_dir(job))
    db.delete(job_id)
    return {"ok": True}

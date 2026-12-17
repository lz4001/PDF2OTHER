"""调度器：轮询 pending 任务，起子进程跑，回收结果。

设计取舍：
- 用 multiprocessing.Process 而不是进程池，因为要能真的把超时任务杀掉
- 进度靠子进程写 progress.json、主进程轮询，跨进程简单且崩溃安全
- 重任务（大文件）独占运行，不让一个小文档排在大文件后面干等
"""

import asyncio
import json
import logging
import multiprocessing as mp
import time
from pathlib import Path

from ..config import HEAVY_MB, JOB_TIMEOUT, MAX_WORKERS
from ..store import db
from .worker import run_job

log = logging.getLogger("pdfhub.scheduler")
CTX = mp.get_context("spawn")


class Scheduler:
    def __init__(self) -> None:
        self._procs: dict[str, dict] = {}
        self._task: asyncio.Task | None = None
        self._stopping = False

    # ---------- 生命周期 ----------
    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop())
        log.info("调度器启动，并发上限 %s，单任务超时 %ss", MAX_WORKERS, JOB_TIMEOUT)

    async def stop(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
        for job_id, info in list(self._procs.items()):
            self._kill(info["proc"])
            db.update(job_id, status="failed", error="服务停止，任务已中断", finished_at=time.time())
        self._procs.clear()

    # ---------- 主循环 ----------
    async def _loop(self) -> None:
        while True:
            try:
                self._reap()
                self._sync_progress()
                self._launch()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("调度循环异常")
            await asyncio.sleep(0.4)

    def _launch(self) -> None:
        slots = MAX_WORKERS - len(self._procs)
        if slots <= 0:
            return
        heavy_running = any(p["heavy"] for p in self._procs.values())
        for job in db.pending(limit=8):
            if slots <= 0:
                break
            if job["status"] != "pending":
                continue
            heavy = bool(job["heavy"])
            if heavy and self._procs:          # 重任务要求独占
                continue
            if self._procs and heavy_running:  # 重任务在跑时不再接新活
                break

            proc = CTX.Process(target=run_job, args=(job["job_dir"],), daemon=True)
            proc.start()
            self._procs[job["id"]] = {
                "proc": proc,
                "started": time.time(),
                "heavy": heavy,
                "job_dir": Path(job["job_dir"]),
            }
            db.update(job["id"], status="running", started_at=time.time(), progress=0.01)
            slots -= 1
            if heavy:
                heavy_running = True

    def _sync_progress(self) -> None:
        for job_id, info in self._procs.items():
            pf = info["job_dir"] / "progress.json"
            try:
                data = json.loads(pf.read_text(encoding="utf-8"))
            except Exception:
                continue
            db.update(job_id, progress=float(data.get("progress", 0)),
                      message=(data.get("message") or "")[:200])

    def _reap(self) -> None:
        for job_id, info in list(self._procs.items()):
            proc = info["proc"]
            timed_out = time.time() - info["started"] > JOB_TIMEOUT

            if timed_out and proc.is_alive():
                self._kill(proc)
                self._finish_failed(job_id, info, f"超过 {JOB_TIMEOUT // 60} 分钟未完成，已终止。"
                                                  f"文件可能过大或已损坏")
                continue

            if proc.is_alive():
                continue

            proc.join(timeout=2)
            result_file = info["job_dir"] / "result.json"
            if not result_file.exists():
                self._finish_failed(job_id, info,
                                    f"转换进程异常退出（退出码 {proc.exitcode}），无结果产出")
                continue
            try:
                result = json.loads(result_file.read_text(encoding="utf-8"))
            except Exception as exc:
                self._finish_failed(job_id, info, f"结果文件损坏：{exc}")
                continue

            if result.get("ok"):
                outputs = result.get("outputs") or []
                db.update(job_id, status="done", progress=1.0,
                          message=result.get("warnings") and "；".join(result["warnings"]) or "完成",
                          bytes_out=sum(int(o.get("bytes", 0)) for o in outputs),
                          error=None, finished_at=time.time())
            else:
                db.update(job_id, status="failed", error=result.get("error") or "未知错误",
                          progress=0, finished_at=time.time())
            self._procs.pop(job_id, None)

    def _finish_failed(self, job_id: str, info: dict, message: str) -> None:
        db.update(job_id, status="failed", error=message, progress=0, finished_at=time.time())
        self._procs.pop(job_id, None)

    @staticmethod
    def _kill(proc) -> None:
        try:
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=3)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=2)
        except Exception:
            log.warning("终止进程失败", exc_info=True)

    # ---------- 查询 ----------
    def running_ids(self) -> list[str]:
        return list(self._procs)


def heavy_threshold_bytes() -> int:
    return HEAVY_MB * 1024 * 1024

"""过期清理：任务目录超过保留天数就删，避免共享机器磁盘被慢慢吃满。"""

import asyncio
import logging
import shutil
import time
from pathlib import Path

from ..config import OUTPUT_DIR, RETAIN_DAYS, TMP_DIR, UPLOAD_DIR
from ..store import db

log = logging.getLogger("pdfhub.cleanup")
TMP_KEEP_HOURS = 6


def sweep_once() -> int:
    cutoff = time.time() - RETAIN_DAYS * 86400
    removed = 0
    for root in (UPLOAD_DIR, OUTPUT_DIR):
        if not root.exists():
            continue
        for user_dir in root.iterdir():
            if not user_dir.is_dir():
                continue
            for job_dir in user_dir.iterdir():
                try:
                    if job_dir.stat().st_mtime < cutoff:
                        shutil.rmtree(job_dir, ignore_errors=True)
                        # 目录名就是任务 id：文件删了库里的行也删掉，
                        # 否则用户会看到一堆点开就 404 的僵尸任务
                        db.delete(job_dir.name)
                        removed += 1
                except FileNotFoundError:
                    continue
    # 打包下载的临时 zip：客户端中途断开时 BackgroundTask 不会执行，会一直堆着
    tmp_cutoff = time.time() - TMP_KEEP_HOURS * 3600
    for stale in TMP_DIR.glob("*.zip"):
        try:
            if stale.stat().st_mtime < tmp_cutoff:
                stale.unlink(missing_ok=True)
        except OSError:
            continue
    if removed:
        log.info("清理过期任务目录 %s 个", removed)
    return removed


async def run_forever(interval: int = 3600) -> None:
    while True:
        try:
            sweep_once()
        except Exception:
            log.exception("清理失败")
        await asyncio.sleep(interval)


def remove_job_dirs(job_dir: str | Path, out_dir: str | Path) -> None:
    for path in (job_dir, out_dir):
        shutil.rmtree(str(path), ignore_errors=True)

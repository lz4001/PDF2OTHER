"""PDFHub 服务入口：静态页 + 接口 + 调度器 + 清理任务。"""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from logging.handlers import TimedRotatingFileHandler

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import jobs, session, system
from .config import HOST, LOG_DIR, MAX_WORKERS, PORT, VERSION, WEB_DIR
from .queue.scheduler import Scheduler
from .services import cleanup
from .store import db


def setup_logging() -> None:
    handler = TimedRotatingFileHandler(LOG_DIR / "server.log", when="midnight",
                                       backupCount=30, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(handler)
        # 打包成无窗口 exe 时 stdout 是 None，此时只能靠日志文件
        if sys.stdout is not None:
            root.addHandler(logging.StreamHandler(sys.stdout))
    root.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    db.init()
    orphans = db.fail_orphans()
    if orphans:
        logging.getLogger("pdfhub").warning("重置 %s 个中断任务", orphans)

    scheduler = Scheduler()
    await scheduler.start()
    cleaner = asyncio.create_task(cleanup.run_forever())
    app.state.scheduler = scheduler

    logging.getLogger("pdfhub").info(
        "PDFHub %s 启动：http://%s:%s  并发 %s", VERSION, HOST, PORT, MAX_WORKERS)
    try:
        yield
    finally:
        cleaner.cancel()
        await scheduler.stop()


app = FastAPI(title="PDFHub", version=VERSION, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

app.include_router(session.router, prefix="/api", tags=["session"])
app.include_router(jobs.router, prefix="/api", tags=["jobs"])
app.include_router(system.router, prefix="/api", tags=["system"])


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(str(WEB_DIR / "index.html"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    from fastapi import Response

    icon = WEB_DIR / "favicon.ico"
    if icon.exists():
        return FileResponse(str(icon))
    return Response(status_code=204)

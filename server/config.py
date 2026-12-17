"""全局配置：路径、并发、配额。全部可用环境变量覆盖，方便换机器部署。

两种运行形态：
- 源码运行：程序根目录 = 项目目录，数据和网页都在里面
- 打包成 exe：代码被塞进内部目录（只读、可能随进程消失），
  所以数据必须落在 exe 旁边，网页从打包资源里读
"""

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    BASE_DIR = Path(sys.executable).resolve().parent        # 可写：放 data / logs
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))  # 只读：打包进来的 web
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    RESOURCE_DIR = BASE_DIR

DATA_DIR = Path(os.getenv("PDFHUB_DATA") or (BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "outputs"
TMP_DIR = DATA_DIR / "tmp"
DB_PATH = DATA_DIR / "pdfhub.db"
LOG_DIR = BASE_DIR / "logs"

# 网页优先用 exe 旁边那份（允许临时改样式），没有再退回打包进去的资源
WEB_DIR = BASE_DIR / "web"
if not WEB_DIR.exists():
    WEB_DIR = RESOURCE_DIR / "web"

HOST = os.getenv("PDFHUB_HOST", "0.0.0.0")
PORT = int(os.getenv("PDFHUB_PORT", "8765"))

# 并发：核数 - 2，至少 2
MAX_WORKERS = int(os.getenv("PDFHUB_WORKERS") or max(2, (os.cpu_count() or 4) - 2))
# 超过此体积视为重任务，独占运行，避免堵住小任务
HEAVY_MB = int(os.getenv("PDFHUB_HEAVY_MB", "50"))
JOB_TIMEOUT = int(os.getenv("PDFHUB_JOB_TIMEOUT", "600"))
RETAIN_DAYS = int(os.getenv("PDFHUB_RETAIN_DAYS", "7"))
MIN_FREE_GB = float(os.getenv("PDFHUB_MIN_FREE_GB", "5"))
# 单次上传总量上限，防止一个人把共享机器磁盘塞满
MAX_UPLOAD_MB = int(os.getenv("PDFHUB_MAX_UPLOAD_MB", "500"))
VERSION = "0.4.2"

# 桌面版行为：页面全关掉后服务自动退出，留不下后台进程。
# 只在 exe 里默认开；源码部署是给全组公用的，关一个人的网页不该关服务。
AUTOCLOSE = FROZEN and os.getenv("PDFHUB_AUTOCLOSE", "1") != "0"

for _d in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR, TMP_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)


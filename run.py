"""启动脚本：python run.py [--port 8765] [--host 0.0.0.0]

固定单进程：调度器与 HTTP 在同一个进程里，靠子进程隔离转换任务。
不要加 --workers，多进程会导致同一个任务被抢两次。
"""

import argparse
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
os.chdir(BASE)


def main() -> None:
    from server.config import HOST, PORT

    parser = argparse.ArgumentParser(description="PDFHub 本地服务")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    import uvicorn

    uvicorn.run("server.main:app", host=args.host, port=args.port,
                workers=1, log_level="info", access_log=False)


if __name__ == "__main__":
    main()

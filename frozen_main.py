"""打包成 exe 后的入口（PyInstaller 用这个文件，源码运行仍走 run.py）。

三个关键点：
1. `multiprocessing.freeze_support()` 必须最早调用——转换任务是独立子进程，
   frozen 状态下子进程靠它识别"我是被 spawn 出来的 worker"，否则会把整程序再开一遍。
2. 这是无控制台程序，stdout 是 None，日志只进 logs\\server.log。
3. 双击后自己等端口就绪再开浏览器；起不来弹窗提示，不让用户对着空气等。
"""

import argparse
import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def patch_streams() -> None:
    """无窗口 exe 里 sys.stdout/stderr 是 None，任何一个库 print 一下就炸或卡住。
    给它们接上 /dev/null，把"偶尔崩"变成"稳定跑"。"""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def trace(msg: str) -> None:
    """启动阶段的脚印：无控制台时可据此定位卡在哪一步。"""
    try:
        base = Path(sys.executable).resolve().parent
        with open(base / "boot.log", "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except Exception:
        pass
    try:
        if sys.stdout is not None:
            print(f"[boot] {msg}", flush=True)
    except Exception:
        pass


def port_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def notify(title: str, text: str) -> None:
    """无控制台时用系统弹窗说话。"""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)
    except Exception:
        pass


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("223.5.5.5", 80))
            return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def open_when_ready(port: int, timeout: float = 90.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open(port):
            try:
                webbrowser.open(f"http://localhost:{port}")
            except Exception:
                pass
            from server.config import VERSION

            # 没有控制台，地址只能靠弹窗告诉人，否则没法发给同事
            notify(f"PDFHub {VERSION} 已启动",
                   f"版本：{VERSION}（关掉网页后自动退出）\n\n"
                   f"本机访问：http://localhost:{port}\n"
                   f"同事访问：http://{lan_ip()}:{port}\n\n"
                   f"把第二行发给组里，同一内网就能用。\n"
                   f"用完关掉浏览器页面，服务会自己退出；转换还在跑时不会退。")
            return
        time.sleep(0.4)
    from server.config import BASE_DIR

    notify("PDFHub 启动失败", f"服务在 {int(timeout)} 秒内没起来。\n"
                              f"看日志：{BASE_DIR / 'logs' / 'server.log'}")


def main() -> None:
    patch_streams()
    trace("start")
    multiprocessing.freeze_support()  # 必须留在最前面
    trace("freeze_support done")

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true")
    args, _ = parser.parse_known_args()

    from server.config import HOST, PORT, VERSION

    trace(f"config ok, web_dir={__import__('server.config', fromlist=['WEB_DIR']).WEB_DIR}")

    host = args.host or HOST
    port = args.port or PORT

    if port_open(port):
        url = f"http://localhost:{port}"
        if not args.no_browser:
            webbrowser.open(url)
            notify("PDFHub 已在运行", f"服务已经开着了，直接打开浏览器访问 {url}。")
        return

    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()

    trace("importing uvicorn")
    import asyncio

    import uvicorn

    trace("importing server.main")
    from server.config import AUTOCLOSE
    from server.main import app

    trace(f"app ready, server on {host}:{port}")
    config = uvicorn.Config(app, host=host, port=port, workers=1,
                            log_level="warning", access_log=False)
    server = uvicorn.Server(config)

    def is_busy() -> bool:
        from server.store import db

        st = db.stats()
        return st.get("pending", 0) + st.get("running", 0) > 0

    async def serve() -> None:
        guard = None
        if AUTOCLOSE:
            from server.services import watchdog

            guard = asyncio.create_task(watchdog.watch(server, is_busy))
        await server.serve()
        if guard:
            guard.cancel()

    asyncio.run(serve())
    trace("server exited")


if __name__ == "__main__":
    main()

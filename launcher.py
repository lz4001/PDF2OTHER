"""PDFHub 双击启动器。

打包成 exe 后双击即可：首次自动建虚拟环境、装依赖，然后拉起服务并打开网页。
之后每次双击都是一步到位——已装好就不重复装，已在运行就直接开浏览器。

命中面板模式：exe 文件名里带「面板」，或带 --panel 参数。
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"
PORT = 8765
PYPI_HINT = "https://www.python.org/downloads/windows/"

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
CREATE_NEW_GROUP = 0x00000200 if sys.platform == "win32" else 0


def fix_console_encoding() -> None:
    """双击 exe 时控制台默认是 GBK，UTF-8 中文会显示成乱码，先切成 65001。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# ---------- 输出 ----------
def say(text: str = "", level: str = "info") -> None:
    prefix = {"info": "  ", "ok": "√ ", "warn": "! ", "err": "× ", "step": "→ "}[level]
    print(f"{prefix}{text}", flush=True)


def banner(title: str) -> None:
    print()
    print("=" * 58)
    print(f"  {title}")
    print("=" * 58)


def pause_and_exit(code: int = 0, message: str = "\n按回车键关闭窗口...") -> None:
    # 双击运行时窗口会立刻关掉，失败要留住窗口让人看清原因
    try:
        input(message)
    except Exception:
        pass
    raise SystemExit(code)


# ---------- 路径 ----------
def app_root() -> Path:
    """程序根目录：exe 所在目录；源码运行时是脚本目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = app_root()
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
RUN_PY = ROOT / "run.py"
PANEL_PY = ROOT / "panel.py"


# ---------- 环境 ----------
def port_open(port: int = PORT) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_ready(timeout: float = 40.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open():
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/system/health",
                                            timeout=1.5):
                    return True
            except Exception:
                pass
        time.sleep(0.4)
    return False


def base_python() -> str | None:
    """建 venv 需要一个系统 Python。"""
    for name in ("python", "python3"):
        path = shutil.which(name)
        if path:
            return path
    if sys.platform == "win32":
        path = shutil.which("py")
        if path:
            return path
    return None


def venv_exists() -> bool:
    return VENV_PY.exists()


def ensure_venv() -> bool:
    if venv_exists():
        return True
    py = base_python()
    if not py:
        say("这台机器没找到 Python，没法自动装运行环境。", "err")
        say(f"请先安装 Python 3.11 或更高版本（勾选 Add python.exe to PATH）：{PYPI_HINT}", "warn")
        return False
    say("首次运行，正在创建虚拟环境 .venv ...", "step")
    result = subprocess.run([py, "-m", "venv", str(ROOT / ".venv")], cwd=str(ROOT))
    if result.returncode != 0 or not venv_exists():
        say("创建虚拟环境失败，可能是 Python 安装不完整。", "err")
        return False
    say("虚拟环境就绪", "ok")
    return True


def deps_ready() -> bool:
    if not venv_exists():
        return False
    check = ("import fastapi, uvicorn, pymupdf, img2pdf, PIL, docx, openpyxl, pptx, "
             "pdfplumber, pdf2docx, rapidocr")
    result = subprocess.run([str(VENV_PY), "-c", check], cwd=str(ROOT),
                            capture_output=True, text=True)
    return result.returncode == 0


def install_deps(with_panel: bool = False) -> bool:
    say("正在安装依赖（首次约 3-6 分钟，走清华镜像）...", "step")
    cmd = [str(VENV_PY), "-m", "pip", "install", "-r", "requirements.txt",
           "-i", MIRROR, "--disable-pip-version-check"]
    if subprocess.run(cmd, cwd=str(ROOT)).returncode != 0:
        say("依赖安装失败。常见原因：公司网络限制、或 Python 版本过低（需 3.11+）。", "err")
        say("可以换个网络后重试，或手动执行：.venv\\Scripts\\python.exe -m pip install -r requirements.txt", "warn")
        return False
    if with_panel and (ROOT / "requirements-panel.txt").exists():
        say("正在安装运维面板依赖 PySide6（约 150MB）...", "step")
        subprocess.run([str(VENV_PY), "-m", "pip", "install", "-r", "requirements-panel.txt",
                        "-i", MIRROR, "--quiet", "--disable-pip-version-check"], cwd=str(ROOT))
    say("依赖安装完成", "ok")
    return True


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("223.5.5.5", 80))
            return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"


# ---------- 服务 ----------
def start_server() -> bool:
    log = ROOT / "logs" / "launcher-service.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        proc = subprocess.Popen([str(VENV_PY), str(RUN_PY)], cwd=str(ROOT),
                                stdout=out, stderr=out,
                                creationflags=CREATE_NO_WINDOW | CREATE_NEW_GROUP)
    say(f"服务进程已拉起（PID {proc.pid}），等待就绪 ...", "step")
    if not wait_ready():
        say("等了 40 秒服务还没起来，看看日志：logs\\launcher-service.log", "err")
        return False
    return True


def show_address() -> None:
    ip = lan_ip()
    say("", "info")
    say(f"本机访问：http://localhost:{PORT}", "ok")
    say(f"同事访问：http://{ip}:{PORT}   （同一内网，把这个地址发给组里）", "ok")
    say("", "info")


def open_browser() -> None:
    try:
        webbrowser.open(f"http://localhost:{PORT}")
    except Exception:
        pass


# ---------- 入口 ----------
def run_service_mode(no_browser: bool) -> int:
    banner("PDFHub 文档转换服务")
    if not RUN_PY.exists():
        say(f"找不到程序文件：{RUN_PY}", "err")
        say("请把 exe 放在 PDFHub 文件夹里一起使用。", "warn")
        return 1

    if port_open():
        say("服务已经在运行，不重复启动。", "ok")
        show_address()
        if not no_browser:
            open_browser()
        say("需要停止或用面板管理，双击「PDFHub运维面板」。", "info")
        return 0

    if not ensure_venv():
        return 1
    if not deps_ready():
        if not install_deps():
            return 1
    else:
        say("运行环境已就绪", "ok")

    if not start_server():
        return 1

    show_address()
    if not no_browser:
        open_browser()
    say("这个窗口可以直接关掉，服务在后台继续跑。", "info")
    say("要停止服务：双击「PDFHub运维面板」点停止。", "info")
    return 0


def run_panel_mode() -> int:
    banner("PDFHub 运维面板")
    if not PANEL_PY.exists():
        say(f"找不到面板程序：{PANEL_PY}", "err")
        return 1
    if not ensure_venv():
        return 1
    if not deps_ready():
        say("先装运行依赖 ...", "step")
        if not install_deps(with_panel=True):
            return 1
    try:
        import_check = subprocess.run([str(VENV_PY), "-c", "import PySide6"], cwd=str(ROOT),
                                      capture_output=True)
        if import_check.returncode != 0:
            say("正在安装面板依赖 PySide6（约 150MB，只需一次）...", "step")
            subprocess.run([str(VENV_PY), "-m", "pip", "install", "-r", "requirements-panel.txt",
                            "-i", MIRROR, "--disable-pip-version-check"], cwd=str(ROOT))
    except Exception:
        pass

    pythonw = VENV_PY.with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else VENV_PY
    subprocess.Popen([str(exe), str(PANEL_PY)], cwd=str(ROOT), creationflags=CREATE_NEW_GROUP)
    say("面板已打开（如果没看到窗口，检查任务栏）。", "ok")
    return 0


def main() -> int:
    fix_console_encoding()
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--panel", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args, _ = parser.parse_known_args()

    panel_mode = args.panel or "面板" in Path(sys.argv[0]).stem
    try:
        code = run_panel_mode() if panel_mode else run_service_mode(args.no_browser)
    except KeyboardInterrupt:
        code = 0
    except Exception as exc:  # 双击运行看不到 traceback，给句人话
        say(f"启动失败：{type(exc).__name__}: {exc}", "err")
        code = 1
    # 面板模式是纯 GUI 拉起，不需要留窗口
    if panel_mode:
        return code
    if code == 0:
        pause_and_exit(0, "\n按回车关闭此窗口（服务在后台继续运行）...")
    pause_and_exit(code)


if __name__ == "__main__":
    raise SystemExit(main())

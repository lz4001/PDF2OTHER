"""PDFHub 运维面板（服务器本机用，PySide6）。

组员用浏览器访问 8765；管理员在这台机器上跑 `python panel.py`，
看服务在不在、队列堵不堵、磁盘还剩多少、组件齐不齐，并做启停和清理。

刻意直接读 SQLite 与日志文件，而不是全走 HTTP：服务挂了、库还在，
面板照样能告诉你出了什么事。
"""

from __future__ import annotations

import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QMainWindow,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QSizePolicy, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from server.config import BASE_DIR, DATA_DIR, DB_PATH, LOG_DIR, OUTPUT_DIR, PORT, VERSION
from server.services import cleanup
from server.store import db

SERVICE_URL = f"http://127.0.0.1:{PORT}"
RUN_PY = BASE_DIR / "run.py"
SERVICE_LOG = LOG_DIR / "panel-service.log"

STATUS_TEXT = {"pending": "排队中", "running": "转换中", "done": "完成", "failed": "失败"}
STATUS_COLOR = {"pending": "#9a6b1f", "running": "#1667c0", "done": "#2e7d32", "failed": "#c62828"}
COLUMNS = ["创建时间", "类型", "提交人", "状态", "进度", "输入", "输出", "说明"]

QSS = """
QWidget { font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; color: #222; }
QMainWindow, #root { background: #f4f6f8; }
#card { background: #fff; border: 1px solid #e3e7ec; border-radius: 8px; }
#metricValue { font-size: 20px; font-weight: 600; }
#metricLabel { color: #8a94a3; font-size: 12px; }
#title { font-size: 17px; font-weight: 600; }
#hint { color: #8a94a3; font-size: 12px; }
QPushButton { background: #fff; border: 1px solid #d5dbe3; border-radius: 6px; padding: 6px 14px; }
QPushButton:hover { border-color: #1667c0; color: #1667c0; }
QPushButton:disabled { color: #b8c0cc; border-color: #e6eaf0; background: #fafbfc; }
QPushButton#primary { background: #1667c0; color: #fff; border: none; }
QPushButton#primary:hover { background: #135aa8; }
QPushButton#danger:hover { border-color: #c62828; color: #c62828; }
QTableWidget { background: #fff; border: 1px solid #e3e7ec; border-radius: 8px;
               gridline-color: #eef1f5; }
QHeaderView::section { background: #f7f9fb; border: none; border-bottom: 1px solid #e3e7ec;
                       padding: 6px; color: #5b6472; font-weight: 600; }
QPlainTextEdit { background: #1e2329; color: #cfe0ee; border-radius: 8px;
                 font-family: Consolas, "Courier New"; font-size: 12px; }
"""


def port_open(port: int = PORT) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def fetch_health(timeout: float = 1.5) -> dict | None:
    try:
        with urllib.request.urlopen(f"{SERVICE_URL}/api/system/health", timeout=timeout) as resp:
            import json

            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def listening_pid(port: int = PORT) -> int | None:
    """找出占着端口的进程——服务是计划任务拉起的，面板手里没有句柄。"""
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True,
                             text=True, timeout=8).stdout
    except Exception:
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
            try:
                return int(parts[4])
            except ValueError:
                continue
    return None


def tail_text(path: Path, max_lines: int = 250, max_bytes: int = 200_000) -> str:
    if not path.exists():
        return f"（还没有日志：{path}）"
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            data = fh.read()
    except OSError as exc:
        return f"（日志读取失败：{exc}）"
    lines = data.decode("utf-8", errors="replace").splitlines()
    return "\n".join(lines[-max_lines:])


def human_bytes(n: int | float | None) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit in ("B", "KB") else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}GB"


class Metric(QFrame):
    """一块指标卡：大数字 + 小标签。"""

    def __init__(self, label: str) -> None:
        super().__init__()
        self.setObjectName("card")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(2)
        self.value = QLabel("—")
        self.value.setObjectName("metricValue")
        cap = QLabel(label)
        cap.setObjectName("metricLabel")
        box.addWidget(self.value)
        box.addWidget(cap)

    def set(self, text: str, color: str | None = None) -> None:
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {color};" if color else "")


class Panel(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"PDFHub 运维面板 · v{VERSION}")
        self.resize(1080, 760)
        self.proc: subprocess.Popen | None = None
        self._fingerprint: tuple = ()
        self._ensure_db()
        self._build()
        self._refresh_all()

        self.fast_timer = QTimer(self)
        self.fast_timer.timeout.connect(self._refresh_state)
        self.fast_timer.start(2000)

        self.slow_timer = QTimer(self)
        self.slow_timer.timeout.connect(self._refresh_log)
        self.slow_timer.start(4000)

    # ---------- 界面 ----------
    @staticmethod
    def _ensure_db() -> None:
        """服务没启动过时库里还没有表，面板自己建一份，免得一打开全是读库失败。"""
        if DB_PATH.exists():
            return
        try:
            db.init()
        except Exception:
            pass

    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("PDFHub 运维面板")
        title.setObjectName("title")
        detail = QLabel(f"服务端口 {PORT} · 数据目录 {DATA_DIR}")
        detail.setObjectName("hint")
        head.addWidget(title)
        head.addSpacing(10)
        head.addWidget(detail)
        head.addStretch(1)

        self.btn_open = QPushButton("打开网页")
        self.btn_open.clicked.connect(lambda: webbrowser.open(SERVICE_URL))
        self.btn_start = QPushButton("启动服务")
        self.btn_start.setObjectName("primary")
        self.btn_start.clicked.connect(self.start_service)
        self.btn_stop = QPushButton("停止服务")
        self.btn_stop.setObjectName("danger")
        # 必须包一层：clicked 自带一个 bool，直接连会把 confirm=False 传进去，跳过确认框
        self.btn_stop.clicked.connect(lambda: self.stop_service())
        for b in (self.btn_open, self.btn_start, self.btn_stop):
            head.addWidget(b)
        outer.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.m_state = Metric("服务状态")
        self.m_queue = Metric("排队 / 转换中")
        self.m_disk = Metric("数据盘剩余")
        self.m_office = Metric("Office 引擎")
        self.m_ocr = Metric("OCR 引擎")
        for m in (self.m_state, self.m_queue, self.m_disk, self.m_office, self.m_ocr):
            cards.addWidget(m, 1)
        outer.addLayout(cards)

        bar = QHBoxLayout()
        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.clicked.connect(self._refresh_all)
        self.btn_clean = QPushButton("清理过期文件")
        self.btn_clean.clicked.connect(self.clean_expired)
        self.btn_purge = QPushButton("清空历史任务")
        self.btn_purge.setObjectName("danger")
        self.btn_purge.clicked.connect(self.purge_history)
        self.btn_data = QPushButton("打开数据目录")
        self.btn_data.clicked.connect(lambda: subprocess.Popen(["explorer", str(DATA_DIR)]))
        self.auto = QCheckBox("自动刷新")
        self.auto.setChecked(True)
        self.auto.toggled.connect(self._toggle_auto)
        for b in (self.btn_refresh, self.btn_clean, self.btn_purge, self.btn_data):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.auto)
        outer.addLayout(bar)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        outer.addWidget(self.table, 3)

        log_title = QLabel("服务日志（logs/server.log 尾部，每 4 秒刷新）")
        log_title.setObjectName("hint")
        outer.addWidget(log_title)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(600)
        outer.addWidget(self.log, 2)

        self.status = self.statusBar()
        self.status.showMessage("就绪")

    # ---------- 状态 ----------
    def _refresh_all(self) -> None:
        self._refresh_state()
        self._refresh_table()
        self._refresh_log()

    def _refresh_state(self) -> None:
        alive = port_open()
        if alive:
            health = fetch_health()
            self.m_state.set("运行中", "#2e7d32")
            if health:
                jobs = health.get("jobs") or {}
                self.m_queue.set(f"{jobs.get('pending', 0)} / {jobs.get('running', 0)}")
                disk = health.get("disk") or {}
                free = disk.get("free_gb")
                color = "#c62828" if (free or 0) < 10 else "#222"
                self.m_disk.set(f"{free}G", color)
                self.m_office.set("可用" if health.get("office_ready") else "缺失",
                                  "#2e7d32" if health.get("office_ready") else "#c62828")
                self.m_ocr.set("可用" if health.get("ocr") else "未装",
                               "#2e7d32" if health.get("ocr") else "#9a6b1f")
            else:
                self.status.showMessage("端口在监听，但健康接口没响应（可能在启动中）")
        else:
            self.m_state.set("已停止", "#c62828")
            self.m_office.set("—")
            self.m_ocr.set("—")
            self._refresh_offline_metrics()

        self.btn_start.setEnabled(not alive)
        self.btn_stop.setEnabled(alive)
        self.btn_open.setEnabled(alive)

    def _refresh_offline_metrics(self) -> None:
        """服务停了也想知道队列堵了多少、磁盘还剩多少，直接查库和磁盘。"""
        try:
            stats = db.stats()
            self.m_queue.set(f"{stats.get('pending', 0)} / {stats.get('running', 0)}")
        except Exception:
            self.m_queue.set("—")
        try:
            import shutil

            free = shutil.disk_usage(DATA_DIR).free / 1024 ** 3
            self.m_disk.set(f"{free:.1f}G", "#c62828" if free < 10 else "#222")
        except Exception:
            self.m_disk.set("—")

    def _refresh_table(self) -> None:
        try:
            jobs = db.list_jobs(limit=200)
        except Exception as exc:
            self.status.showMessage(f"读库失败：{exc}")
            return
        fingerprint = tuple((j["id"], j["status"], round(float(j["progress"] or 0), 2)) for j in jobs)
        if fingerprint == self._fingerprint:
            return
        self._fingerprint = fingerprint

        self.table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            status = job.get("status") or ""
            cells = [
                datetime.fromtimestamp(job["created_at"]).strftime("%m-%d %H:%M:%S")
                if job.get("created_at") else "",
                job.get("type") or "",
                job.get("owner") or "",
                STATUS_TEXT.get(status, status),
                f"{round(float(job.get('progress') or 0) * 100)}%",
                human_bytes(job.get("bytes_in")),
                human_bytes(job.get("bytes_out")),
                (job.get("error") or job.get("message") or "").replace("\n", " ")[:120],
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                if col == 3:
                    item.setForeground(QColor(STATUS_COLOR.get(status, "#222")))
                    font = QFont()
                    font.setBold(status in ("running", "pending"))
                    item.setFont(font)
                if col in (4, 5, 6, 0):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)

    def _refresh_log(self) -> None:
        text = tail_text(LOG_DIR / "server.log")
        if text != self.log.toPlainText():
            self.log.setPlainText(text)
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _toggle_auto(self, on: bool) -> None:
        if on:
            self.fast_timer.start(2000)
            self.slow_timer.start(4000)
        else:
            self.fast_timer.stop()
            self.slow_timer.stop()

    # ---------- 服务控制 ----------
    def start_service(self) -> None:
        if port_open():
            self.status.showMessage("服务已经在跑，不用重复启动")
            return
        if not RUN_PY.exists():
            QMessageBox.critical(self, "启动失败", f"找不到启动脚本：{RUN_PY}")
            return
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        creation = 0
        if sys.platform == "win32":
            creation = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            # 用 with：Popen 会自己复制句柄，父进程这头不能一直占着
            with open(SERVICE_LOG, "ab") as out:
                self.proc = subprocess.Popen([sys.executable, str(RUN_PY)], cwd=str(BASE_DIR),
                                             stdout=out, stderr=out, creationflags=creation)
        except Exception as exc:
            QMessageBox.critical(self, "启动失败", str(exc))
            return
        self.status.showMessage(f"已启动服务（PID {self.proc.pid}），等它监听 {PORT}…")
        for _ in range(40):
            QApplication.processEvents()
            time.sleep(0.25)
            if port_open():
                self.status.showMessage("服务已就绪")
                self._refresh_all()
                return
        QMessageBox.warning(self, "启动缓慢",
                            f"30 秒内没等到端口 {PORT} 监听，看看下面的日志或 {SERVICE_LOG}")

    def stop_service(self, confirm: bool = True) -> None:
        pid = self.proc.pid if (self.proc and self.proc.poll() is None) else listening_pid()
        if not pid:
            self.status.showMessage("没找到正在运行的服务进程")
            self._refresh_state()
            return
        if confirm and QMessageBox.question(
                self, "停止服务",
                f"确定停止服务（PID {pid}）？正在转换的任务会被中断并标记失败。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        graceful = self._request_stop(pid)
        for _ in range(50):
            QApplication.processEvents()
            time.sleep(0.2)
            if not port_open():
                break
        if port_open():
            # 优雅退出没走通，只能强杀；这时 worker 子进程可能留成孤儿，
            # 重启服务时 fail_orphans 会把它们对应的任务标成失败
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
            for _ in range(20):
                QApplication.processEvents()
                time.sleep(0.2)
                if not port_open():
                    break
            self.status.showMessage("服务已强制停止（下次启动会把中断任务标记为失败）")
        else:
            self.status.showMessage("服务已优雅停止" if graceful else "服务已停止")
        self._refresh_all()

    def _request_stop(self, pid: int) -> bool:
        """优先让服务自己退：uvicorn 收到 Ctrl+Break 会走 lifespan，
        把正在跑的子进程一起收掉；强杀会留下孤儿 worker 继续吃 CPU。"""
        if not (self.proc and self.proc.pid == pid and self.proc.poll() is None):
            return False
        try:
            self.proc.send_signal(signal.CTRL_BREAK_EVENT)
            return True
        except Exception:
            return False

    # ---------- 清理 ----------
    def clean_expired(self) -> None:
        try:
            removed = cleanup.sweep_once()
        except Exception as exc:
            QMessageBox.critical(self, "清理失败", str(exc))
            return
        self._fingerprint = ()
        self._refresh_all()
        QMessageBox.information(self, "清理完成", f"删掉了 {removed} 个过期任务目录（超过保留天数）。")

    def purge_history(self) -> None:
        try:
            jobs = db.list_jobs(limit=100000)
        except Exception as exc:
            QMessageBox.critical(self, "读库失败", str(exc))
            return
        dead = [j for j in jobs if j.get("status") in ("done", "failed")]
        if not dead:
            QMessageBox.information(self, "没有可清理的", "当前没有已完成或失败的任务。")
            return
        if QMessageBox.question(
                self, "清空历史任务",
                f"将删除 {len(dead)} 条已完成/失败任务的记录和产出文件，不可恢复。继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        removed, failed = 0, 0
        for job in dead:
            try:
                out_dir = OUTPUT_DIR / (job.get("uid") or "anon") / job["id"]
                cleanup.remove_job_dirs(job["job_dir"] or "", out_dir)
                db.delete(job["id"])
                removed += 1
            except Exception:
                failed += 1
        self._fingerprint = ()
        self._refresh_all()
        QMessageBox.information(self, "清理完成",
                                f"删除 {removed} 条" + (f"，{failed} 条失败" if failed else ""))


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    app.setApplicationName("PDFHub 面板")
    window = Panel()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

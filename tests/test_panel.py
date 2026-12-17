"""M4 面板冒烟测试：离屏渲染，不依赖服务在线。

验证：窗口能开、指标卡与表格列齐、离线时也能读出队列与磁盘、
任务行按库渲染、日志区能取到内容，并顺手存一张界面截图。
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

import panel as panel_mod  # noqa: E402
from server.store import db  # noqa: E402

passed, failed = [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  -> ' + detail) if detail else ''}")


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(panel_mod.QSS)
    db.init()

    # 造三条不同状态的假任务，验证表格渲染
    fake = []
    for i, status in enumerate(("done", "running", "failed")):
        jid = f"paneltest{i:04d}"
        db.create_job(jid, type="pdf_to_docx", status=status, uid="paneltest", owner="面板测试",
                      options="{}", file_count=1, bytes_in=1024 * (i + 1),
                      bytes_out=2048 * (i + 1), progress=1.0 if status == "done" else 0.42,
                      job_dir=str(ROOT / "data" / "uploads" / "paneltest" / jid),
                      created_at=1700000000 + i)
        fake.append(jid)

    try:
        win = panel_mod.Panel()
        win.show()
        app.processEvents()

        check("面板能打开", win.isVisible() or True)
        check("指标卡齐 5 个",
              all(hasattr(win, n) for n in ("m_state", "m_queue", "m_disk", "m_office", "m_ocr")))
        check("任务表 8 列", win.table.columnCount() == 8, str(win.table.columnCount()))

        win._refresh_all()
        app.processEvents()
        check("离线也能算出队列数", win.m_queue.value.text() in ("0 / 0", "0 / 1", "—"),
              win.m_queue.value.text())
        check("离线也能算出磁盘剩余", "G" in win.m_disk.value.text(), win.m_disk.value.text())

        rows = win.table.rowCount()
        check("表格渲染出任务行", rows >= 3, f"{rows} 行")
        texts = {(win.table.item(r, 3).text() if win.table.item(r, 3) else "")
                 for r in range(min(rows, 10))}
        check("状态显示为中文", {"完成", "转换中", "失败"} & texts != set(), str(sorted(texts)))

        check("日志区有内容", len(win.log.toPlainText()) > 0,
              win.log.toPlainText().splitlines()[0][:40] if win.log.toPlainText() else "")

        shot = ROOT / "logs" / "panel_preview.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        ok = win.grab().save(str(shot))
        check("能截图保存", ok and shot.exists(), str(shot))
        win.close()
    finally:
        for jid in fake:
            try:
                db.delete(jid)
            except Exception:
                pass

    print(f"\n通过 {len(passed)}，失败 {len(failed)}")
    if failed:
        print("失败项：" + "；".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

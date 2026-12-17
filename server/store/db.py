"""任务与用户的 SQLite 存储。只有调度进程写库，子进程只读写任务目录里的 JSON。"""

import sqlite3
import time
from typing import Any

from ..config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    type        TEXT NOT NULL,
    status      TEXT NOT NULL,
    uid         TEXT,
    owner       TEXT,
    options     TEXT,
    file_count  INTEGER DEFAULT 0,
    bytes_in    INTEGER DEFAULT 0,
    bytes_out   INTEGER DEFAULT 0,
    progress    REAL    DEFAULT 0,
    message     TEXT,
    error       TEXT,
    job_dir     TEXT,
    heavy       INTEGER DEFAULT 0,
    created_at  REAL,
    started_at  REAL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status  ON jobs(status, created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_uid     ON jobs(uid, created_at);

CREATE TABLE IF NOT EXISTS users (
    id         TEXT PRIMARY KEY,
    name       TEXT,
    emp_no     TEXT,
    dept       TEXT,
    created_at REAL
);
"""

FIELDS = ("type", "status", "uid", "owner", "options", "file_count", "bytes_in",
          "bytes_out", "progress", "message", "error", "job_dir", "heavy",
          "created_at", "started_at", "finished_at")


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=8000")
    return c


def init() -> None:
    c = _conn()
    try:
        c.executescript(SCHEMA)
        c.commit()
    finally:
        c.close()


def _run(sql: str, args: tuple = (), fetch: bool = False):
    c = _conn()
    try:
        cur = c.execute(sql, args)
        rows = cur.fetchall() if fetch else None
        c.commit()
        return rows
    finally:
        c.close()


def create_job(job_id: str, **kw: Any) -> None:
    now = time.time()
    rows = {k: kw.get(k) for k in FIELDS}
    rows["created_at"] = rows["created_at"] or now
    cols = ", ".join(["id"] + list(rows))
    marks = ", ".join(["?"] * (len(rows) + 1))
    _run(f"INSERT INTO jobs ({cols}) VALUES ({marks})", (job_id, *rows.values()))


def update(job_id: str, **kw: Any) -> None:
    items = [(k, v) for k, v in kw.items() if k in FIELDS]
    if not items:
        return
    sets = ", ".join(f"{k} = ?" for k, _ in items)
    _run(f"UPDATE jobs SET {sets} WHERE id = ?", (*[v for _, v in items], job_id))


def get(job_id: str) -> dict | None:
    rows = _run("SELECT * FROM jobs WHERE id = ?", (job_id,), fetch=True)
    return dict(rows[0]) if rows else None


def list_jobs(uid: str | None = None, limit: int = 60) -> list[dict]:
    if uid:
        rows = _run("SELECT * FROM jobs WHERE uid = ? ORDER BY created_at DESC LIMIT ?",
                    (uid, limit), fetch=True)
    else:
        rows = _run("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,), fetch=True)
    return [dict(r) for r in rows]


def pending(limit: int = 20) -> list[dict]:
    rows = _run("SELECT * FROM jobs WHERE status = 'pending' ORDER BY created_at LIMIT ?",
                (limit,), fetch=True)
    return [dict(r) for r in rows]


def running() -> list[dict]:
    rows = _run("SELECT * FROM jobs WHERE status = 'running' ORDER BY started_at", fetch=True)
    return [dict(r) for r in rows]


def stats() -> dict:
    rows = _run("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status", fetch=True)
    out = {r["status"]: r["n"] for r in rows}
    for s in ("pending", "running", "done", "failed"):
        out.setdefault(s, 0)
    return out


def fail_orphans() -> int:
    """服务重启后，把卡在 running 的任务标记为失败，允许用户重跑。"""
    rows = _run("SELECT id FROM jobs WHERE status = 'running'", fetch=True)
    for r in rows:
        update(r["id"], status="failed", error="服务重启导致任务中断，可重试",
               progress=0, finished_at=time.time())
    return len(rows)


def delete(job_id: str) -> None:
    _run("DELETE FROM jobs WHERE id = ?", (job_id,))


def upsert_user(uid: str, name: str, emp_no: str = "", dept: str = "") -> None:
    _run("INSERT INTO users (id, name, emp_no, dept, created_at) VALUES (?,?,?,?,?) "
         "ON CONFLICT(id) DO UPDATE SET name = ?, emp_no = ?, dept = ?",
         (uid, name, emp_no, dept, time.time(), name, emp_no, dept))


def get_user(uid: str) -> dict | None:
    rows = _run("SELECT * FROM users WHERE id = ?", (uid,), fetch=True)
    return dict(rows[0]) if rows else None

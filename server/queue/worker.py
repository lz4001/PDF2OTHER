"""子进程入口：一个任务一个进程。

只读写任务目录里的 spec/progress/result 三个 JSON，不碰数据库——
进程被强杀也不会留下锁或半截事务。

单独调试：python -m server.queue.worker <任务目录>
"""

import json
import os
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):  # 支持直接以脚本方式运行
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from server.converters.base import ConvertError, JobContext
from server.converters.registry import get_converter


def _write_result(job_dir: Path, payload: dict) -> None:
    tmp = job_dir / "result.json.tmp"
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, job_dir / "result.json")


def run_job(job_dir: str) -> None:
    job_dir = Path(job_dir)
    try:
        spec = json.loads((job_dir / "spec.json").read_text(encoding="utf-8"))
    except Exception as exc:
        _write_result(job_dir, {"ok": False, "error": f"任务描述读取失败：{exc}"})
        return

    try:
        ctx = JobContext(job_dir, spec)
        ctx.progress(0.02, "开始")
        outputs = get_converter(spec["type"])(ctx)
        if not outputs:
            raise ConvertError("转换完成但没有产出文件")
        _write_result(job_dir, {"ok": True, "outputs": outputs, "warnings": ctx.warnings})
    except ConvertError as exc:
        _write_result(job_dir, {"ok": False, "error": str(exc)})
    except MemoryError:
        _write_result(job_dir, {"ok": False, "error": "内存不足，文件过大，建议拆分后重试"})
    except Exception as exc:
        _write_result(job_dir, {
            "ok": False,
            "error": f"内部错误：{type(exc).__name__}: {exc}",
            "trace": traceback.format_exc()[-2000:],
        })


if __name__ == "__main__":
    run_job(sys.argv[1])

"""转换器基类与任务上下文。

每个转换器都是 `convert(ctx) -> list[dict]`，返回结果文件描述。
错误一律抛 ConvertError，它的文案会原样显示给用户——写人话，别甩堆栈。
"""

import json
import os
import re
import time
from pathlib import Path

BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ConvertError(Exception):
    """可读的转换失败原因，直接展示给用户。"""


class JobContext:
    def __init__(self, job_dir: Path, spec: dict):
        self.job_dir = Path(job_dir)
        self.spec = spec
        self.options: dict = spec.get("options") or {}
        self.src_dir = self.job_dir / "src"
        self.out_dir = Path(spec["out_dir"])
        self.work_dir = self.job_dir / "work"
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.warnings: list[str] = []
        self._last = 0.0

    @property
    def inputs(self) -> list[Path]:
        return [self.src_dir / name for name in self.spec["files"]]

    def warn(self, text: str) -> None:
        self.warnings.append(text)

    def progress(self, pct: float, message: str = "") -> None:
        """写进度文件给调度进程轮询；节流到 4 次/秒，避免小文件刷爆磁盘。"""
        pct = max(0.0, min(1.0, pct))
        now = time.time()
        if now - self._last < 0.25 and pct < 0.99:
            return
        self._last = now
        data = {"progress": round(pct, 3), "message": message}
        tmp = self.job_dir / "progress.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.job_dir / "progress.json")

    def out_path(self, name: str | None, default: str) -> Path:
        """把用户给的文件名收进 out_dir。

        选项里的 output_name 来自浏览器，必须当成不可信输入：去掉路径分隔符和
        Windows 非法字符，只保留最后一段，扩展名按默认产物纠正，
        否则 `..\\..\\x.pdf` 就能写到数据目录外面去。
        """
        target = Path(default)
        candidate = BAD_CHARS.sub("_", (name or "").strip()).strip(" .")
        if candidate in ("", ".", ".."):
            return self.out_dir / target.name
        if target.suffix and Path(candidate).suffix.lower() != target.suffix.lower():
            candidate = f"{candidate}{target.suffix}"
        return self.out_dir / candidate

    def output(self, path: Path) -> dict:
        # 兜底：转换器只能往自己的 out_dir 里写，越界直接判失败，不静默写出去
        if not Path(path).resolve().is_relative_to(self.out_dir.resolve()):
            raise ConvertError("产出路径越界，已阻止写入")
        return {"path": str(path), "name": path.name, "bytes": path.stat().st_size}


def open_pdf(path: Path):
    """统一打开 PDF：加密、损坏、空文档都给出人话提示，而不是抛底层异常。"""
    import pymupdf

    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise ConvertError(f"无法打开 {path.name}：文件可能已损坏（{exc}）") from exc

    if doc.needs_pass:
        doc.close()
        raise ConvertError(f"{path.name} 已加密，请先解密后再上传")
    if doc.page_count == 0:
        doc.close()
        raise ConvertError(f"{path.name} 是空文档")
    return doc


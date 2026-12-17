"""OCR 服务：RapidOCR（PP-OCRv6 + onnxruntime），模型随 wheel 分发，离线可用。

成本实测：引擎初始化约 3 秒，150 DPI 单页识别约 3 秒。
所以引擎在子进程内懒加载并复用——一个任务只付一次初始化成本。
"""

import logging
import threading

log = logging.getLogger("pdfhub.ocr")

_lock = threading.Lock()
_engine = None


def available() -> bool:
    try:
        import rapidocr  # noqa: F401
        return True
    except Exception:
        return False


def _get_engine():
    global _engine
    if _engine is not None:
        return _engine
    with _lock:
        if _engine is None:
            from rapidocr import RapidOCR

            _engine = RapidOCR()
            log.info("OCR 引擎已加载")
    return _engine


def recognize(pixmap, dpi: int) -> list[dict]:
    """识别一张位图，返回 [{text, score, rect}]，rect 已换算成 PDF 点坐标。"""
    import numpy as np
    from PIL import Image

    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    engine = _get_engine()
    try:
        with _lock:
            out = engine(np.array(image))
    except Exception as exc:
        raise RuntimeError(f"OCR 引擎调用失败：{exc}") from exc

    if out is None or not getattr(out, "txts", None):
        return []

    scale = 72.0 / dpi
    items = []
    for box, text, score in zip(out.boxes, out.txts, out.scores):
        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        items.append({
            "text": str(text),
            "score": float(score),
            "rect": (min(xs) * scale, min(ys) * scale, max(xs) * scale, max(ys) * scale),
        })
    return items

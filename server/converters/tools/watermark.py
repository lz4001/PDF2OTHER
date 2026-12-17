"""文字水印：平铺或居中。

为什么不做 45° 斜排：PyMuPDF 的文本旋转只接受 90 的倍数，硬转只能把整页转过去，
那就把正文也一起转了。斜排水印需要额外渲染整页位图，代价远大于收益，
所以这里只给「平铺」和「居中」两种，够内部文档用。
"""

import pymupdf

from ..base import ConvertError, open_pdf
from ._utils import out_name


def _fit_text(page, rect, text, max_size, color, opacity, align=1):
    """逐个降字号直到能塞进框里，避免长文字被截断或直接画不出来。"""
    size = max_size
    while size >= 6:
        rc = page.insert_textbox(rect, text, fontsize=size, fontname="china-s",
                                 color=color, fill_opacity=opacity, align=align)
        if rc >= 0:
            return True
        size -= 2
    return False


def convert(ctx) -> list[dict]:
    text = (ctx.options.get("text") or "").strip()
    if not text:
        raise ConvertError("请填写水印文字")
    text = text[:24]

    style = (ctx.options.get("style") or "tile").lower()
    try:
        opacity = float(ctx.options.get("opacity") or 0.14)
    except (TypeError, ValueError):
        opacity = 0.14
    opacity = max(0.03, min(opacity, 0.6))
    color = (0.45, 0.45, 0.45)

    outputs: list[dict] = []
    total = len(ctx.inputs)
    for idx, src in enumerate(ctx.inputs):
        ctx.progress(idx / total * 0.95, f"加水印 {src.name}")
        doc = open_pdf(src)
        try:
            for pno, page in enumerate(doc, start=1):
                rect = page.rect
                if style == "center":
                    size = min(rect.width, rect.height) / 10
                    box = pymupdf.Rect(rect.width * 0.08, rect.height * 0.44,
                                       rect.width * 0.92, rect.height * 0.44 + size * 2)
                    _fit_text(page, box, text, size, color, opacity)
                else:
                    step_x = rect.width / 3
                    size_hint = min(28.0, rect.width / 26)
                    step_y = max(size_hint * 3.0, 28)
                    y = step_y * 0.8
                    while y < rect.height - 10:
                        x = 0.0
                        while x < rect.width - 10:
                            box = pymupdf.Rect(x + 4, y, x + step_x - 4, y + size_hint * 1.6)
                            _fit_text(page, box, text, size_hint, color, opacity)
                            x += step_x
                        y += step_y
                ctx.progress(idx / total * 0.95 + pno / doc.page_count * 0.05, "")

            out = out_name(ctx, "_水印", "已加水印.pdf")
            doc.save(str(out), garbage=3, deflate=True)
        finally:
            doc.close()
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

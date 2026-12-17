"""页码：底部居中或右下角，支持自定义起始页码。"""

import pymupdf

from ..base import open_pdf
from ._utils import out_name

POSITIONS = {"bottom-center": "底部居中", "bottom-right": "右下角"}


def convert(ctx) -> list[dict]:
    position = (ctx.options.get("position") or "bottom-center").lower()
    if position not in POSITIONS:
        position = "bottom-center"
    try:
        start = max(1, int(ctx.options.get("start") or 1))
    except (TypeError, ValueError):
        start = 1

    outputs: list[dict] = []
    total = len(ctx.inputs)
    for idx, src in enumerate(ctx.inputs):
        ctx.progress(idx / total * 0.95, f"加页码 {src.name}")
        doc = open_pdf(src)
        try:
            page_total = doc.page_count
            for pno, page in enumerate(doc):
                rect = page.rect
                number = start + pno
                label = f"第 {number} 页 / 共 {page_total} 页"
                if position == "bottom-right":
                    box = pymupdf.Rect(rect.width - 190, rect.height - 34,
                                       rect.width - 24, rect.height - 12)
                    align = 2
                else:
                    box = pymupdf.Rect(0, rect.height - 34, rect.width, rect.height - 12)
                    align = 1
                page.insert_textbox(box, label, fontsize=9, fontname="china-s",
                                    color=(0.35, 0.35, 0.35), align=align)
            out = out_name(ctx, "_页码", "已加页码.pdf")
            doc.save(str(out), garbage=3, deflate=True)
        finally:
            doc.close()
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

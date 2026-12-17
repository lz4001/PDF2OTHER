"""纸张统一：把不同尺寸的页面统一成 A4 / A3 / Letter。

横版页面会自动按横版处理，不会被硬塞进竖版留两条黑边。
"""

import pymupdf

from ..base import open_pdf
from ._utils import out_name

SIZES = {
    "a4": (595.28, 841.89),
    "a3": (841.89, 1190.55),
    "letter": (612.0, 792.0),
}


def convert(ctx) -> list[dict]:
    key = (ctx.options.get("size") or "a4").lower()
    if key not in SIZES:
        key = "a4"
    width, height = SIZES[key]
    mode = (ctx.options.get("mode") or "fit").lower()   # fit=等比留白, fill=拉伸铺满

    outputs: list[dict] = []
    total = len(ctx.inputs)
    for idx, src in enumerate(ctx.inputs):
        ctx.progress(idx / total * 0.95, f"排版 {src.name}")
        doc = open_pdf(src)
        try:
            new = pymupdf.open()
            try:
                for page in doc:
                    landscape = page.rect.width > page.rect.height
                    w, h = (height, width) if landscape else (width, height)
                    np = new.new_page(width=w, height=h)
                    np.show_pdf_page(np.rect, doc, page.number,
                                     keep_proportion=(mode != "fill"))
                out = out_name(ctx, f"_{key.upper()}", f"{src.stem}_{key.upper()}.pdf")
                new.save(str(out), garbage=3, deflate=True)
            finally:
                new.close()
        finally:
            doc.close()
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

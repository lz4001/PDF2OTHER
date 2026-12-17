"""PDF → 图片：按 DPI 逐页渲染，PNG / JPG 可选。"""

import pymupdf

from .base import ConvertError, open_pdf

ALLOWED_DPI = (96, 120, 150, 200, 300, 400)


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    try:
        dpi = int(ctx.options.get("dpi") or 200)
    except (TypeError, ValueError):
        dpi = 200
    dpi = max(72, min(dpi, 600))

    fmt = (ctx.options.get("format") or "png").lower()
    if fmt not in ("png", "jpg"):
        fmt = "png"

    outputs: list[dict] = []
    total_pages = 0
    for src in files:
        doc = open_pdf(src)
        total_pages += doc.page_count
        doc.close()

    done = 0
    for src in files:
        doc = open_pdf(src)
        try:
            for i, page in enumerate(doc, start=1):
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                name = f"{src.stem}_第{i}页.{fmt}"
                path = ctx.out_dir / name
                if fmt == "jpg":
                    pix.save(str(path), jpg_quality=90)
                else:
                    pix.save(str(path))
                outputs.append(ctx.output(path))
                done += 1
                ctx.progress(done / max(total_pages, 1), f"{src.name} 第 {i} 页")
        finally:
            doc.close()

    if not outputs:
        raise ConvertError("没有渲染出任何页面")
    ctx.progress(1.0, "完成")
    return outputs

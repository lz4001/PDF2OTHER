"""压缩：三级策略，效果与代价都写清楚，别让用户以为都能压。

- light   无损清理：重写对象流、去冗余、压字体，文字与图片原样
- standard 重压缩图片：超过 200×200 的图片按 JPEG q78 重编码，尺寸不变
- extreme 整页转图片：110 DPI JPEG，体积最小但文字不可搜索、不可选中
"""

import pymupdf

from ..base import ConvertError, open_pdf
from ._utils import out_name

LEVELS = {"light": "轻度（无损清理）", "standard": "标准（重压缩图片）",
          "extreme": "极限（整页转图片）"}


def _size(num: float) -> str:
    return f"{num / 1048576:.1f}MB" if num >= 1048576 else f"{num / 1024:.0f}KB"


def _recompress_images(doc) -> int:
    changed = 0
    for page in doc:
        for img in page.get_images(full=True):
            xref = img[0]
            try:
                pix = pymupdf.Pixmap(doc, xref)
                if pix.width * pix.height < 200 * 200:
                    continue
                if pix.colorspace and pix.colorspace.n > 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                page.replace_image(xref, stream=pix.tobytes("jpeg", jpg_quality=78))
                changed += 1
            except Exception:
                continue  # 单张图处理不了就跳过，不影响整体压缩
    return changed


def _extreme(doc, target, ctx, dpi: int = 110) -> None:
    new = pymupdf.open()
    try:
        for i, page in enumerate(doc, start=1):
            ctx.progress(0.5 + 0.45 * i / doc.page_count, f"转图片 {i}/{doc.page_count}")
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            np = new.new_page(width=page.rect.width, height=page.rect.height)
            np.insert_image(np.rect, stream=pix.tobytes("jpeg", jpg_quality=70))
        new.save(str(target), garbage=4, deflate=True, deflate_images=True)
    finally:
        new.close()


def convert(ctx) -> list[dict]:
    outputs: list[dict] = []
    level = (ctx.options.get("level") or "light").lower()
    if level not in LEVELS:
        level = "light"

    total = len(ctx.inputs)
    for idx, src in enumerate(ctx.inputs):
        base = idx / total * 0.95
        ctx.progress(base, f"压缩 {src.name}")
        before = src.stat().st_size
        out = out_name(ctx, "_压缩", f"{src.stem}_压缩.pdf")

        doc = open_pdf(src)
        try:
            if level == "extreme":
                _extreme(doc, out, ctx)
            else:
                if level == "standard":
                    changed = _recompress_images(doc)
                    if changed == 0:
                        ctx.warn(f"{src.name} 没有可重压缩的大图，已按轻度处理")
                doc.save(str(out), garbage=4, clean=True, deflate=True,
                         deflate_images=True, deflate_fonts=True, use_objstms=1)
        finally:
            doc.close()

        after = out.stat().st_size
        if after >= before:
            ctx.warn(f"{src.name} 已经是紧凑文件，压缩后反而大了一点"
                     f"（{_size(before)} → {_size(after)}），建议直接用原文件")
        else:
            ctx.warn(f"{src.name}：{_size(before)} → {_size(after)}"
                     f"（-{100 - after / before * 100:.0f}%）")
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

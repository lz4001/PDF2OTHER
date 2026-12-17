"""合并：多个 PDF 按提交顺序拼成一个。"""

import pymupdf

from ..base import ConvertError, open_pdf
from ._utils import out_name


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    if len(files) < 2:
        raise ConvertError("合并至少需要 2 个 PDF")

    merged = pymupdf.open()
    try:
        total = len(files)
        for i, src in enumerate(files):
            ctx.progress(i / total * 0.95, f"拼接 {src.name}（{i + 1}/{total}）")
            doc = open_pdf(src)
            try:
                merged.insert_pdf(doc)
            finally:
                doc.close()

        out = out_name(ctx, "", "合并结果.pdf")
        merged.save(str(out), garbage=3, deflate=True)
    finally:
        merged.close()

    ctx.progress(1.0, "完成")
    return [ctx.output(out)]

"""页面级操作：提取指定页、删除指定页、旋转。"""

import pymupdf

from ..base import ConvertError, open_pdf
from ._utils import out_name, parse_pages, single


def extract(ctx) -> list[dict]:
    single(ctx.inputs, "提取页")
    src = ctx.inputs[0]
    doc = open_pdf(src)
    try:
        pages = parse_pages(ctx.options.get("ranges") or "", doc.page_count)
        ctx.progress(0.4, f"保留 {len(pages)} 页")
        new = pymupdf.open()
        try:
            for pno in pages:
                new.insert_pdf(doc, from_page=pno, to_page=pno)
            out = out_name(ctx, "_提取页", "提取结果.pdf")
            new.save(str(out), garbage=3, deflate=True)
        finally:
            new.close()
    finally:
        doc.close()

    ctx.progress(1.0, "完成")
    return [ctx.output(out)]


def delete(ctx) -> list[dict]:
    single(ctx.inputs, "删除页")
    src = ctx.inputs[0]
    doc = open_pdf(src)
    try:
        drop = set(parse_pages(ctx.options.get("ranges") or "", doc.page_count))
        keep = [i for i in range(doc.page_count) if i not in drop]
        if not keep:
            raise ConvertError("不能把所有页都删掉")
        ctx.progress(0.4, f"保留 {len(keep)} 页")
        new = pymupdf.open()
        try:
            for pno in keep:
                new.insert_pdf(doc, from_page=pno, to_page=pno)
            out = out_name(ctx, "_已删页", "删除后结果.pdf")
            new.save(str(out), garbage=3, deflate=True)
        finally:
            new.close()
    finally:
        doc.close()

    ctx.progress(1.0, "完成")
    return [ctx.output(out)]


def rotate(ctx) -> list[dict]:
    src_list = ctx.inputs
    try:
        angle = int(ctx.options.get("angle") or 90)
    except (TypeError, ValueError):
        angle = 90
    if angle not in (90, 180, 270):
        raise ConvertError("旋转角度只能是 90、180 或 270")

    outputs: list[dict] = []
    total = len(src_list)
    for idx, src in enumerate(src_list):
        ctx.progress(idx / total * 0.95, f"旋转 {src.name}")
        doc = open_pdf(src)
        try:
            ranges = (ctx.options.get("ranges") or "").strip()
            pages = parse_pages(ranges, doc.page_count) if ranges else list(range(doc.page_count))
            for pno in pages:
                page = doc[pno]
                page.set_rotation((page.rotation + angle) % 360)
            out = out_name(ctx, "_旋转", "旋转结果.pdf")
            doc.save(str(out), garbage=3, deflate=True)
        finally:
            doc.close()
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

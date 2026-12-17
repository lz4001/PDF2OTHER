"""PDF → Word，两种模式。

- editable：pdf2docx 重建真实段落与表格，能改字（默认）
- layout：每页渲图铺满页面，视觉一致但不可编辑，适合画册/标书/扫描件

扫描件（无文字层）在 editable 模式下会自动降级为 layout，并给出提示，
而不是丢一个空白 Word 给用户。
"""

import pymupdf
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Mm

from .base import ConvertError, open_pdf

DPI_LAYOUT = 200
SCANNED_CHARS_PER_PAGE = 25


def _text_chars(doc: pymupdf.Document, sample: int = 3) -> int:
    total = 0
    for i in range(min(sample, doc.page_count)):
        total += len(doc[i].get_text("text").strip())
    return total // max(1, min(sample, doc.page_count))


def _editable(src, dst, ctx) -> None:
    from pdf2docx import Converter

    cv = Converter(str(src))
    try:
        cv.convert(str(dst))
    except Exception as exc:
        raise ConvertError(f"Word 重建失败：{exc}") from exc
    finally:
        try:
            cv.close()
        except Exception:
            pass
    if not dst.exists() or dst.stat().st_size < 2000:
        raise ConvertError("Word 重建结果异常，建议改用「版面保真」模式重试")


def _layout(src, dst, ctx, dpi: int = DPI_LAYOUT) -> None:
    doc = open_pdf(src)
    try:
        first = doc[0].rect
        w_mm = first.width / 72 * 25.4
        h_mm = first.height / 72 * 25.4

        word = Document()
        section = word.sections[0]
        section.page_width = Mm(w_mm)
        section.page_height = Mm(h_mm)
        if w_mm > h_mm:
            section.orientation = WD_ORIENT.LANDSCAPE
        for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(section, side, Mm(0))

        for i, page in enumerate(doc):
            ctx.progress(0.1 + 0.85 * i / doc.page_count, f"渲染第 {i + 1}/{doc.page_count} 页")
            img = ctx.work_dir / f"layout_{i + 1}.jpg"
            page.get_pixmap(dpi=dpi, alpha=False).save(str(img), jpg_quality=88)
            word.add_picture(str(img), width=Mm(w_mm))
            if i < doc.page_count - 1:
                word.add_page_break()

        word.save(str(dst))
    finally:
        doc.close()


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    mode = (ctx.options.get("mode") or "editable").lower()
    if mode not in ("editable", "layout"):
        mode = "editable"

    outputs: list[dict] = []
    total = len(files)
    for idx, src in enumerate(files):
        base = 0.95 * idx / total
        span = 0.95 / total
        ctx.progress(base, f"读取 {src.name}")
        doc = open_pdf(src)
        chars = _text_chars(doc)
        doc.close()

        out = ctx.out_dir / (src.stem + ".docx")
        out.unlink(missing_ok=True)

        if mode == "editable" and chars < SCANNED_CHARS_PER_PAGE:
            ctx.warn(f"{src.name} 几乎没有文字层，疑似扫描件，已自动改用版面保真模式；"
                     f"要提取可编辑文字请改选「Word（扫描件 OCR）」")
            _layout(src, out, ctx)
        elif mode == "layout":
            _layout(src, out, ctx)
        else:
            ctx.progress(base + span * 0.2, f"重建 {src.name}")
            try:
                _editable(src, out, ctx)
            except ConvertError as exc:
                ctx.warn(f"{src.name} 可编辑模式失败（{exc}），已改用版面保真模式")
                _layout(src, out, ctx)

        outputs.append(ctx.output(out))
        ctx.progress(base + span, f"已完成 {idx + 1}/{total}")

    ctx.progress(1.0, "完成")
    return outputs

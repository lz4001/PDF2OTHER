"""扫描件 OCR：两种产出。

- searchable：保留原图，叠一层不可见文字 → 能搜索、能复制、版面不变
- to_docx：只取识别出的文字，重排成可编辑的 Word（图片不保留）

已经有文字层的页面默认跳过，不做重复识别；要强制重做传 force=true。
"""

import re

import pymupdf
from docx import Document
from docx.shared import Pt

from ..services import ocr
from .base import ConvertError, open_pdf

OCR_DPI = 300          # 小字识别率：300 DPI 明显好于 150
MIN_SCORE = 0.45       # 低于这个置信度不写文字层，避免污染检索结果
SKIP_CHARS = 25        # 页面已有这么多文字就认为不是扫描件
CJK = r"\u4e00-\u9fff"


def _ensure() -> None:
    if not ocr.available():
        raise ConvertError(
            "服务器没有安装 OCR 组件（rapidocr），无法处理扫描件。"
            "请先 pip install rapidocr 后再试。"
        )


def _recognize_page(page) -> list[dict]:
    pix = page.get_pixmap(dpi=OCR_DPI, alpha=False)
    return ocr.recognize(pix, OCR_DPI)


def _write_layer(page, items: list[dict]) -> int:
    """把识别结果写成不可见文字（render_mode=3），位置对齐原文。

    字号要给行高留余量：insert_textbox 放不下时会返回负数而不抛异常，
    所以逐档降字号重试，最后退回定点写入——文字层不可见，宁可略溢也不能丢。
    """
    written = 0
    for item in items:
        if item["score"] < MIN_SCORE:
            continue
        x0, y0, x1, y1 = item["rect"]
        height = y1 - y0
        text = item["text"].strip()
        if height <= 1 or not text:
            continue
        box = pymupdf.Rect(x0, y0, max(x1, x0 + 12), y1)
        done = False
        for ratio in (0.72, 0.6, 0.5):
            try:
                if page.insert_textbox(box, text, fontsize=max(4.0, height * ratio),
                                       fontname="china-s", render_mode=3, align=0) >= 0:
                    done = True
                    break
            except Exception:
                break
        if not done:
            try:
                page.insert_text((x0, y1 - height * 0.2), text,
                                 fontsize=max(4.0, height * 0.7),
                                 fontname="china-s", render_mode=3)
                done = True
            except Exception:
                done = False
        written += 1 if done else 0
    return written


def _join_lines(lines: list[str]) -> str:
    text = " ".join(lines)
    # 中文之间不留空格，英文单词之间保留
    return re.sub(rf"(?<=[{CJK}])\s+(?=[{CJK}])", "", text)


def _flush(word: Document, buffer: list[str]) -> None:
    if buffer:
        word.add_paragraph(_join_lines(buffer))


def searchable(ctx) -> list[dict]:
    _ensure()
    force = str(ctx.options.get("force") or "").lower() in ("1", "true", "yes")
    outputs: list[dict] = []

    for src in ctx.inputs:
        doc = open_pdf(src)
        try:
            total = doc.page_count
            skipped, ocr_pages = 0, 0
            for i, page in enumerate(doc, start=1):
                ctx.progress((i - 1) / total * 0.95, f"{src.name} 第 {i}/{total} 页识别")
                if not force and len(page.get_text("text").strip()) >= SKIP_CHARS:
                    skipped += 1
                    continue
                items = _recognize_page(page)
                if items and not _write_layer(page, items):
                    ctx.warn(f"{src.name} 第 {i} 页识别到 {len(items)} 段文字但写不进文字层")
                ocr_pages += 1

            out = ctx.out_path(ctx.options.get("output_name"), f"{src.stem}_可搜索.pdf")
            doc.save(str(out), garbage=3, deflate=True)
        finally:
            doc.close()

        if ocr_pages == 0:
            ctx.warn(f"{src.name} 每一页都已有文字层，没有做 OCR（原样另存）")
        elif skipped:
            ctx.warn(f"{src.name}：识别 {ocr_pages} 页，跳过 {skipped} 页已有文字的页面")
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs


def to_docx(ctx) -> list[dict]:
    _ensure()
    outputs: list[dict] = []

    for src in ctx.inputs:
        doc = open_pdf(src)
        try:
            word = Document()
            normal = word.styles["Normal"]
            normal.font.size = Pt(10.5)

            total = doc.page_count
            empty_pages = 0
            for i, page in enumerate(doc, start=1):
                ctx.progress((i - 1) / total * 0.95, f"{src.name} 第 {i}/{total} 页识别")
                items = _recognize_page(page)
                items = [it for it in items if it["score"] >= MIN_SCORE]
                if not items:
                    empty_pages += 1
                    word.add_paragraph(f"（第 {i} 页没有识别到文字）")
                else:
                    items.sort(key=lambda it: (round(it["rect"][1], 1), it["rect"][0]))
                    buffer: list[str] = []
                    prev_y = prev_h = prev_x = None
                    for item in items:
                        x0, y0, _x1, y1 = item["rect"]
                        height = max(y1 - y0, 1)
                        new_block = (
                            (prev_y is not None and y0 - prev_y > height * 1.8)
                            or (prev_x is not None and x0 - prev_x > 24)
                        )
                        if new_block and buffer:
                            _flush(word, buffer)
                            buffer = []
                        buffer.append(item["text"])
                        prev_y, prev_h, prev_x = y0, height, x0
                    _flush(word, buffer)

                if i < total:
                    word.add_page_break()

            if empty_pages == total:
                raise ConvertError(
                    f"{src.name} 整份都没有识别出文字。可能是空白页、图片过于模糊，"
                    f"或者文档是手写体（本期不支持）。"
                )
            if empty_pages:
                ctx.warn(f"{src.name}：有 {empty_pages} 页没识别出文字")

            out = ctx.out_path(ctx.options.get("output_name"), f"{src.stem}_OCR.docx")
            word.save(str(out))
        finally:
            doc.close()
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

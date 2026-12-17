"""PDF → 纯文本 / Markdown。

按版面块（block）取文本，保留阅读顺序；Markdown 模式下按字号推断标题层级。
只处理文字层，扫描件需要 OCR（M3）。
"""

from statistics import median

from .base import ConvertError, open_pdf


def _blocks(page) -> list[tuple]:
    items = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        lines, size = [], 0.0
        for line in block.get("lines", []):
            text = "".join(span.get("text", "") for span in line.get("spans", [])).strip()
            if text:
                lines.append(text)
            size = max([size] + [float(s.get("size", 0)) for s in line.get("spans", [])])
        if lines:
            items.append((round(block["bbox"][1], 1), round(block["bbox"][0], 1), "\n".join(lines), size))
    items.sort()
    return items


def _to_markdown(doc) -> str:
    sizes = [b[3] for page in doc for b in _blocks(page) if b[3] > 0]
    body = median(sizes) if sizes else 10.0
    parts: list[str] = []
    for pno, page in enumerate(doc, start=1):
        if pno > 1:
            parts.append("---")
        for _, _, text, size in _blocks(page):
            ratio = size / body if body else 1
            prefix = ""
            if ratio >= 1.5:
                prefix = "# "
            elif ratio >= 1.25:
                prefix = "## "
            elif ratio >= 1.1:
                prefix = "### "
            parts.append(prefix + text.replace("\n", " " if prefix else "\n"))
    return "\n\n".join(parts).strip() + "\n"


def _to_text(doc) -> str:
    parts: list[str] = []
    for page in doc:
        for _, _, text, _size in _blocks(page):
            parts.append(text)
    return "\n\n".join(parts).strip() + "\n"


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    want_md = (ctx.options.get("format") or "txt").lower() in ("md", "markdown")
    suffix = ".md" if want_md else ".txt"

    outputs: list[dict] = []
    total = len(files)
    for idx, src in enumerate(files):
        ctx.progress(idx / total * 0.95, f"提取 {src.name}")
        doc = open_pdf(src)
        try:
            content = _to_markdown(doc) if want_md else _to_text(doc)
        finally:
            doc.close()

        if len(content.strip()) < 10:
            raise ConvertError(
                f"{src.name} 没有可提取的文字，可能是扫描件。"
                f"扫描件需要 OCR（M3 版本提供），当前可先用「Word 版面保真」导出图片版。"
            )

        out = ctx.out_dir / (src.stem + suffix)
        out.write_text(content, encoding="utf-8")
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

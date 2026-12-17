"""提取 PDF 内嵌图片。同一张图被多页引用时只导出一次。"""

from ..base import ConvertError, open_pdf


def convert(ctx) -> list[dict]:
    try:
        min_kb = max(0, int(ctx.options.get("min_kb") or 8))
    except (TypeError, ValueError):
        min_kb = 8
    threshold = min_kb * 1024

    outputs: list[dict] = []
    total = len(ctx.inputs)
    for idx, src in enumerate(ctx.inputs):
        ctx.progress(idx / total * 0.95, f"提取 {src.name}")
        doc = open_pdf(src)
        try:
            seen: set[int] = set()
            count = 0
            for page in doc:
                for img in page.get_images(full=True):
                    xref = img[0]
                    if xref in seen:
                        continue
                    seen.add(xref)
                    try:
                        info = doc.extract_image(xref)
                    except Exception:
                        continue
                    data = info.get("image") or b""
                    if len(data) < threshold:
                        continue
                    count += 1
                    ext = (info.get("ext") or "png").lower()
                    out = ctx.out_dir / f"{src.stem}_图{count:02d}.{ext}"
                    out.write_bytes(data)
                    outputs.append(ctx.output(out))
            if count == 0:
                ctx.warn(f"{src.name} 里没有超过 {min_kb}KB 的内嵌图片")
        finally:
            doc.close()

    if not outputs:
        raise ConvertError(
            f"没有提取到图片。这个 PDF 可能以文字为主，或者图片太小"
            f"（当前阈值 {min_kb}KB，可以调小再试）。"
        )
    ctx.progress(1.0, "完成")
    return outputs

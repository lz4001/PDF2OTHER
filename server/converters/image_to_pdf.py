"""图片 → PDF。走 img2pdf 无损嵌入，不重新编码、不降画质。"""

from pathlib import Path

import img2pdf
from PIL import Image

from .base import ConvertError

# img2pdf 能直接吃的格式；其余先转 PNG
PASSTHROUGH = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".jp2"}


def _prepared(path: Path, work_dir: Path) -> Path:
    """把带透明通道 / img2pdf 不认识的格式统一转成白底 RGB PNG。"""
    suffix = path.suffix.lower()
    if suffix in PASSTHROUGH:
        try:
            with Image.open(path) as im:
                mode = im.mode
                im.verify()
            if mode not in ("RGBA", "LA", "P", "PA"):
                return path
        except Exception:
            pass

    try:
        with Image.open(path) as im:
            im.load()
            if im.mode in ("RGBA", "LA", "P", "PA"):
                rgba = im.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                canvas.paste(rgba, mask=rgba.split()[-1])
                out = im = canvas
            elif im.mode != "RGB":
                im = im.convert("RGB")
            target = work_dir / (path.stem + "_flat.png")
            im.save(target, "PNG", optimize=False)
            return target
    except Exception as exc:
        raise ConvertError(f"图片无法读取：{path.name}（{exc}）") from exc


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    if not files:
        raise ConvertError("没有可转换的图片")

    prepared: list[Path] = []
    for i, f in enumerate(files):
        ctx.progress(i / max(len(files), 1) * 0.6, f"预处理 {f.name}")
        prepared.append(_prepared(f, ctx.work_dir))

    page_size = (ctx.options.get("page_size") or "auto").lower()
    kwargs = {}
    if page_size == "a4":
        kwargs["layout_fun"] = img2pdf.get_layout_fun(
            (img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297)),
            fit=img2pdf.FitMode.into,
        )

    out = ctx.out_path(ctx.options.get("output_name"), "images.pdf")
    ctx.progress(0.7, "生成 PDF")
    try:
        with open(out, "wb") as fh:
            img2pdf.convert([str(p) for p in prepared], outputstream=fh, **kwargs)
    except Exception as exc:
        raise ConvertError(f"生成 PDF 失败：{exc}") from exc

    ctx.progress(1.0, "完成")
    return [ctx.output(out)]

"""PDF → PPT：每页渲染成一张铺满幻灯片的图。

这是「看得见、改不动」的模式——PDF 没有语义结构，硬拆成文本框只会得到
一堆位置错乱的黑块。要可编辑的演示稿，正确做法是回到源文件。
"""

from pptx import Presentation
from pptx.util import Emu

from .base import ConvertError, open_pdf

DPI = 150
EMU_PER_PT = 12700


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    outputs: list[dict] = []

    for src in files:
        doc = open_pdf(src)
        try:
            first = doc[0].rect
            prs = Presentation()
            prs.slide_width = Emu(int(first.width * EMU_PER_PT))
            prs.slide_height = Emu(int(first.height * EMU_PER_PT))
            blank = prs.slide_layouts[6]

            for i, page in enumerate(doc, start=1):
                ctx.progress(i / doc.page_count * 0.95, f"{src.name} 第 {i}/{doc.page_count} 页")
                slide = prs.slides.add_slide(blank)
                img = ctx.work_dir / f"slide_{i}.jpg"
                page.get_pixmap(dpi=DPI, alpha=False).save(str(img), jpg_quality=88)
                slide.shapes.add_picture(str(img), 0, 0,
                                         width=prs.slide_width, height=prs.slide_height)

            out = ctx.out_dir / (src.stem + ".pptx")
            prs.save(str(out))
            outputs.append(ctx.output(out))
        finally:
            doc.close()

    if not outputs:
        raise ConvertError("没有生成任何幻灯片")
    ctx.progress(1.0, "完成")
    return outputs

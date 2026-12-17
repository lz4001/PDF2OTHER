"""拆分：按每 N 页、每页一份、或按自定义区间各出一份。"""

import pymupdf

from ..base import ConvertError, open_pdf
from ._utils import parse_groups, single


def _save(doc, pages: list[int], target) -> None:
    new = pymupdf.open()
    try:
        for pno in pages:
            new.insert_pdf(doc, from_page=pno, to_page=pno)
        new.save(str(target), garbage=3, deflate=True)
    finally:
        new.close()


def convert(ctx) -> list[dict]:
    single(ctx.inputs, "拆分")
    src = ctx.inputs[0]
    doc = open_pdf(src)
    try:
        total = doc.page_count
        mode = (ctx.options.get("mode") or "every").lower()
        outputs: list[dict] = []

        if mode == "single":
            groups = [[i] for i in range(total)]
            labels = [f"第{i + 1}页" for i in range(total)]
        elif mode == "ranges":
            groups = parse_groups(ctx.options.get("ranges") or "", total)
            labels = [f"第{'、'.join(str(p + 1) for p in g[:1])}部分{i + 1}" for i, g in enumerate(groups)]
        else:
            try:
                size = max(1, int(ctx.options.get("size") or 1))
            except (TypeError, ValueError):
                size = 1
            size = min(size, total)
            groups = [list(range(i, min(i + size, total))) for i in range(0, total, size)]
            labels = [f"{g[0] + 1}-{g[-1] + 1}页" for g in groups]

        for idx, pages in enumerate(groups):
            ctx.progress(idx / len(groups) * 0.95, f"导出 {idx + 1}/{len(groups)}")
            target = ctx.out_dir / f"{src.stem}_{labels[idx]}.pdf"
            _save(doc, pages, target)
            outputs.append(ctx.output(target))
    finally:
        doc.close()

    if not outputs:
        raise ConvertError("没有生成任何拆分文件")
    ctx.progress(1.0, "完成")
    return outputs

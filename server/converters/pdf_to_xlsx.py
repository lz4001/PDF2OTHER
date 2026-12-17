"""PDF → Excel：抽取页面表格，一张表一个工作表。

pdfplumber 的强项是有线框的表；无框表格本期识别不稳，直接给出人话提示，
不硬凑一张错行错列的废表。
"""

import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .base import ConvertError, open_pdf


def _clean(cell) -> str:
    if cell is None:
        return ""
    return str(cell).replace("\n", " ").strip()


def _autofit(ws) -> None:
    widths: dict[int, int] = {}
    for row in ws.iter_rows():
        for cell in row:
            if cell.value:
                widths[cell.column] = max(widths.get(cell.column, 0), min(len(str(cell.value)), 40))
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(8, width * 1.6)


def _to_sheet_name(page_no: int, table_no: int, used: set[str]) -> str:
    name = f"P{page_no}-表{table_no}"
    while name in used:
        name += "_"
    used.add(name)
    return name[:31]


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    outputs: list[dict] = []

    for src in files:
        doc = open_pdf(src)
        pages = doc.page_count
        doc.close()

        wb = Workbook()
        wb.remove(wb.active)
        used: set[str] = set()
        table_count = 0

        with pdfplumber.open(str(src)) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                ctx.progress(pno / max(pages, 1) * 0.9, f"{src.name} 第 {pno}/{pages} 页找表格")
                try:
                    tables = page.extract_tables() or []
                except Exception:
                    tables = []
                for tno, table in enumerate(tables, start=1):
                    rows = [[_clean(c) for c in row] for row in table if row]
                    if len(rows) < 2 or max(len(r) for r in rows) < 2:
                        continue  # 一行或一列的不算表
                    ws = wb.create_sheet(_to_sheet_name(pno, tno, used))
                    for row in rows:
                        ws.append(row)
                    for cell in ws[1]:
                        cell.font = Font(bold=True)
                    for row in ws.iter_rows():
                        for cell in row:
                            cell.alignment = Alignment(vertical="center", wrap_text=True)
                    ws.freeze_panes = "A2"
                    _autofit(ws)
                    table_count += 1

        if table_count == 0:
            raise ConvertError(
                f"{src.name} 里没有识别到表格。"
                f"常见原因：表格没有边框、或整页是扫描图。"
                f"可以先用「PDF → Word（可编辑）」看看内容是否读得出来。"
            )

        out = ctx.out_dir / (src.stem + ".xlsx")
        wb.save(str(out))
        outputs.append(ctx.output(out))

    ctx.progress(1.0, "完成")
    return outputs

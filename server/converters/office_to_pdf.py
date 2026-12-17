"""Office → PDF：双通道。

1. 本机装了 MS Office → 走 COM，保真最高、速度最快
2. 否则走 LibreOffice 无头转换
3. 两条都不通 → 明确报错，不静默降级成图片
"""

import subprocess
import time
from pathlib import Path

from .base import ConvertError

WORD_EXT = {".doc", ".docx", ".rtf", ".odt"}
EXCEL_EXT = {".xls", ".xlsx", ".ods"}
PPT_EXT = {".ppt", ".pptx", ".odp"}

SOFFICE_CANDIDATES = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


def find_soffice() -> str | None:
    for path in SOFFICE_CANDIDATES:
        if Path(path).exists():
            return path
    return None


def _com_convert(src: Path, dst: Path) -> None:
    import pythoncom
    import win32com.client as win32

    pythoncom.CoInitialize()
    ext = src.suffix.lower()
    try:
        if ext in WORD_EXT:
            app = win32.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            doc = None
            try:
                doc = app.Documents.Open(str(src), ReadOnly=True, AddToRecentFiles=False)
                doc.SaveAs(str(dst), FileFormat=17)  # wdFormatPDF
            finally:
                if doc is not None:
                    doc.Close(0)
                app.Quit()
        elif ext in EXCEL_EXT:
            app = win32.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            wb = None
            try:
                wb = app.Workbooks.Open(str(src), ReadOnly=True, UpdateLinks=0)
                wb.ExportAsFixedFormat(0, str(dst))  # xlTypePDF
            finally:
                if wb is not None:
                    wb.Close(False)
                app.Quit()
        elif ext in PPT_EXT:
            app = win32.DispatchEx("PowerPoint.Application")
            pres = None
            try:
                pres = app.Presentations.Open(str(src), ReadOnly=True, WithWindow=False)
                pres.SaveAs(str(dst), 32)  # ppSaveAsPDF
            finally:
                if pres is not None:
                    pres.Close()
                app.Quit()
        else:
            raise ConvertError(f"不支持的类型：{src.suffix}")
    finally:
        pythoncom.CoUninitialize()


def _soffice_convert(soffice: str, src: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [soffice, "--headless", "--norestore", "--nolockcheck",
           "--convert-to", "pdf", "--outdir", str(out_dir), str(src)]
    proc = subprocess.run(cmd, capture_output=True, timeout=180)
    produced = out_dir / (src.stem + ".pdf")
    if not produced.exists():
        detail = (proc.stderr or proc.stdout or b"").decode("utf-8", "ignore").strip()[:300]
        raise ConvertError(f"LibreOffice 转换失败：{detail or '未生成文件'}")
    return produced


def _convert_one(src: Path, dst: Path, soffice: str | None, com_ok: bool) -> None:
    errors: list[str] = []
    if com_ok:
        try:
            _com_convert(src, dst)
            if dst.exists() and dst.stat().st_size > 0:
                return
            errors.append("COM 转换未产出文件")
        except Exception as exc:  # 单个文件失败就换通道，不整体崩
            errors.append(f"COM：{exc}")
    if soffice:
        try:
            produced = _soffice_convert(soffice, src, dst.parent)
            if produced.resolve() != dst.resolve():
                if dst.exists():
                    dst.unlink()
                produced.rename(dst)
            return
        except Exception as exc:
            errors.append(f"LibreOffice：{exc}")

    reason = "；".join(errors) or "本机既没有可用的 Microsoft Office，也没有 LibreOffice"
    raise ConvertError(f"{src.name} 转换失败：{reason}")


def convert(ctx) -> list[dict]:
    files = ctx.inputs
    if not files:
        raise ConvertError("没有可转换的文件")

    from ..services.env_check import office_available

    com_ok = office_available()
    soffice = find_soffice()
    if not com_ok and not soffice:
        raise ConvertError(
            "这台服务器既没有安装 Microsoft Office，也没有安装 LibreOffice，"
            "无法进行 Office 转 PDF。请安装其中之一后重试。"
        )

    outputs: list[dict] = []
    total = len(files)
    for i, src in enumerate(files):
        ctx.progress(i / total * 0.95, f"转换 {src.name}")
        dst = ctx.out_dir / (src.stem + ".pdf")
        if dst.exists():
            dst.unlink()
        started = time.time()
        _convert_one(src, dst, soffice, com_ok)
        if time.time() - started > 25:
            ctx.warn(f"{src.name} 耗时较长，建议检查文件是否过大")
        outputs.append(ctx.output(dst))
        ctx.progress((i + 1) / total * 0.95, f"已完成 {i + 1}/{total}")

    ctx.progress(1.0, "完成")
    return outputs

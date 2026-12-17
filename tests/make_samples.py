"""生成 M0 测试样本：带透明通道的 PNG、普通 JPG、BMP、以及用 Word COM 造的 DOCX。"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

SAMPLES = Path(__file__).resolve().parent / "samples"
SAMPLES.mkdir(parents=True, exist_ok=True)


def make_images() -> None:
    png = Image.new("RGBA", (800, 600), (255, 255, 255, 0))
    d = ImageDraw.Draw(png)
    d.rectangle([40, 40, 760, 560], fill=(31, 111, 235, 255))
    d.text((60, 60), "PDFHub alpha test", fill=(255, 255, 255, 255))
    png.save(SAMPLES / "alpha.png")

    jpg = Image.new("RGB", (1000, 700), (240, 244, 250))
    d = ImageDraw.Draw(jpg)
    d.rectangle([100, 100, 900, 600], outline=(31, 111, 235), width=8)
    jpg.save(SAMPLES / "photo.jpg", quality=92)

    bmp = Image.new("RGB", (400, 300), (250, 250, 252))
    bmp.save(SAMPLES / "scan.bmp")

    print("图片样本已生成")


def make_docx() -> None:
    target = SAMPLES / "contract.docx"
    if target.exists():
        target.unlink()
    import pythoncom
    import win32com.client as win32

    pythoncom.CoInitialize()
    app = win32.DispatchEx("Word.Application")
    app.Visible = False
    app.DisplayAlerts = 0
    doc = None
    try:
        doc = app.Documents.Add()
        para = doc.Content
        para.Text = "PDFHub 转换测试文档\r\n这是第二段，用于验证 Office 转 PDF 的段落保真。"
        doc.SaveAs2(str(target), FileFormat=16)  # wdFormatDocumentDefault = docx
        print("DOCX 样本已生成")
    finally:
        if doc is not None:
            doc.Close(0)
        app.Quit()
        pythoncom.CoUninitialize()


if __name__ == "__main__":
    make_images()
    try:
        make_docx()
    except Exception as exc:
        print(f"DOCX 样本生成失败（Office COM 不可用）：{exc}", file=sys.stderr)

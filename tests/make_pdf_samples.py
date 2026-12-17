"""生成 M1 测试用的 PDF 样本：两页文字 + 一页带边框的表格 + 一份加密 PDF。"""

from pathlib import Path

import pymupdf

SAMPLES = Path(__file__).resolve().parent / "samples"
SAMPLES.mkdir(parents=True, exist_ok=True)


def make_report() -> Path:
    target = SAMPLES / "report.pdf"
    doc = pymupdf.open()

    page = doc.new_page()  # A4: 595 x 842
    page.insert_text((72, 90), "Quarterly Report 2026", fontsize=22, fontname="hebo")
    page.insert_text((72, 128), "Generated for PDFHub conversion tests.", fontsize=11)
    y = 170
    for i in range(6):
        page.insert_text((72, y), f"Paragraph {i + 1}: the quick brown fox jumps over the lazy dog.",
                         fontsize=10)
        y += 18

    page2 = doc.new_page()
    page2.insert_text((72, 90), "Table", fontsize=16, fontname="hebo")

    cols = [72, 200, 330, 460]
    rows = [120, 152, 184, 216]
    for x in cols:
        page2.draw_line((x, rows[0]), (x, rows[-1]), width=0.8)
    for y_line in rows:
        page2.draw_line((cols[0], y_line), (cols[-1], y_line), width=0.8)

    data = [["Name", "Qty", "Price"], ["Widget", "12", "3.50"], ["Gadget", "7", "12.00"]]
    for r, row in enumerate(data):
        for c, value in enumerate(row):
            page2.insert_text((cols[c] + 6, rows[r] + 21), value, fontsize=10)

    doc.save(target)
    doc.close()
    return target


def make_encrypted() -> Path:
    target = SAMPLES / "locked.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 90), "secret", fontsize=12)
    doc.save(target, encryption=pymupdf.PDF_ENCRYPT_AES_256,
             owner_pw="owner", user_pw="user")
    doc.close()
    return target


def make_scanned() -> Path:
    """只有图没有文字层的 PDF，用来验证扫描件降级逻辑。"""
    target = SAMPLES / "scanned.pdf"
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (900, 1200), (252, 252, 254))
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, 840, 1140], outline=(20, 20, 20), width=3)
    for i in range(8):
        d.line([(90, 140 + i * 60), (800, 140 + i * 60)], fill=(60, 60, 60), width=4)
    tmp = SAMPLES / "_scan.jpg"
    img.save(tmp, quality=88)

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, filename=str(tmp))
    doc.save(target)
    doc.close()
    tmp.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    for fn in (make_report, make_encrypted, make_scanned):
        path = fn()
        print(f"{path.name}: {path.stat().st_size} 字节")

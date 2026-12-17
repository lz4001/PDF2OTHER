"""转换器注册表：类型 → 实现、显示名、工具箱表单定义、以及按扩展名自动判断。"""

from pathlib import Path

from . import (image_to_pdf, office_to_pdf, pdf_ocr, pdf_to_docx,
               pdf_to_image, pdf_to_pptx, pdf_to_text, pdf_to_xlsx)
from .base import ConvertError
from .tools import (compress as t_compress, images as t_images, merge as t_merge,
                    numbering as t_numbering, pages as t_pages, resize as t_resize,
                    security as t_security, split as t_split, watermark as t_watermark)

CONVERTERS = {
    # 转成 PDF
    "image_to_pdf": image_to_pdf.convert,
    "office_to_pdf": office_to_pdf.convert,
    # PDF 转出去
    "pdf_to_docx": pdf_to_docx.convert,
    "pdf_to_xlsx": pdf_to_xlsx.convert,
    "pdf_to_pptx": pdf_to_pptx.convert,
    "pdf_to_image": pdf_to_image.convert,
    "pdf_to_text": pdf_to_text.convert,
    # 扫描件 OCR
    "pdf_ocr_search": pdf_ocr.searchable,
    "pdf_ocr_docx": pdf_ocr.to_docx,
    # 工具箱
    "tool_merge": t_merge.convert,
    "tool_split": t_split.convert,
    "tool_extract": t_pages.extract,
    "tool_delete": t_pages.delete,
    "tool_rotate": t_pages.rotate,
    "tool_compress": t_compress.convert,
    "tool_encrypt": t_security.encrypt,
    "tool_decrypt": t_security.decrypt,
    "tool_watermark": t_watermark.convert,
    "tool_number": t_numbering.convert,
    "tool_resize": t_resize.convert,
    "tool_images": t_images.convert,
}

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff", ".gif"}
OFFICE_EXT = (office_to_pdf.WORD_EXT | office_to_pdf.EXCEL_EXT | office_to_pdf.PPT_EXT)
PDF_EXT = {".pdf"}

LABELS = {
    "image_to_pdf": "图片 → PDF",
    "office_to_pdf": "Office → PDF",
    "pdf_to_docx": "PDF → Word",
    "pdf_to_xlsx": "PDF → Excel",
    "pdf_to_pptx": "PDF → PPT",
    "pdf_to_image": "PDF → 图片",
    "pdf_to_text": "PDF → 文本",
    "pdf_ocr_search": "扫描件 → 可搜索 PDF",
    "pdf_ocr_docx": "扫描件 → Word（OCR）",
    "tool_merge": "合并 PDF",
    "tool_split": "拆分 PDF",
    "tool_extract": "提取指定页",
    "tool_delete": "删除指定页",
    "tool_rotate": "旋转页面",
    "tool_compress": "压缩 PDF",
    "tool_encrypt": "加密 PDF",
    "tool_decrypt": "解密 PDF",
    "tool_watermark": "加文字水印",
    "tool_number": "添加页码",
    "tool_resize": "统一纸张尺寸",
    "tool_images": "提取内嵌图片",
}

# 上传 PDF 时前端展示的输出去向，options 会合并进任务参数
PDF_TARGETS = [
    {"key": "pdf_to_docx", "label": "Word（可编辑）", "options": {"mode": "editable"}},
    {"key": "pdf_to_docx", "label": "Word（版面保真，不可编辑）", "options": {"mode": "layout"}},
    {"key": "pdf_to_xlsx", "label": "Excel（抽表格）", "options": {}},
    {"key": "pdf_to_pptx", "label": "PPT（每页一图）", "options": {}},
    {"key": "pdf_to_image", "label": "图片（PNG）", "options": {"format": "png"}},
    {"key": "pdf_to_text", "label": "纯文本（TXT）", "options": {"format": "txt"}},
    {"key": "pdf_to_text", "label": "Markdown（MD）", "options": {"format": "md"}},
    {"key": "pdf_ocr_search", "label": "可搜索 PDF（扫描件 OCR）", "options": {"force": "no"}},
    {"key": "pdf_ocr_docx", "label": "Word（扫描件 OCR）", "options": {}},
]

# 工具箱表单：前端按 fields 自动渲染，后端按 key 派发，加功能不用动前端
TOOLS = [
    {"key": "tool_merge", "label": "合并成一个 PDF", "min": 2, "max": 0,
     "hint": "按提交顺序拼接，至少 2 个文件", "fields": []},
    {"key": "tool_split", "label": "拆分 PDF", "min": 1, "max": 1,
     "hint": "按方式拆成多个文件，结果自动打包 ZIP", "fields": [
         {"key": "mode", "label": "拆分方式", "type": "select", "default": "every",
          "options": [{"value": "every", "label": "每 N 页一份"},
                      {"value": "single", "label": "每页一份"},
                      {"value": "ranges", "label": "按自定义区间"}]},
         {"key": "size", "label": "每份页数", "type": "number", "default": "2"},
         {"key": "ranges", "label": "区间", "type": "text", "placeholder": "1-3,4-"},
     ]},
    {"key": "tool_extract", "label": "提取指定页", "min": 1, "max": 1,
     "hint": "把选中的页单独导出成一个 PDF", "fields": [
         {"key": "ranges", "label": "要保留的页", "type": "text", "placeholder": "1-3,5,8-10"}]},
    {"key": "tool_delete", "label": "删除指定页", "min": 1, "max": 1,
     "hint": "把选中的页去掉，其余保留", "fields": [
         {"key": "ranges", "label": "要删除的页", "type": "text", "placeholder": "2,5-7"}]},
    {"key": "tool_rotate", "label": "旋转页面", "min": 1, "max": 0,
     "hint": "不填页码则整份旋转", "fields": [
         {"key": "angle", "label": "角度", "type": "select", "default": "90"},
         {"key": "ranges", "label": "页码", "type": "text", "placeholder": "留空=全部"}]},
    {"key": "tool_compress", "label": "压缩 PDF", "min": 1, "max": 0,
     "hint": "极限模式会把页面转成图片，文字将不可搜索", "fields": [
         {"key": "level", "label": "压缩级别", "type": "select", "default": "light",
          "options": [{"value": "light", "label": "轻度（无损清理）"},
                      {"value": "standard", "label": "标准（重压缩图片）"},
                      {"value": "extreme", "label": "极限（整页转图片）"}]}]},
    {"key": "tool_encrypt", "label": "加密（设密码）", "min": 1, "max": 1,
     "hint": "AES-256，打开文件需要输入密码", "fields": [
         {"key": "password", "label": "密码", "type": "password", "placeholder": "至少 4 位"},
         {"key": "allow_print", "label": "允许打印与复制", "type": "select", "default": "yes",
          "options": [{"value": "yes", "label": "允许"}, {"value": "no", "label": "禁止"}]}]},
    {"key": "tool_decrypt", "label": "解密（去密码）", "min": 1, "max": 1,
     "hint": "需要知道原密码", "fields": [
         {"key": "password", "label": "原密码", "type": "password", "placeholder": "没有密码可留空"}]},
    {"key": "tool_watermark", "label": "加文字水印", "min": 1, "max": 0,
     "hint": "平铺适合内部资料，居中适合单页标注", "fields": [
         {"key": "text", "label": "水印文字", "type": "text", "placeholder": "内部资料 请勿外传"},
         {"key": "style", "label": "样式", "type": "select", "default": "tile",
          "options": [{"value": "tile", "label": "平铺"}, {"value": "center", "label": "居中"}]}]},
    {"key": "tool_number", "label": "添加页码", "min": 1, "max": 0,
     "hint": "格式为「第 X 页 / 共 N 页」", "fields": [
         {"key": "position", "label": "位置", "type": "select", "default": "bottom-center",
          "options": [{"value": "bottom-center", "label": "底部居中"},
                      {"value": "bottom-right", "label": "右下角"}]},
         {"key": "start", "label": "起始页码", "type": "number", "default": "1"}]},
    {"key": "tool_resize", "label": "统一纸张尺寸", "min": 1, "max": 0,
     "hint": "横版页面自动按横版排，不会被硬塞竖版", "fields": [
         {"key": "size", "label": "目标纸张", "type": "select", "default": "a4",
          "options": [{"value": "a4", "label": "A4"}, {"value": "a3", "label": "A3"},
                      {"value": "letter", "label": "Letter"}]},
         {"key": "mode", "label": "缩放方式", "type": "select", "default": "fit",
          "options": [{"value": "fit", "label": "等比缩放（留白）"},
                      {"value": "fill", "label": "拉伸铺满（会变形）"}]}]},
    {"key": "tool_images", "label": "提取内嵌图片", "min": 1, "max": 0,
     "hint": "同一张图被多页引用时只导出一次", "fields": [
         {"key": "min_kb", "label": "最小体积(KB)", "type": "number", "default": "8"}]},
]

SUPPORTED_HINT = ("PDF、图片（jpg/png/bmp/webp/tif/gif）、Word（doc/docx/rtf/odt）、"
                  "Excel（xls/xlsx/ods）、PPT（ppt/pptx/odp）")


def get_converter(kind: str):
    conv = CONVERTERS.get(kind)
    if conv is None:
        raise ConvertError(f"暂不支持的任务类型：{kind}")
    return conv


def check_ext(kind: str, names: list[str]) -> None:
    """前端指定了类型时核对扩展名——否则「PDF → Word」传个 xlsx 会一路跑到库里才炸。"""
    if kind == "image_to_pdf":
        allowed = IMAGE_EXT
    elif kind == "office_to_pdf":
        allowed = set(OFFICE_EXT)
    else:
        allowed = PDF_EXT
    bad = sorted({(Path(n).suffix.lower() or "(无扩展名)") for n in names} - allowed)
    if bad:
        raise ConvertError(
            f"「{LABELS.get(kind, kind)}」不接收这些文件：{', '.join(bad)}；"
            f"该功能只接受 {', '.join(sorted(allowed))}"
        )


def validate(kind: str, file_count: int) -> None:
    """工具箱对文件数量有硬要求，在落盘前就拦掉，别白传一遍。"""
    for tool in TOOLS:
        if tool["key"] != kind:
            continue
        low, high = tool.get("min", 1), tool.get("max", 0)
        if file_count < low:
            raise ConvertError(f"「{tool['label']}」至少需要 {low} 个文件")
        if high and file_count > high:
            raise ConvertError(f"「{tool['label']}」一次只能处理 {high} 个文件")
        return


def detect_type(names: list[str]) -> str:
    """按扩展名判断类型；混选或未知类型直接拒绝，避免转出一堆垃圾。

    PDF 的输出去向由用户在界面上选，这里只给一个默认值（PDF → Word 可编辑）。
    """
    exts = {Path(n).suffix.lower() for n in names}
    kinds: set[str] = set()
    unknown: set[str] = set()

    for ext in exts:
        if ext in IMAGE_EXT:
            kinds.add("image_to_pdf")
        elif ext in OFFICE_EXT:
            kinds.add("office_to_pdf")
        elif ext in PDF_EXT:
            kinds.add("pdf")
        else:
            unknown.add(ext or "(无扩展名)")

    if unknown:
        raise ConvertError(
            f"这些格式本期还不支持：{', '.join(sorted(unknown))}。当前支持：{SUPPORTED_HINT}"
        )
    if len(kinds) > 1:
        raise ConvertError("一次只能提交同一种类型的文件：PDF、图片、Office 请分开提交")
    if not kinds:
        raise ConvertError("没有识别到可转换的文件")

    kind = kinds.pop()
    return "pdf_to_docx" if kind == "pdf" else kind


def is_pdf_batch(names: list[str]) -> bool:
    return bool(names) and all(Path(n).suffix.lower() in PDF_EXT for n in names)

"""系统接口：健康检查与能力清单（前端据此渲染可选类型与工具箱表单）。"""

from fastapi import APIRouter

from ..converters.office_to_pdf import EXCEL_EXT, PPT_EXT, WORD_EXT
from ..converters.registry import IMAGE_EXT, LABELS, PDF_TARGETS, SUPPORTED_HINT, TOOLS
from ..config import AUTOCLOSE
from ..services import ocr, watchdog
from ..services.env_check import health

router = APIRouter()

OCR_TARGETS = {"pdf_ocr_search", "pdf_ocr_docx"}


@router.post("/ping")
def ping():
    """页面活着就敲一下。桌面版据此判断"人走了没"，网页版忽略即可。"""
    watchdog.touch()
    return {"ok": True, "autoclose": AUTOCLOSE, **watchdog.snapshot()}


@router.get("/system/health")
def system_health():
    return health()


@router.get("/system/capabilities")
def capabilities():
    has_ocr = ocr.available()
    targets = [t for t in PDF_TARGETS
               if has_ocr or t["key"] not in OCR_TARGETS]
    unsupported = ["HTML → PDF（V2）", "PDF 表单与电子签名（V2）", "按文件大小拆分（V2）"]
    if not has_ocr:
        unsupported.insert(0, "扫描件 OCR（服务器没装 rapidocr）")
    return {
        "types": [
            {"key": "image_to_pdf", "label": LABELS["image_to_pdf"], "ext": sorted(IMAGE_EXT)},
            {"key": "office_to_pdf", "label": LABELS["office_to_pdf"],
             "ext": sorted(WORD_EXT | EXCEL_EXT | PPT_EXT)},
            {"key": "pdf_to_any", "label": "PDF → 其他", "ext": [".pdf"]},
        ],
        "pdf_targets": targets,
        "tools": TOOLS,
        "supported_hint": SUPPORTED_HINT,
        "unsupported": unsupported,
    }

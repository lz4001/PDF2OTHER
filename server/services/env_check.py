"""环境自检：Office / LibreOffice / 磁盘 / 引擎版本。前端顶栏和健康检查都吃这个。"""

import shutil
from pathlib import Path

import pymupdf

from ..config import DATA_DIR, VERSION

OFFICE_PATHS = (
    r"C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE",
    r"C:\Program Files (x86)\Microsoft Office\root\Office16\WINWORD.EXE",
    r"C:\Program Files\Microsoft Office\Office16\WINWORD.EXE",
    r"C:\Program Files (x86)\Microsoft Office\Office16\WINWORD.EXE",
    r"C:\Program Files\Microsoft Office\root\Office15\WINWORD.EXE",
)


def office_available() -> bool:
    if any(Path(p).exists() for p in OFFICE_PATHS):
        return True
    try:  # 装在非标准路径时，用注册表兜底
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WINWORD.EXE"):
            winreg.QueryValueEx("", None)
            return True
    except Exception:
        return False


def disk_free_gb() -> float:
    return round(shutil.disk_usage(DATA_DIR).free / 1024 ** 3, 1)


def disk_total_gb() -> float:
    return round(shutil.disk_usage(DATA_DIR).total / 1024 ** 3, 1)


def health() -> dict:
    from ..store import db
    from ..config import MAX_UPLOAD_MB, MAX_WORKERS
    from ..converters.office_to_pdf import find_soffice
    from . import ocr

    soffice = find_soffice()
    office = office_available()
    return {
        "version": VERSION,
        "engine": {"pymupdf": pymupdf.__doc__.split("\n")[0].strip() if pymupdf.__doc__ else "PyMuPDF"},
        "office": {"microsoft": office, "libreoffice": bool(soffice)},
        "office_ready": bool(office or soffice),
        "ocr": ocr.available(),
        "disk": {"free_gb": disk_free_gb(), "total_gb": disk_total_gb()},
        "workers": MAX_WORKERS,
        "max_upload_mb": MAX_UPLOAD_MB,
        "jobs": db.stats(),
    }

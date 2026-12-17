"""加密 / 解密。加密用 AES-256，可关掉打印与复制权限。"""

import pymupdf

from ..base import ConvertError
from ._utils import out_name, single


def encrypt(ctx) -> list[dict]:
    single(ctx.inputs, "加密")
    src = ctx.inputs[0]
    password = (ctx.options.get("password") or "").strip()
    if len(password) < 4:
        raise ConvertError("密码至少 4 位")

    allow_print = str(ctx.options.get("allow_print", "yes")).lower() in ("yes", "true", "1")
    perms = 0
    if allow_print:
        perms = pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY

    doc = pymupdf.open(str(src))
    try:
        out = out_name(ctx, "_加密", "加密文件.pdf")
        doc.save(str(out), encryption=pymupdf.PDF_ENCRYPT_AES_256,
                 owner_pw=password, user_pw=password, permissions=perms)
    finally:
        doc.close()

    ctx.progress(1.0, "完成")
    return [ctx.output(out)]


def decrypt(ctx) -> list[dict]:
    single(ctx.inputs, "解密")
    src = ctx.inputs[0]
    password = (ctx.options.get("password") or "").strip()

    doc = pymupdf.open(str(src))
    try:
        if doc.needs_pass and not doc.authenticate(password):
            raise ConvertError("密码不正确，无法解密")
        out = out_name(ctx, "_解密", "已解密.pdf")
        doc.save(str(out), encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
    finally:
        doc.close()

    ctx.progress(1.0, "完成")
    return [ctx.output(out)]

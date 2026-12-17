"""工具箱公用件：页码范围解析、单文件校验。"""

import re

from ..base import ConvertError

_SPLIT = re.compile(r"[,，;；\s]+")
_RANGE = re.compile(r"^(\d+)\s*[-~—]\s*(\d*)$")


def parse_groups(text: str, page_count: int) -> list[list[int]]:
    """把 "1-3,5,8-" 解析成分组，每组是一次输出。返回 0-based 页序。

    支持：单页 5、闭区间 1-3、开区间 8-（到末页）、混合用逗号隔开。
    """
    text = (text or "").strip()
    if not text:
        raise ConvertError("请填写页码范围，例如 1-3,5,8-10")

    groups: list[list[int]] = []
    for part in _SPLIT.split(text):
        if not part:
            continue
        match = _RANGE.match(part)
        if match:
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else page_count
            if start < 1 or end < start:
                raise ConvertError(f"页码区间不合法：{part}")
            if start > page_count:
                raise ConvertError(f"页码 {start} 超出文档范围（共 {page_count} 页）")
            end = min(end, page_count)
            groups.append(list(range(start - 1, end)))
        elif part.isdigit():
            page = int(part)
            if not 1 <= page <= page_count:
                raise ConvertError(f"页码 {page} 超出文档范围（共 {page_count} 页）")
            groups.append([page - 1])
        else:
            raise ConvertError(f"页码格式不对：{part}。示例：1-3,5,8-10")

    if not groups:
        raise ConvertError("没有解析出有效页码")
    return groups


def parse_pages(text: str, page_count: int, option: str = "ranges") -> list[int]:
    """把分组压平成一串页序，去重且保持顺序。"""
    if not (text or "").strip() and option == "all":
        return list(range(page_count))
    seen: list[int] = []
    for group in parse_groups(text, page_count):
        for page in group:
            if page not in seen:
                seen.append(page)
    return seen


def single(files: list, what: str) -> None:
    if len(files) != 1:
        raise ConvertError(f"{what}一次只能处理 1 个 PDF，当前收到 {len(files)} 个")


def out_name(ctx, suffix: str, default: str):
    """输出路径：单个输入沿用原名加后缀，批量合并用默认名。

    用户自填名字统一走 ctx.out_path 收口，避免把路径写出去。
    """
    name = ctx.options.get("output_name")
    if not name:
        name = f"{ctx.inputs[0].stem}{suffix}.pdf" if len(ctx.inputs) == 1 else default
    return ctx.out_path(name, default)

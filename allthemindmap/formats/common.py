"""格式解析公共工具。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from ..model import MapDocument


def local(tag: str) -> str:
    """去掉 XML 命名空间前缀。"""
    return tag.rsplit('}', 1)[-1].rsplit(':', 1)[-1]


def children_named(elem: ET.Element, *names: str) -> list[ET.Element]:
    wanted = {local(n).lower() for n in names}
    return [c for c in list(elem) if local(c.tag).lower() in wanted]


def descendant_named(elem: ET.Element, name: str) -> list[ET.Element]:
    wanted = local(name).lower()
    return [e for e in elem.iter() if local(e.tag).lower() == wanted]


def first_text(elem: ET.Element, *names: str) -> str:
    """从元素的属性或同名子元素中取出文本。"""
    lower = {local(n).lower() for n in names}
    for key, value in elem.attrib.items():
        if local(key).lower() in lower and value.strip():
            return value.strip()
    for child in elem.iter():
        if local(child.tag).lower() in lower:
            value = (child.text or "").strip()
            if value:
                return value
            for key, val in child.attrib.items():
                if local(key).lower() in {"value", "text", "plaintext", "name"} and val.strip():
                    return val.strip()
    return ""


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = re.sub(r"<[^>]+>", " ", value)
    value = value.replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", value).strip()


def read_bytes(path: str | Path) -> bytes:
    return Path(path).read_bytes()


def read_text(path: str | Path) -> str:
    data = read_bytes(path)
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_xml(data: str | bytes) -> ET.Element:
    if isinstance(data, bytes):
        data = data.decode("utf-8-sig", errors="replace")
    # 常见非法 XML 字符清理
    data = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", data)
    return ET.fromstring(data)


def is_zip(data: bytes) -> bool:
    return data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def new_document(root, fmt: str, path: str = "", title: str = "") -> MapDocument:
    return MapDocument(root=root, title=title or root.title or "思维导图",
                       source_format=fmt, source_path=str(path))

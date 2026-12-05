"""MindMapper .twdx（XML Map）读写。

TWDX 的官方 schema 未公开，这里采用通用主题树识别：
识别 Topic / topic / node / item 等元素，以及 Text / Caption / Name 等文本属性。
"""
from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from ..model import MindNode, MapDocument
from .common import clean_text, descendant_named, first_text, is_zip, local, new_document, parse_xml, read_bytes, read_text

TAGS = {"topic", "node", "item", "branch", "outline", "mindnode", "twtopic", "topicitem"}
TEXT_KEYS = ("plaintext", "text", "name", "caption", "label", "title", "value")


def _build(elem: ET.Element) -> MindNode:
    node = MindNode(title=first_text(elem, *TEXT_KEYS) or clean_text(elem.text) or "未命名主题",
                    id=elem.attrib.get("id", ""))
    for key, value in elem.attrib.items():
        key = local(key).lower()
        if key in ("fillcolor", "bgcolor") and value.startswith("#"):
            node.fill = value
        elif key in ("bordercolor", "linecolor") and value.startswith("#"):
            node.border = value
    kids = [c for c in list(elem) if local(c.tag).lower() in TAGS]
    if not kids:
        for child in list(elem):
            kids.extend(x for x in list(child) if local(x.tag).lower() in TAGS)
    node.children = [_build(c) for c in kids]
    return node


def parse_twdx(path: str) -> MapDocument:
    data = read_bytes(path)
    text = ""
    if is_zip(data):
        with zipfile.ZipFile(path) as zf:
            candidates = [n for n in zf.namelist() if n.lower().endswith((".xml", ".twdx"))]
            target = next((n for n in candidates if "document" in n.lower() or "map" in n.lower()),
                          candidates[0] if candidates else "")
            if target:
                text = zf.read(target).decode("utf-8-sig", errors="replace")
    else:
        text = read_text(path)
    if not text.strip():
        raise ValueError("TWDX 文件为空或使用了无法解析的容器")
    root = parse_xml(text)
    candidates = [e for e in root.iter() if local(e.tag).lower() in TAGS]
    if not candidates:
        # 某些 MindMapper 导出把标题放在 Text 元素中，按元素文本恢复
        texts = [clean_text(" ".join(e.itertext())) for e in root.iter()
                 if local(e.tag).lower() in ("text", "title", "caption")]
        texts = [t for t in texts if t]
        if not texts:
            raise ValueError("TWDX 中未找到可识别的主题树")
        node = MindNode(title="MindMapper 导图")
        node.children = [MindNode(title=t) for t in texts]
        return new_document(node, "twdx", path, node.title)
    parents = {id(c) for elem in candidates for c in list(elem) if local(c.tag).lower() in TAGS}
    top = next((e for e in candidates if id(e) not in parents), candidates[0])
    node = _build(top)
    return new_document(node, "twdx", path, node.title)


def write_twdx(doc: MapDocument, path: str) -> None:
    def build(node: MindNode, parent: ET.Element) -> None:
        attrs = {"Text": node.title, "id": node.id}
        if node.fill:
            attrs["FillColor"] = node.fill
        if node.border:
            attrs["BorderColor"] = node.border
        elem = ET.SubElement(parent, "Topic", attrs)
        for child in node.children:
            build(child, elem)

    root = ET.Element("MindMapper", {"version": "12"})
    build(doc.root, root)
    ET.indent(root, space="  ")
    Path(path).write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")
    )

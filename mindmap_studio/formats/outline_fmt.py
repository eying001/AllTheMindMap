"""OPML 与 FreeMind/Freeplane .mm 格式读写。"""
from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from pathlib import Path

from ..model import MindNode, MapDocument
from .common import clean_text, first_text, is_zip, local, new_document, parse_xml, read_bytes, read_text


# ------------------------------ OPML ------------------------------

def parse_opml(path: str) -> MapDocument:
    root = parse_xml(read_text(path))
    outlines = [e for e in root.iter() if local(e.tag).lower() == "outline"]
    if not outlines:
        raise ValueError("OPML 中没有 outline 节点")
    # 选最上层的 outline 作为根
    parents = {id(c) for o in outlines for c in list(o)}
    tops = [o for o in outlines if id(o) not in parents]
    head = next((e for e in root.iter() if local(e.tag).lower() == "title"), None)
    doc_title = clean_text(head.text) if head is not None else Path(path).stem

    def build(elem: ET.Element) -> MindNode:
        node = MindNode(
            title=first_text(elem, "text", "title", "name") or "未命名主题",
            note=first_text(elem, "_note", "note"),
            id=first_text(elem, "id") or "",
        )
        node.children = [build(c) for c in list(elem) if local(c.tag).lower() == "outline"]
        return node

    roots = [build(o) for o in tops]
    if len(roots) == 1:
        return new_document(roots[0], "opml", path, doc_title)
    root_node = MindNode(title=doc_title or Path(path).stem)
    root_node.children = roots
    return new_document(root_node, "opml", path, doc_title)


def write_opml(doc: MapDocument, path: str) -> None:
    def build(node: MindNode, parent: ET.Element) -> None:
        elem = ET.SubElement(parent, "outline", {"text": node.title})
        if node.note:
            elem.set("_note", node.note)
        for child in node.children:
            build(child, elem)

    opml = ET.Element("opml", {"version": "2.0"})
    head = ET.SubElement(opml, "head")
    ET.SubElement(head, "title").text = doc.title
    body = ET.SubElement(opml, "body")
    build(doc.root, body)
    _write_xml(opml, path)


# ------------------------------ FreeMind .mm ------------------------------

def parse_freemind(path: str) -> MapDocument:
    data = read_bytes(path)
    if is_zip(data):
        raise ValueError("该文件是 ZIP 容器（可能是新版 MindMaster .mm），不是 FreeMind XML")
    root = parse_xml(data)
    nodes = [e for e in root.iter() if local(e.tag).lower() == "node"]
    if not nodes:
        raise ValueError(".mm 文件中没有找到 node 元素")
    top = nodes[0]

    def build(elem: ET.Element, depth: int = 0) -> MindNode:
        note_elem = next((c for c in list(elem) if local(c.tag).lower() == "richcontent"), None)
        note = ""
        if note_elem is not None:
            note = clean_text(" ".join(note_elem.itertext()))
        color = first_text(elem, "color")
        node = MindNode(
            title=first_text(elem, "text") or "未命名主题",
            note=note,
            id=first_text(elem, "id") or "",
            fill=color if color.startswith("#") else "",
            text_color=color if color.startswith("#") else "",
        )
        children = [c for c in list(elem) if local(c.tag).lower() == "node"]
        node.children = [build(c, depth + 1) for c in children]
        pos = first_text(elem, "position").lower()
        if pos in ("left", "right"):
            node.side = pos
        return node

    root_node = build(top)
    return new_document(root_node, "mm", path, root_node.title)


def write_freemind(doc: MapDocument, path: str) -> None:
    def build(node: MindNode, parent: ET.Element, depth: int) -> None:
        attrs = {"TEXT": node.title, "ID": node.id}
        if node.side in ("left", "right") and depth == 1:
            attrs["POSITION"] = node.side
        elem = ET.SubElement(parent, "node", attrs)
        if node.text_color:
            ET.SubElement(elem, "font", {"COLOR": node.text_color.lstrip("#")})
        if node.border:
            ET.SubElement(elem, "edge", {"COLOR": node.border.lstrip("#")})
        if node.note:
            rich = ET.SubElement(elem, "richcontent", {"TYPE": "NODE"})
            ET.SubElement(rich, "html").text = node.note
        for child in node.children:
            build(child, elem, depth + 1)

    mm = ET.Element("map", {"version": "1.0.1"})
    build(doc.root, mm, 0)
    _write_xml(mm, path)


def _write_xml(elem: ET.Element, path: str) -> None:
    ET.indent(elem, space="  ")
    Path(path).write_bytes(
        '<?xml version="1.0" encoding="UTF-8"?>\n'.encode("utf-8") + ET.tostring(elem, encoding="utf-8")
    )

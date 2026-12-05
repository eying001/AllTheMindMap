"""MindManager 家族：.mmap / .xmmap / .mmat / .xmmat 读写。

现代 .mmap 是 ZIP + Document.xml，.xmmap/.xmmat 是同结构的 XML；
模板文件 .mmat 也可能是 ZIP。对旧版二进制 .mmap 提供文本抽取兜底。
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from ..model import MindNode, MapDocument
from .common import clean_text, descendant_named, first_text, is_zip, local, new_document, parse_xml, read_bytes, read_text

NS_AP = "http://schemas.mindjet.com/MindManager/Application/2003"
TOPIC_TAGS = {"topic", "node", "item", "branch", "outline", "mapnode", "topicitem"}
TEXT_KEYS = ("plaintext", "text", "title", "name", "caption", "label", "value")


def _topic_children(elem: ET.Element) -> list[ET.Element]:
    result = []
    for child in list(elem):
        name = local(child.tag).lower()
        if name in ("subtopics", "children", "child"):
            direct = [c for c in list(child) if local(c.tag).lower() in TOPIC_TAGS]
            result.extend(direct or descendant_named(child, "topic")[:50])
        elif name in TOPIC_TAGS:
            result.append(child)
    return result


def _build_mm_topic(elem: ET.Element) -> MindNode:
    text_elem = next((c for c in list(elem) if local(c.tag).lower() in ("text", "title", "name")), None)
    title = ""
    if text_elem is not None:
        title = text_elem.attrib.get("PlainText", "") or clean_text(" ".join(text_elem.itertext()))
    title = title or first_text(elem, *TEXT_KEYS) or "未命名主题"
    fill, border, text_color = "", "", ""
    for sub in elem.iter():
        if local(sub.tag).lower() in ("fontstyle", "topicstyle", "fill", "style", "borderstyle"):
            for key, value in sub.attrib.items():
                key = local(key).lower()
                val = value.strip()
                if not val.startswith("#"):
                    val = "#" + val if re.fullmatch(r"[0-9a-fA-F]{6}", val) else ""
                if not val:
                    continue
                if key in ("fillcolor", "bgcolor", "backgroundcolor"):
                    fill = val
                elif key in ("bordercolor", "linecolor", "strokecolor"):
                    border = val
                elif key in ("color", "foregroundcolor") and not text_color:
                    text_color = val
    note = ""
    for sub in elem.iter():
        if local(sub.tag).lower() in ("notes", "note"):
            note = clean_text(" ".join(sub.itertext()))
            break
    node = MindNode(title=title, id=elem.attrib.get("id", ""),
                    fill=fill, border=border, text_color=text_color, note=note)
    node.children = [_build_mm_topic(c) for c in _topic_children(elem)]
    return node


def _parse_mm_xml(text: str) -> MindNode | None:
    root = parse_xml(text)
    topics = descendant_named(root, "Topic")
    if topics:
        return _build_mm_topic(topics[0])
    # 通用 XML 兜底（部分 mmat/xmmat 模板使用简化结构）
    candidates = [e for e in root.iter() if local(e.tag).lower() in TOPIC_TAGS]
    if not candidates:
        return None
    parents = {id(c) for elem in candidates for c in list(elem) if local(c.tag).lower() in TOPIC_TAGS}
    top = next((e for e in candidates if id(e) not in parents), candidates[0])

    def generic(elem: ET.Element) -> MindNode:
        node = MindNode(title=first_text(elem, *TEXT_KEYS) or clean_text(elem.text) or "未命名主题",
                        id=elem.attrib.get("id", ""))
        kids = [c for c in list(elem) if local(c.tag).lower() in TOPIC_TAGS]
        if not kids:
            for c in list(elem):
                kids.extend(x for x in list(c) if local(x.tag).lower() in TOPIC_TAGS)
        node.children = [generic(c) for c in kids]
        return node

    return generic(top)


def _parse_binary_fallback(data: bytes) -> MindNode:
    """旧版二进制 mmap 没有公开格式，只能尽力抽取可读文本。"""
    strings: list[str] = []
    for chunk in data.split(b"\x00"):
        for enc in ("utf-8", "gb18030"):
            try:
                value = chunk.decode(enc)
                break
            except UnicodeDecodeError:
                value = ""
        value = clean_text(value)
        if 1 < len(value) < 200 and re.search(r"[\w\u4e00-\u9fff]", value):
            if not all(ch in "0123456789abcdefABCDEF-+.:/\\" for ch in value):
                strings.append(value)
    unique = list(dict.fromkeys(strings))[:500]
    root = MindNode(title="二进制导图（文本恢复）")
    root.children = [MindNode(title=value) for value in unique]
    return root


def parse_mindmanager(path: str) -> MapDocument:
    data = read_bytes(path)
    xml_text = ""
    if is_zip(data):
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            target = next((n for n in names if n.lower().endswith("document.xml")), None)
            if target:
                xml_text = zf.read(target).decode("utf-8-sig", errors="replace")
    else:
        head = data[:4096].lstrip()
        if head[:1] in (b"<", b"\xef"):
            xml_text = read_text(path)
    if xml_text:
        root = _parse_mm_xml(xml_text)
        if root is not None:
            return new_document(root, Path(path).suffix.lstrip(".").lower(), path, root.title)
    root = _parse_binary_fallback(data)
    if not root.children:
        raise ValueError("无法从 MindManager 文件中恢复任何主题（可能是旧版加密二进制格式）")
    return new_document(root, "mmap", path, root.title)


def mm_document_xml(doc: MapDocument) -> bytes:
    def build(node: MindNode, parent: ET.Element) -> None:
        topic = ET.SubElement(parent, f"{{{NS_AP}}}Topic", {"id": node.id})
        text = ET.SubElement(topic, f"{{{NS_AP}}}Text", {"PlainText": node.title})
        text.text = node.title
        if node.fill or node.border or node.text_color:
            style = ET.SubElement(topic, f"{{{NS_AP}}}FontStyle")
            if node.fill:
                style.set("FillColor", node.fill.lstrip("#"))
            if node.border:
                style.set("BorderColor", node.border.lstrip("#"))
            if node.text_color:
                style.set("Color", node.text_color.lstrip("#"))
        if node.note:
            ET.SubElement(topic, f"{{{NS_AP}}}Notes").text = node.note
        if node.children:
            subs = ET.SubElement(topic, f"{{{NS_AP}}}SubTopics")
            for child in node.children:
                build(child, subs)

    ET.register_namespace("ap", NS_AP)
    root = ET.Element(f"{{{NS_AP}}}Map")
    one = ET.SubElement(root, f"{{{NS_AP}}}OneTopic")
    build(doc.root, one)
    ET.indent(root, space="  ")
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")


def write_mindmanager(doc: MapDocument, path: str, zipped: bool) -> None:
    xml = mm_document_xml(doc)
    if not zipped:
        Path(path).write_bytes(xml)
        return
    content_types = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="xml" ContentType="application/xml"/></Types>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Document.xml", xml)
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("meta.xml", f'<?xml version="1.0"?><meta title="{doc.title}"/>')

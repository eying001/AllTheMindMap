"""XMind 格式读写：新版 content.json 与旧版 content.xml。"""
from __future__ import annotations

import json
import re
import uuid
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import images
from ..model import MindNode, MapDocument
from .common import clean_text, local, new_document, parse_xml, read_bytes


def _style_color(style: dict | None, *keys: str) -> str:
    if not isinstance(style, dict):
        return ""
    for key in keys:
        value = style.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    # 兼容带命名空间前缀的键
    for key, value in style.items():
        if any(local(key).lower() == k.lower() for k in keys) and isinstance(value, str):
            return value.strip()
    return ""


def _topic_from_json(data: dict, zf: zipfile.ZipFile | None = None) -> MindNode:
    style = data.get("style") if isinstance(data.get("style"), dict) else {}
    fill = _style_color(style, "svg:fill", "fill", "background-color", "fo:background-color")
    border = _style_color(style, "svg:stroke-color", "stroke-color", "border-color", "line-color")
    text_color = _style_color(style, "fo:color", "color")
    note = ""
    notes = data.get("notes")
    if isinstance(notes, dict):
        plain = notes.get("plain", {})
        if isinstance(plain, dict):
            note = clean_text(plain.get("content", ""))
    node = MindNode(
        title=clean_text(data.get("title", "")) or "未命名主题",
        id=str(data.get("id") or ""),
        fill=fill,
        border=border,
        text_color=text_color,
        note=note,
    )
    raw_image = data.get("image")
    image_src = ""
    if isinstance(raw_image, str):
        image_src = raw_image
    elif isinstance(raw_image, dict):
        image_src = str(raw_image.get("src") or "")
    if image_src and zf is not None:
        loaded = _read_xmind_image(zf, image_src)
        if loaded:
            node.image = loaded
    children = data.get("children")
    attached: list = []
    if isinstance(children, list):
        attached = children
    elif isinstance(children, dict):
        attached = children.get("attached", []) or []
        detached = children.get("detached", []) or []
        attached = list(attached) + list(detached)
    node.children = [_topic_from_json(c, zf) for c in attached if isinstance(c, dict)]
    return node


def _topic_from_xml(elem: ET.Element, zf: zipfile.ZipFile | None = None) -> MindNode:
    title = ""
    for child in list(elem):
        if local(child.tag).lower() == "title":
            title = clean_text(" ".join(child.itertext()))
            break
    style_color = ""
    for child in list(elem):
        if local(child.tag).lower() == "style":
            for sub in list(child):
                if local(sub.tag).lower() in ("fill", "stroke-color"):
                    style_color = (sub.attrib.get("color") or sub.text or "").strip()
                    break
    node = MindNode(title=title or "未命名主题", id=elem.attrib.get("id", ""), fill=style_color)
    if zf is not None:
        for child in elem.iter():
            if local(child.tag).lower() not in ("img", "image"):
                continue
            image_src = ""
            for key, value in child.attrib.items():
                if local(key).lower() == "src":
                    image_src = value
                    break
            if image_src:
                loaded = _read_xmind_image(zf, image_src)
                if loaded:
                    node.image = loaded
                    break
    for child in list(elem):
        if local(child.tag).lower() == "children":
            topics = [c for c in child.iter() if local(c.tag).lower() == "topic"]
            node.children = [_topic_from_xml(t, zf) for t in topics]
            break
    return node


def _read_xmind_image(zf: zipfile.ZipFile, src: str) -> dict | None:
    """从 xap:resources/... 或 xap:attachments/... 读取图片资源。"""
    name = str(src or "").strip()
    if not name or name.startswith(("http://", "https://", "file:")):
        return None
    if name.startswith("xap:"):
        name = name[4:]
    name = name.lstrip("/")
    names = set(zf.namelist())
    candidates = [name]
    if not name.startswith(("resources/", "attachments/")):
        candidates.extend((f"resources/{name}", f"attachments/{name}"))
    for candidate in candidates:
        if candidate in names:
            try:
                return images.from_bytes(zf.read(candidate), Path(candidate).name)
            except (ValueError, KeyError):
                return None
    return None


def parse_xmind(path: str) -> MapDocument:
    data = read_bytes(path)
    if not zipfile.is_zipfile(path):
        raise ValueError("XMind 文件不是有效的 ZIP 容器")
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        sheets: list[MindNode] = []
        if "content.json" in names:
            content = json.loads(zf.read("content.json").decode("utf-8-sig"))
            if isinstance(content, dict):
                content = [content]
            for sheet in content:
                root_topic = sheet.get("rootTopic") if isinstance(sheet, dict) else None
                if root_topic:
                    node = _topic_from_json(root_topic, zf)
                    sheet_title = sheet.get("title", "")
                    if sheet_title and len(content) > 1:
                        node.title = f"{sheet_title} · {node.title}"
                    sheets.append(node)
        if not sheets and "content.xml" in names:
            root = parse_xml(zf.read("content.xml"))
            for sheet in [e for e in root.iter() if local(e.tag).lower() == "sheet"]:
                for topic in list(sheet):
                    if local(topic.tag).lower() == "topic":
                        sheets.append(_topic_from_xml(topic, zf))
                        break
        if not sheets:
            raise ValueError("XMind 文件中未找到 content.json / content.xml 主题树")
    if len(sheets) == 1:
        root = sheets[0]
        return new_document(root, "xmind", path, root.title)
    root = MindNode(title=Path(path).stem)
    root.children = sheets
    return new_document(root, "xmind", path, Path(path).stem)


def _json_topic(node: MindNode, resources: dict[str, bytes] | None = None) -> dict:
    topic = {
        "id": node.id or uuid.uuid4().hex,
        "class": "topic",
        "title": node.title,
    }
    if node.image and resources is not None:
        try:
            data = images.to_bytes(node.image)
        except ValueError:
            data = b""
        if data:
            name = images.resource_name(node.image, set(resources))
            resources[name] = data
            topic["image"] = {"src": f"xap:resources/{name}"}
    if node.children:
        topic["children"] = {"attached": [_json_topic(c, resources) for c in node.children]}
    style = {}
    if node.fill:
        style["fill"] = node.fill
    if node.border:
        style["svg:stroke-color"] = node.border
    if node.text_color:
        style["fo:color"] = node.text_color
    if style:
        topic["style"] = style
    if node.note:
        topic["notes"] = {"plain": {"content": node.note}}
    return topic


def write_xmind(doc: MapDocument, path: str) -> None:
    resources: dict[str, bytes] = {}
    sheet = {
        "id": uuid.uuid4().hex,
        "class": "sheet",
        "title": doc.title,
        "rootTopic": _json_topic(doc.root, resources),
    }
    content = json.dumps([sheet], ensure_ascii=False, indent=2).encode("utf-8")
    metadata = json.dumps({
        "creator": {"name": "AllTheMindMap", "version": "1.0"},
        "dataStructureVersion": "2",
        "layoutEngineVersion": "2",
    }, ensure_ascii=False).encode("utf-8")
    entries = {
        "content.json": {},
        "metadata.json": {},
        "manifest.json": {},
    }
    for name in resources:
        entries[f"resources/{name}"] = {}
    manifest = json.dumps({"file-entries": entries}, ensure_ascii=False).encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.json", content)
        zf.writestr("metadata.json", metadata)
        zf.writestr("manifest.json", manifest)
        for name, data in resources.items():
            zf.writestr(f"resources/{name}", data)

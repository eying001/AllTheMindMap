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

_LAYOUT_CLASS = {
    "mindmap": "org.xmind.ui.map.unbalanced",
    "logic-right": "org.xmind.ui.logic.right",
    "logic-left": "org.xmind.ui.logic.left",
    "org-chart": "org.xmind.ui.org-chart.down",
    "fishbone": "org.xmind.ui.fishbone.leftHeaded",
    "timeline": "org.xmind.ui.timeline.horizontal",
    "bubble": "org.xmind.ui.map.unbalanced",
    "brace": "org.xmind.ui.logic.right",
    "matrix": "org.xmind.ui.matrix",
}


def _json_safe(value):
    try:
        json.dumps(value, ensure_ascii=False)
        return value
    except (TypeError, ValueError):
        return str(value)


def _resolved_layout(doc: MapDocument):
    """按当前布局和主题计算节点最终样式；失败时返回空表。"""
    try:
        from ..layout_types import layout_document
        from ..plugins import plugin_manager

        result = layout_document(doc)
        plugin_manager.apply_themes(doc, result)
        return result.by_id
    except Exception:  # noqa: BLE001 - 导出不能因主题失败而中断
        return {}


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
    style_font = _style_color(style, "fo:font-family", "font-family")
    if style_font:
        node.font_family = style_font
    try:
        style_size = float(style.get("fo:font-size") or style.get("font-size") or 0)
    except (TypeError, ValueError):
        style_size = 0.0
    if style_size > 0:
        node.font_size = style_size
    shape = str(style.get("shape") or "")
    custom = data.get("allthemindmap")
    if isinstance(custom, dict):
        node.shape = str(custom.get("shape") or shape or "")
        params = custom.get("shape_params")
        if isinstance(params, dict):
            node.shape_params = dict(params)
        try:
            if custom.get("offset_x") is not None:
                node.offset_x = float(custom["offset_x"])
            if custom.get("offset_y") is not None:
                node.offset_y = float(custom["offset_y"])
        except (TypeError, ValueError):
            pass
        if custom.get("font_family"):
            node.font_family = str(custom["font_family"])
        try:
            if custom.get("font_size") is not None:
                node.font_size = float(custom["font_size"])
        except (TypeError, ValueError):
            pass
        if custom.get("side"):
            node.side = str(custom["side"])
        try:
            if custom.get("branch_length") is not None:
                node.branch_length = float(custom["branch_length"])
        except (TypeError, ValueError):
            pass
        if isinstance(custom.get("annotations"), dict):
            node.annotations = {str(k): str(v) for k, v in custom["annotations"].items()}
    elif shape:
        node.shape = shape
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
        custom_meta: dict = {}
        if "content.json" in names:
            content = json.loads(zf.read("content.json").decode("utf-8-sig"))
            if isinstance(content, dict):
                content = [content]
            for sheet in content:
                root_topic = sheet.get("rootTopic") if isinstance(sheet, dict) else None
                if isinstance(sheet, dict):
                    candidate = sheet.get("allthemindmap")
                    if isinstance(candidate, dict) and not custom_meta:
                        custom_meta = candidate
                if root_topic:
                    node = _topic_from_json(root_topic, zf)
                    sheet_title = sheet.get("title", "")
                    if sheet_title and len(content) > 1:
                        node.title = f"{sheet_title} · {node.title}"
                    sheets.append(node)
        if "metadata.json" in names and not custom_meta:
            try:
                metadata = json.loads(zf.read("metadata.json").decode("utf-8-sig"))
                candidate = metadata.get("allthemindmap") if isinstance(metadata, dict) else None
                if isinstance(candidate, dict):
                    custom_meta = candidate
            except (ValueError, KeyError):
                custom_meta = {}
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
        document = new_document(root, "xmind", path, root.title)
    else:
        root = MindNode(title=Path(path).stem)
        root.children = sheets
        document = new_document(root, "xmind", path, Path(path).stem)
    if isinstance(custom_meta, dict):
        meta = custom_meta.get("meta")
        if isinstance(meta, dict):
            document.meta.update(meta)
        if custom_meta.get("layout_type"):
            document.meta["layout_type"] = str(custom_meta["layout_type"])
    return document


def _json_topic(node: MindNode, resources: dict[str, bytes] | None = None,
                laid=None, laid_map: dict | None = None) -> dict:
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
    style = {}
    style_obj = getattr(laid, "style", None)
    fill = node.fill or (getattr(style_obj, "fill", "") or "") if style_obj else node.fill
    border = node.border or (getattr(style_obj, "border", "") or "") if style_obj else node.border
    text_color = node.text_color or (getattr(style_obj, "text_color", "") or "") if style_obj else node.text_color
    if fill:
        style["fill"] = fill
    if border:
        style["svg:stroke-color"] = border
    if text_color:
        style["fo:color"] = text_color
    font_family = node.font_family or (getattr(style_obj, "font_family", "") or "") if style_obj else node.font_family
    font_size = node.font_size or (getattr(style_obj, "font_size", None) if style_obj else None)
    if font_family:
        style["fo:font-family"] = font_family
    if font_size:
        style["fo:font-size"] = font_size
    shape = str(node.shape or (getattr(style_obj, "shape", "") if style_obj else "") or "")
    if shape:
        style["shape"] = shape
    if style:
        topic["style"] = style

    custom = {}
    if shape:
        custom["shape"] = shape
    params = dict(node.shape_params or {})
    for key in ("width", "height", "radius", "side", "outer_radius",
                "inner_radius", "inner_ratio", "rotation", "sides",
                "star_points", "pen_points", "smooth", "direction"):
        value = getattr(style_obj, key, None) if style_obj else None
        if value not in (None, "", []) and key not in params:
            params[key] = value
    if params:
        custom["shape_params"] = _json_safe(params)
    if node.offset_x is not None:
        custom["offset_x"] = node.offset_x
    if node.offset_y is not None:
        custom["offset_y"] = node.offset_y
    if node.side:
        custom["side"] = node.side
    if node.branch_length is not None:
        custom["branch_length"] = node.branch_length
    if node.annotations:
        custom["annotations"] = dict(node.annotations)
    if font_family:
        custom["font_family"] = font_family
    if font_size:
        custom["font_size"] = font_size
    if custom:
        topic["allthemindmap"] = _json_safe(custom)
    if node.children:
        topic["children"] = {"attached": [
            _json_topic(c, resources, laid_map.get(c.id) if laid_map else None, laid_map)
            for c in node.children
        ]}
    if node.note:
        topic["notes"] = {"plain": {"content": node.note}}
    return topic


def write_xmind(doc: MapDocument, path: str) -> None:
    resources: dict[str, bytes] = {}
    laid_map = _resolved_layout(doc)
    layout_type = str(doc.meta.get("layout_type") or "mindmap")
    custom_meta = {
        "layout_type": layout_type,
        "meta": _json_safe(dict(doc.meta or {})),
    }
    sheet = {
        "id": uuid.uuid4().hex,
        "class": "sheet",
        "title": doc.title,
        "structureClass": _LAYOUT_CLASS.get(layout_type, _LAYOUT_CLASS["mindmap"]),
        "rootTopic": _json_topic(doc.root, resources, laid_map.get(doc.root.id), laid_map),
        "allthemindmap": custom_meta,
    }
    content = json.dumps([sheet], ensure_ascii=False, indent=2).encode("utf-8")
    metadata = json.dumps({
        "creator": {"name": "AllTheMindMap", "version": "1.0"},
        "dataStructureVersion": "2",
        "layoutEngineVersion": "2",
        "allthemindmap": custom_meta,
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

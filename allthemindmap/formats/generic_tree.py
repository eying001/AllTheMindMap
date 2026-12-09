"""实验性通用思维导图导入：mmas/emmx/emmo/mindnode/gmind/pos/km。

这些专有格式没有统一公开 schema，因此采用多路识别：
ZIP 内 JSON/XML/plist、纯 JSON、纯 XML、缩进文本逐层降级。
解析结果会保留原始文件格式，不支持写回。
"""
from __future__ import annotations

import json
import plistlib
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ..model import MindNode
from .common import clean_text, is_zip, local, new_document, parse_xml, read_bytes, read_text

GENERIC_EXTENSIONS = {
    "mmas": "MindMaster / 亿图脑图（实验性）",
    "emmx": "Edraw MindMaster（实验性）",
    "emmo": "Edraw MindMaster 模板（实验性）",
    "mindnode": "MindNode（实验性）",
    "gmind": "GitMind（实验性）",
    "pos": "POS 思维导图（实验性）",
    "km": "KityMinder（实验性）",
}
_TITLE_KEYS = ("title", "text", "name", "label", "caption", "plaintext", "topic")
_CHILD_KEYS = ("children", "attached", "nodes", "topics", "branches", "items", "subtopics")
_SKIP_KEYS = {"id", "class", "type", "style", "metadata", "version", "image", "notes"}


def _title_of(value: Any) -> str:
    if isinstance(value, dict):
        for key in _TITLE_KEYS:
            raw = value.get(key)
            if isinstance(raw, str) and raw.strip():
                return clean_text(raw)
        data = value.get("data")
        if isinstance(data, dict):
            for key in _TITLE_KEYS:
                raw = data.get(key)
                if isinstance(raw, str) and raw.strip():
                    return clean_text(raw)
    return ""


def _children_of(value: Any) -> list[Any]:
    if not isinstance(value, dict):
        return []
    for key in _CHILD_KEYS:
        raw = value.get(key)
        if isinstance(raw, list):
            return raw
        if isinstance(raw, dict):
            nested = raw.get("attached") or raw.get("children") or []
            if isinstance(nested, list):
                return nested
    return []


def _looks_like_tree(value: Any) -> bool:
    return isinstance(value, dict) and bool(_title_of(value) or _children_of(value))


def _find_tree(value: Any, depth: int = 0) -> dict | None:
    if depth > 8:
        return None
    if _looks_like_tree(value):
        return value
    if isinstance(value, dict):
        for key in ("root", "rootTopic", "document", "map", "mindmap", "data", "content", "sheet"):
            if key in value:
                found = _find_tree(value[key], depth + 1)
                if found:
                    return found
        for child in value.values():
            if isinstance(child, (dict, list)):
                found = _find_tree(child, depth + 1)
                if found:
                    return found
    elif isinstance(value, list):
        for item in value[:30]:
            found = _find_tree(item, depth + 1)
            if found:
                return found
    return None


def _node_from_obj(value: dict, depth: int = 0) -> MindNode:
    title = _title_of(value) or "未命名主题"
    node = MindNode(title=title)
    data = value.get("data")
    if isinstance(data, dict):
        for key in ("id", "text", "title"):
            if key in data and key not in value:
                value = {**value, key: data[key]}
    if isinstance(value.get("id"), str):
        node.id = value["id"]
    if isinstance(value.get("notes"), str):
        node.note = clean_text(value["notes"])
    if depth < 20:
        node.children = [
            _node_from_obj(child, depth + 1)
            for child in _children_of(value)
            if isinstance(child, dict)
        ]
    return node


def _xml_node(elem: ET.Element, depth: int = 0) -> MindNode:
    text = ""
    for key, value in elem.attrib.items():
        if local(key).lower() in _TITLE_KEYS and value.strip():
            text = value.strip()
            break
    if not text:
        for child in list(elem):
            if local(child.tag).lower() in _TITLE_KEYS:
                text = clean_text(" ".join(child.itertext()))
                if text:
                    break
    node = MindNode(title=text or "未命名主题", id=elem.attrib.get("id", ""))
    if depth < 20:
        node.children = [_xml_node(child, depth + 1) for child in list(elem)
                         if local(child.tag).lower() in
                         {"topic", "node", "item", "branch", "mindnode", "child", "subtopic"}]
    return node


def _from_json(value: Any) -> MindNode | None:
    tree = _find_tree(value)
    if tree is None:
        return None
    node = _node_from_obj(tree)
    return node if node.children or node.title != "未命名主题" else None


def _from_xml(data: bytes) -> MindNode | None:
    try:
        root = parse_xml(data)
    except Exception:  # noqa: BLE001
        return None
    candidates = [elem for elem in root.iter()
                  if local(elem.tag).lower() in
                  {"topic", "node", "item", "branch", "mindnode", "subtopic"}]
    if candidates:
        parents = {id(child) for elem in candidates for child in list(elem)
                   if local(child.tag).lower() in
                   {"topic", "node", "item", "branch", "mindnode", "subtopic"}}
        top = next((elem for elem in candidates if id(elem) not in parents), candidates[0])
        node = _xml_node(top)
        if node.children or node.title != "未命名主题":
            return node
    texts = [clean_text(" ".join(elem.itertext())) for elem in root.iter()
             if local(elem.tag).lower() in ("title", "text", "name", "caption")]
    texts = [text for text in texts if text]
    if texts:
        node = MindNode(title=Path("mindmap").stem)
        node.children = [MindNode(title=text) for text in texts]
        return node
    return None


def _from_plain(text: str) -> MindNode | None:
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    root = MindNode(title="思维导图")
    stack: list[tuple[int, MindNode]] = [(-1, root)]
    for line in lines[:2000]:
        indent = len(line) - len(line.lstrip(" \t"))
        title = line.strip().lstrip("-*+ \t").strip()
        if not title:
            continue
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        child = MindNode(title=title)
        parent.children.append(child)
        stack.append((indent, child))
    return root if root.children else None


def read_generic(path: str, extension: str) -> Any:
    data = read_bytes(path)
    candidates: list[Any] = []
    if is_zip(data):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            preferred = [name for name in names if name.lower().endswith((".json", ".xml", ".plist"))]
            for name in preferred[:30]:
                raw = archive.read(name)
                if name.lower().endswith(".json"):
                    try:
                        candidates.append(_from_json(json.loads(raw.decode("utf-8-sig", errors="replace"))))
                    except (ValueError, TypeError):
                        pass
                elif name.lower().endswith(".plist"):
                    try:
                        candidates.append(_from_json(plistlib.loads(raw)))
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    candidates.append(_from_xml(raw))
    else:
        text = read_text(path)
        try:
            candidates.append(_from_json(json.loads(text)))
        except (ValueError, TypeError):
            pass
        candidates.append(_from_xml(data))
        candidates.append(_from_plain(text))
    for node in candidates:
        if node is not None:
            return new_document(node, extension, path, node.title)
    raise ValueError(f"{extension.upper()} 中未找到可识别的思维导图主题树")

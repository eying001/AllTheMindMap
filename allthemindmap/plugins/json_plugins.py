"""JSON 声明式插件解析引擎。

插件作者只写 JSON；本模块把 JSON 配置转换为宿主内部的格式/主题插件对象。
支持两类插件：``type: "format"`` 与 ``type: "theme"``。
"""
from __future__ import annotations

import codecs
import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Callable

from ..model import MapDocument, MindNode
from .api import (
    API_VERSION, AIPlugin, EdgeStyle, EditorPlugin, FormatPlugin, ImagePlugin,
    NodeStyle, PhyloPlugin, ThemePlugin, WorkflowPlugin,
)


class JsonPluginError(ValueError):
    """插件格式不合法。"""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _enc(cfg: dict) -> str:
    encoding = str(cfg.get("encoding") or "utf-8-sig")
    return "utf-8-sig" if encoding.lower() == "auto" else encoding


def _read_text(path: str, cfg: dict) -> str:
    """读取文本；encoding=auto 时依次尝试 UTF-8/GB18030/UTF-16。"""
    encoding = str(cfg.get("encoding") or "utf-8-sig")
    if encoding.lower() != "auto":
        return Path(path).read_text(encoding=encoding)
    data = Path(path).read_bytes()
    candidates: list[str] = []
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        candidates.append("utf-16")
    candidates.extend(("utf-8-sig", "gb18030"))
    for candidate in candidates:
        try:
            return data.decode(candidate)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _detect_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:20])
    candidates = [",", ";", "\t", "|"]
    counts = {item: sample.count(item) for item in candidates}
    best = max(candidates, key=lambda item: counts[item])
    return best if counts[best] > 0 else ","


def _csv_rows(path: str, cfg: dict) -> tuple[list[list[str]], str]:
    text = _read_text(path, cfg).replace("\r\n", "\n").replace("\r", "\n")
    separator = ""
    if text.splitlines():
        first = text.splitlines()[0].strip()
        if first.lower().startswith("sep=") and len(first) >= 5:
            separator = first[4:5]
            text = "\n".join(text.splitlines()[1:])
    delimiter = str(cfg.get("delimiter") or ",")
    if delimiter.lower() == "auto":
        delimiter = separator or _detect_delimiter(text)
    elif separator:
        delimiter = separator
    return list(csv.reader(io.StringIO(text), delimiter=delimiter)), delimiter


def _indent_level(text: str, indent: str, indent_size: int) -> int:
    indent = indent or ""
    if indent:
        level = 0
        while text.startswith(indent):
            level += 1
            text = text[len(indent):]
        return level
    size = max(1, int(indent_size or 2))
    leading = len(text) - len(text.lstrip(" \t"))
    return leading // size


def _tree_from_records(records: list[tuple[int, str]], fallback: str) -> MapDocument:
    if not records:
        raise JsonPluginError("插件没有解析出任何主题")
    root_depth = records[0][0]
    root = MindNode(title=records[0][1] or fallback)
    stack: list[tuple[int, MindNode]] = [(root_depth, root)]
    for depth, title in records[1:]:
        while len(stack) > 1 and stack[-1][0] >= depth:
            stack.pop()
        node = MindNode(title=title or "未命名主题")
        stack[-1][1].children.append(node)
        stack.append((depth, node))
    return MapDocument(root=root, title=root.title)


# --------------------------------------------------------------------------
# 读取器
# --------------------------------------------------------------------------

def _csv_reader(cfg: dict) -> Callable[[str], MapDocument]:
    header_cfg = cfg.get("header", True)
    auto_header = str(header_cfg).lower() == "auto"
    header = header_cfg is True or str(header_cfg).lower() in ("true", "1", "yes")
    depth_col = int(cfg.get("depth_column", 0))
    title_col = int(cfg.get("title_column", 1))
    indent = str(cfg.get("indent") or "")
    indent_size = int(cfg.get("indent_size") or 2)

    def looks_like_header(row: list[str]) -> bool:
        if not row:
            return False
        cell = row[depth_col].strip() if len(row) > depth_col else ""
        return bool(cell) and not re.fullmatch(r"[+-]?\d+", cell)

    def read(path: str) -> MapDocument:
        rows, _delimiter = _csv_rows(path, cfg)
        if auto_header:
            if rows and looks_like_header(rows[0]):
                rows = rows[1:]
        elif header and rows:
            rows = rows[1:]
        records: list[tuple[int, str]] = []
        for row in rows:
            if not row or not any(cell.strip() for cell in row):
                continue
            if len(row) <= max(depth_col, title_col):
                depth = _indent_level(row[0], indent, indent_size)
                title = row[0].strip()
            else:
                raw = row[depth_col].strip()
                depth = int(raw) if re.fullmatch(r"[+-]?\d+", raw) else _indent_level(raw, indent, indent_size)
                title = row[title_col].strip()
            records.append((depth, title))
        return _tree_from_records(records, Path(path).stem)

    return read


def _lines_reader(cfg: dict) -> Callable[[str], MapDocument]:
    indent = str(cfg.get("indent") or "")
    indent_size = int(cfg.get("indent_size") or 2)
    patterns = [str(p) for p in cfg.get("skip_regex", [])]

    def read(path: str) -> MapDocument:
        records: list[tuple[int, str]] = []
        for line in Path(path).read_text(encoding=_enc(cfg)).splitlines():
            if not line.strip():
                continue
            if any(re.search(p, line) for p in patterns):
                continue
            records.append((_indent_level(line, indent, indent_size), line.strip()))
        return _tree_from_records(records, Path(path).stem)

    return read


def _json_reader(cfg: dict) -> Callable[[str], MapDocument]:
    title_key = str(cfg.get("title_key") or "title")
    children_key = str(cfg.get("children_key") or "children")
    id_key = str(cfg.get("id_key") or "")
    note_key = str(cfg.get("note_key") or "")
    root_path = cfg.get("root_path") or []

    def read(path: str) -> MapDocument:
        data: Any = json.loads(Path(path).read_text(encoding=_enc(cfg)))
        for key in root_path:
            data = data[int(key)] if isinstance(data, list) else data[key]

        def build(item: Any) -> MindNode:
            if isinstance(item, str):
                return MindNode(title=item)
            title = str(item.get(title_key, "未命名主题"))
            node = MindNode(
                title=title,
                id=str(item.get(id_key, "")) if id_key else None,
                note=str(item.get(note_key, "")) if note_key else "",
            )
            children = item.get(children_key, []) or []
            if isinstance(children, dict):
                children = list(children.values())
            node.children = [build(child) for child in children]
            return node

        root = build(data)
        return MapDocument(root=root, title=root.title)

    return read


def _xml_children(element: ET.Element, node_tag: str, containers: set[str]) -> list[ET.Element]:
    result: list[ET.Element] = []
    for child in list(element):
        tag = _local(child.tag)
        if tag == node_tag:
            result.append(child)
        elif tag in containers:
            result.extend(_xml_children(child, node_tag, containers))
    return result


def _xml_title(element: ET.Element, cfg: dict) -> str:
    attribute = cfg.get("title_attribute")
    if attribute and attribute in element.attrib:
        return element.attrib[attribute]
    tag = cfg.get("title_element")
    if tag:
        for sub in element.iter():
            if _local(sub.tag) == tag and (sub.text or "").strip():
                return sub.text.strip()
    return (element.text or "").strip()


def _xml_reader(cfg: dict) -> Callable[[str], MapDocument]:
    node_tag = str(cfg.get("node_tag") or "node")
    containers = {str(t) for t in cfg.get("children_container_tags", ["children", "topics"])}
    root_path = [str(t) for t in cfg.get("root_path", [])]

    def read(path: str) -> MapDocument:
        tree = ET.parse(path)
        element = tree.getroot()
        for tag in root_path:
            match = next((c for c in element if _local(c.tag) == tag), None)
            if match is None:
                raise JsonPluginError(f"XML 中找不到节点 <{tag}>")
            element = match
        if _local(element.tag) == node_tag:
            first = element
        else:
            candidates = _xml_children(element, node_tag, containers)
            if not candidates:
                raise JsonPluginError(f"XML 中找不到节点 <{node_tag}>")
            if len(candidates) == 1:
                first = candidates[0]
            else:
                root = MindNode(title=Path(path).stem)
                root.children = [_build_xml_node(node, cfg, node_tag, containers)
                                 for node in candidates]
                return MapDocument(root=root, title=root.title)
        return MapDocument(root=_build_xml_node(first, cfg, node_tag, containers),
                           title=Path(path).stem)

    return read


def _build_xml_node(element: ET.Element, cfg: dict, node_tag: str,
                    containers: set[str]) -> MindNode:
    node = MindNode(title=_xml_title(element, cfg) or "未命名主题")
    for child in _xml_children(element, node_tag, containers):
        node.children.append(_build_xml_node(child, cfg, node_tag, containers))
    return node


def _newick_reader(cfg: dict) -> Callable[[str], MapDocument]:
    def read(path: str) -> MapDocument:
        # 仅在使用 Newick 插件时加载进化树实现，未安装插件时不引入该模块
        from .phylo import parse_newick

        return parse_newick(path, cfg)
    return read


READERS: dict[str, Callable[[dict], Callable[[str], MapDocument]]] = {
    "csv": _csv_reader,
    "lines": _lines_reader,
    "json": _json_reader,
    "xml": _xml_reader,
    "newick": _newick_reader,
    "nwk": _newick_reader,
}


# --------------------------------------------------------------------------
# 写出器
# --------------------------------------------------------------------------

def _csv_writer(cfg: dict) -> Callable[[MapDocument, str], None]:
    delimiter_cfg = str(cfg.get("delimiter") or ",")
    delimiter = "," if delimiter_cfg.lower() == "auto" else delimiter_cfg
    header_cfg = cfg.get("header", True)
    header = header_cfg not in (False, 0, "false", "0", "no")
    header_row = cfg.get("header_row") or ["depth", "title"]
    depth_col = int(cfg.get("depth_column", 0))
    title_col = int(cfg.get("title_column", 1))

    def write(doc: MapDocument, path: str) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows: list[list[str]] = []
        if header:
            rows.append([str(v) for v in header_row])
        columns = max(depth_col, title_col)

        def walk(node: MindNode, depth: int) -> None:
            row = [""] * (columns + 1)
            row[depth_col] = str(depth)
            row[title_col] = node.title
            rows.append(row)
            for child in node.children:
                walk(child, depth + 1)

        walk(doc.root, 0)
        with target.open("w", encoding=_enc(cfg), newline="") as fh:
            csv.writer(fh, delimiter=delimiter).writerows(rows)

    return write


def _lines_writer(cfg: dict) -> Callable[[MapDocument, str], None]:
    indent = str(cfg.get("indent") or "  ")

    def write(doc: MapDocument, path: str) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []

        def walk(node: MindNode, depth: int) -> None:
            lines.append(indent * depth + node.title)
            for child in node.children:
                walk(child, depth + 1)

        walk(doc.root, 0)
        target.write_text("\n".join(lines) + "\n", encoding=_enc(cfg))

    return write


def _json_writer(cfg: dict) -> Callable[[MapDocument, str], None]:
    title_key = str(cfg.get("title_key") or "title")
    children_key = str(cfg.get("children_key") or "children")
    id_key = str(cfg.get("id_key") or "")
    note_key = str(cfg.get("note_key") or "")
    root_path = [str(k) for k in cfg.get("root_path", [])]
    ensure_ascii = not bool(cfg.get("ensure_ascii", False))

    def write(doc: MapDocument, path: str) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)

        def pack(node: MindNode) -> dict:
            obj: dict[str, Any] = {title_key: node.title}
            if id_key:
                obj[id_key] = node.id
            if note_key and node.note:
                obj[note_key] = node.note
            if node.children:
                obj[children_key] = [pack(child) for child in node.children]
            return obj

        payload: Any = pack(doc.root)
        for key in reversed(root_path):
            payload = {key: payload}
        target.write_text(
            json.dumps(payload, ensure_ascii=ensure_ascii, indent=2), encoding=_enc(cfg)
        )

    return write


def _xml_writer(cfg: dict) -> Callable[[MapDocument, str], None]:
    root_tag = str(cfg.get("root_tag") or "map")
    node_tag = str(cfg.get("node_tag") or "node")
    title_attribute = str(cfg.get("title_attribute") or "text")

    def write(doc: MapDocument, path: str) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        root = ET.Element(root_tag)

        def add(parent: ET.Element, node: MindNode, depth: int) -> None:
            element = ET.SubElement(parent, node_tag)
            if title_attribute:
                element.set(title_attribute, node.title)
            else:
                element.text = node.title
            for child in node.children:
                add(element, child, depth + 1)

        add(root, doc.root, 0)
        ET.indent(root, space="  ")
        ET.ElementTree(root).write(path, encoding=_enc(cfg), xml_declaration=True)

    return write


WRITERS: dict[str, Callable[[dict], Callable[[MapDocument, str], None]]] = {
    "csv": _csv_writer,
    "lines": _lines_writer,
    "json": _json_writer,
    "xml": _xml_writer,
}


def _make_sniff(cfg: dict) -> Callable[[str, bytes], bool] | None:
    contains = [str(v) for v in cfg.get("contains", [])]
    prefixes = [str(v) for v in cfg.get("prefix", [])]
    patterns = [str(v) for v in cfg.get("regex", [])]
    encoding = _enc(cfg)
    if not (contains or prefixes or patterns):
        return None

    def sniff(path: str, data: bytes) -> bool:
        text = data[:4096].decode(encoding, errors="replace")
        if any(value in text for value in contains):
            return True
        if any(text.lstrip().startswith(value) for value in prefixes):
            return True
        return any(re.search(pattern, text) for pattern in patterns)

    return sniff


# --------------------------------------------------------------------------
# 主题插件
# --------------------------------------------------------------------------

def _matches(when: dict, item: Any) -> bool:
    if not when:
        return True
    if "depth" in when and item.depth != int(when["depth"]):
        return False
    if "min_depth" in when and item.depth < int(when["min_depth"]):
        return False
    if "max_depth" in when and item.depth > int(when["max_depth"]):
        return False
    if "id" in when and item.node.id != str(when["id"]):
        return False
    if "title" in when and item.node.title != str(when["title"]):
        return False
    if "is_leaf" in when and bool(item.node.children) == bool(when["is_leaf"]):
        return False
    title = item.node.title
    if when.get("title_contains") and not any(
        str(value) in title for value in when["title_contains"]
    ):
        return False
    if when.get("title_not_contains") and any(
        str(value) in title for value in when["title_not_contains"]
    ):
        return False
    if when.get("title_regex") and not re.search(str(when["title_regex"]), title):
        return False
    note = item.node.note
    if when.get("note_contains") and not any(
        str(value) in note for value in when["note_contains"]
    ):
        return False
    if when.get("note_regex") and not re.search(str(when["note_regex"]), note):
        return False
    branch = item.node.branch_length
    if "branch_min" in when and (branch is None or branch < float(when["branch_min"])):
        return False
    if "branch_max" in when and (branch is None or branch > float(when["branch_max"])):
        return False
    annotation = when.get("annotation") or {}
    if isinstance(annotation, dict):
        for key, value in annotation.items():
            if item.node.annotations.get(str(key)) != str(value):
                return False
    annotation_key = str(when.get("annotation_key") or "")
    if annotation_key:
        raw = item.node.annotations.get(annotation_key)
        if raw is None:
            return False
        if "annotation_min" in when:
            try:
                if float(raw) < float(when["annotation_min"]):
                    return False
            except ValueError:
                return False
        if "annotation_max" in when:
            try:
                if float(raw) > float(when["annotation_max"]):
                    return False
            except ValueError:
                return False
        if when.get("annotation_contains") and not any(
            str(value) in raw for value in when["annotation_contains"]
        ):
            return False
    return True


def _apply_style(style: NodeStyle, cfg: dict) -> None:
    valid = {f.name for f in fields(NodeStyle)}
    numeric_int = {"font_size", "radius", "font_weight", "sides", "star_points"}
    numeric_float = {
        "stroke_width", "opacity", "heatmap", "label_dx", "label_dy",
        "label_rotate", "branch_width", "width", "height", "side",
        "outer_radius", "inner_radius", "inner_ratio", "rotation", "tension",
    }
    for key, value in cfg.items():
        if key == "color" and "fill" not in cfg:
            key = "fill"
        if key not in valid:
            continue
        if value is not None:
            if key in numeric_int:
                value = int(value)
            elif key in numeric_float:
                value = float(value)
        setattr(style, key, value)
    if cfg.get("heatmap") is not None and not cfg.get("fill"):
        from .phylo import heat_color

        style.fill = heat_color(float(cfg["heatmap"]))
    if cfg.get("stripe") and not cfg.get("fill"):
        style.fill = f"url(#{cfg['stripe']})"


def _apply_theme_rules(rules: list[dict], result: Any) -> None:
    for item in result.nodes:
        for rule in rules:
            if not _matches(rule.get("when", {}), item):
                continue
            style_cfg = dict(rule.get("style") or {})
            derived: dict = {}
            for target, source_key in (
                ("heatmap", "heatmap_from"), ("fill", "color_from"),
                ("border", "border_from"), ("symbol", "symbol_from"),
            ):
                annotation_key = style_cfg.pop(source_key, None)
                if not annotation_key:
                    continue
                raw = item.node.annotations.get(str(annotation_key))
                if raw is None:
                    continue
                if target == "heatmap":
                    try:
                        derived["heatmap"] = float(raw)
                    except ValueError:
                        pass
                else:
                    derived[target] = raw
            style_cfg.update(derived)
            _apply_style(item.style, style_cfg)
    for edge in result.edges:
        child = result.by_id.get(edge.child_id)
        if child is None:
            continue
        branch_color = child.style.branch_color
        branch_width = child.style.branch_width
        if branch_color or branch_width is not None:
            override = edge.style or EdgeStyle()
            override.color = branch_color or override.color
            override.width = branch_width if branch_width is not None else override.width
            edge.style = override


def _edge_from_cfg(cfg: dict) -> EdgeStyle | None:
    if not cfg:
        return None
    width = cfg.get("width")
    opacity = cfg.get("opacity")
    return EdgeStyle(
        color=cfg.get("color"),
        width=float(width) if width is not None else None,
        dasharray=str(cfg.get("dasharray") or ""),
        opacity=float(opacity) if opacity is not None else None,
        label=str(cfg.get("label") or ""),
        curvature=float(cfg["curvature"]) if cfg.get("curvature") is not None else None,
    )


@dataclass
class JsonTheme(ThemePlugin):
    background: str = ""
    defs: str = ""
    rules: list[dict] = field(default_factory=list)
    edge: dict = field(default_factory=dict)
    legend: dict = field(default_factory=dict)
    export: dict = field(default_factory=dict)

    def decorate(self, doc, result) -> None:
        if self.background:
            result.background = self.background
        _apply_theme_rules(self.rules, result)

    def edge_style(self, edge, result) -> EdgeStyle | None:
        return _edge_from_cfg(self.edge)

    def svg_defs(self) -> str:
        return self.defs

    def legend_items(self, doc, result) -> list[dict] | None:
        if not self.legend or self.legend.get("show") is False:
            return None
        return list(self.legend.get("items") or [])

    def export_settings(self) -> dict:
        return dict(self.export)


@dataclass
class JsonPhylo(PhyloPlugin):
    """``type: "phylo"`` 的具体实现：格式 + 主题 + 布局配置。"""

    background: str = ""
    defs: str = ""
    edge: dict = field(default_factory=dict)

    def decorate(self, doc, result) -> None:
        if self.background:
            result.background = self.background
        _apply_theme_rules(self.annotation_rules, result)

    def edge_style(self, edge, result) -> EdgeStyle | None:
        return _edge_from_cfg(self.edge)

    def svg_defs(self) -> str:
        return self.defs

    def legend_items(self, doc, result) -> list[dict] | None:
        if not self.legend or self.legend.get("show") is False:
            return None
        return list(self.legend.get("items") or [])

    def export_settings(self) -> dict:
        return dict(self.export)


# --------------------------------------------------------------------------
# 构建与校验
# --------------------------------------------------------------------------

def build_json_plugin(data: dict, source: str = "") -> FormatPlugin | JsonTheme | JsonPhylo | EditorPlugin | ImagePlugin | AIPlugin | WorkflowPlugin:
    if not isinstance(data, dict):
        raise JsonPluginError("插件根节点必须是 JSON 对象")
    api_version = int(data.get("api_version", API_VERSION))
    if api_version > API_VERSION:
        raise JsonPluginError(f"API 版本 {api_version} 高于宿主 {API_VERSION}，不兼容")
    name = str(data.get("name") or "").strip()
    if not name:
        raise JsonPluginError("插件缺少 name 字段")
    kind = str(data.get("type") or data.get("kind") or "").lower()
    common = dict(
        name=name,
        version=str(data.get("version") or "1.0.0"),
        description=str(data.get("description") or ""),
        api_version=api_version,
        enabled=bool(data.get("enabled", True)),
        source=source,
    )

    schema = int(data.get("schema", 0) or 0)
    if schema >= 4 or kind in ("workflow", "declarative"):
        contributions = data.get("contributes") or data.get("contributions") or {}
        if not isinstance(contributions, dict):
            raise JsonPluginError("schema 4 插件的 contributes 必须是对象")
        commands = contributions.get("commands") or data.get("commands") or {}
        if isinstance(commands, list):
            commands = {
                str(item.get("id")): item
                for item in commands
                if isinstance(item, dict) and item.get("id")
            }
        if not isinstance(commands, dict):
            raise JsonPluginError("contributes.commands 必须是对象或数组")
        menus = contributions.get("menus") or data.get("menus") or []
        if not isinstance(menus, list):
            raise JsonPluginError("contributes.menus 必须是数组")
        permissions = data.get("permissions") or contributions.get("permissions") or []
        if not isinstance(permissions, list):
            raise JsonPluginError("permissions 必须是数组")
        return WorkflowPlugin(
            schema=schema or 4,
            contributions=dict(contributions),
            commands={str(k): dict(v) for k, v in commands.items() if isinstance(v, dict)},
            menus=[dict(item) for item in menus if isinstance(item, dict)],
            permissions=[str(item) for item in permissions],
            priority=int(data.get("priority", 100)),
            **common,
        )

    if kind == "format":
        extensions = tuple(
            str(ext).lower().lstrip(".") for ext in data.get("extensions", [])
        )
        read_cfg = data.get("read") or {}
        write_cfg = data.get("write") or {}
        if not read_cfg and not write_cfg:
            raise JsonPluginError("格式插件至少需要 read 或 write 配置")
        reader = None
        writer = None
        if read_cfg:
            reader_kind = str(read_cfg.get("kind") or "csv").lower()
            if reader_kind not in READERS:
                raise JsonPluginError(f"不支持的 read.kind: {reader_kind}")
            reader = READERS[reader_kind](read_cfg)
        if write_cfg:
            writer_kind = str(write_cfg.get("kind") or "csv").lower()
            if writer_kind not in WRITERS:
                raise JsonPluginError(f"不支持的 write.kind: {writer_kind}")
            writer = WRITERS[writer_kind](write_cfg)
        sniff = _make_sniff(data.get("sniff") or {})
        return FormatPlugin(
            extensions=extensions,
            label=str(data.get("label") or name),
            reader=reader,
            writer=writer,
            sniff=sniff,
            vector=bool(data.get("vector", False)),
            **common,
        )

    if kind == "theme":
        rules = data.get("rules") or []
        if not isinstance(rules, list):
            raise JsonPluginError("theme.rules 必须是数组")
        return JsonTheme(
            background=str(data.get("background") or ""),
            defs=str(data.get("defs") or ""),
            rules=rules,
            edge=data.get("edge") or {},
            legend=data.get("legend") or {},
            export=data.get("export") or {},
            priority=int(data.get("priority", 100)),
            **common,
        )

    if kind == "phylo":
        layout_cfg = data.get("layout_config") or {}
        if not isinstance(layout_cfg, dict):
            raise JsonPluginError("phylo.layout_config 必须是对象")
        layout_cfg = dict(layout_cfg)
        if data.get("layout") and isinstance(data["layout"], str):
            layout_cfg["layout"] = str(data["layout"])
        elif data.get("layout") and isinstance(data["layout"], dict):
            layout_cfg.update(data["layout"])
        extensions = tuple(
            str(ext).lower().lstrip(".")
            for ext in (data.get("extensions") or ["nwk", "newick", "tre"])
        )
        read_cfg = data.get("read") or {}
        reader_kind = str(read_cfg.get("kind") or "newick").lower()
        if reader_kind not in READERS:
            raise JsonPluginError(f"不支持的 read.kind: {reader_kind}")
        rules = data.get("annotation_rules") or data.get("rules") or []
        if not isinstance(rules, list):
            raise JsonPluginError("phylo.annotation_rules 必须是数组")
        datasets = data.get("datasets") or []
        if not isinstance(datasets, list):
            raise JsonPluginError("phylo.datasets 必须是数组")
        branch_rules = data.get("branch_rules") or []
        if not isinstance(branch_rules, list):
            raise JsonPluginError("phylo.branch_rules 必须是数组")
        highlights = data.get("highlights") or []
        if not isinstance(highlights, list):
            raise JsonPluginError("phylo.highlights 必须是数组")
        for key in ("labels", "branch", "scale_bar"):
            if data.get(key) and not isinstance(data[key], dict):
                raise JsonPluginError(f"phylo.{key} 必须是对象")
        return JsonPhylo(
            extensions=extensions,
            label=str(data.get("label") or name),
            reader=READERS[reader_kind](read_cfg),
            sniff=_make_sniff(data.get("sniff") or {}),
            layout=str(layout_cfg.get("layout") or "radial"),
            layout_config=layout_cfg,
            annotation_rules=rules,
            legend=data.get("legend") or {},
            export=data.get("export") or {},
            diagnostics=data.get("diagnostics") or {},
            engine=str(data.get("engine") or ""),
            datasets=datasets,
            labels=data.get("labels") or {},
            branch=data.get("branch") or {},
            branch_rules=branch_rules,
            highlights=highlights,
            scale_bar=data.get("scale_bar") or {},
            dataset_file=str(data.get("dataset_file") or ""),
            background=str(data.get("background") or ""),
            defs=str(data.get("defs") or ""),
            edge=data.get("edge") or {},
            priority=int(data.get("priority", 100)),
            **common,
        )

    if kind == "ai":
        providers = data.get("vision_providers") or []
        if not isinstance(providers, list):
            raise JsonPluginError("ai.vision_providers 必须是数组")
        text_defaults = data.get("text_defaults") or {}
        if not isinstance(text_defaults, dict):
            raise JsonPluginError("ai.text_defaults 必须是对象")
        prompts = data.get("prompts") or {}
        if not isinstance(prompts, dict):
            raise JsonPluginError("ai.prompts 必须是对象")
        return AIPlugin(
            vision_providers=[dict(item) for item in providers if isinstance(item, dict)],
            text_defaults=dict(text_defaults),
            prompts=dict(prompts),
            workbench_label=str(data.get("workbench_label") or "AI 工作台"),
            priority=int(data.get("priority", 100)),
            **common,
        )

    if kind == "image":
        extensions = data.get("extensions") or ["jpg", "jpeg", "png", "gif", "svg", "webp"]
        if not isinstance(extensions, list):
            raise JsonPluginError("image.extensions 必须是数组")
        embedded = data.get("embedded_formats") or ["xmind"]
        if not isinstance(embedded, list):
            raise JsonPluginError("image.embedded_formats 必须是数组")
        return ImagePlugin(
            extensions=tuple(str(ext).lower().lstrip(".") for ext in extensions),
            max_width=float(data.get("max_width") or 240),
            max_height=float(data.get("max_height") or 200),
            label=str(data.get("label") or "插入图片…"),
            embedded_formats=[str(fmt).lower() for fmt in embedded],
            priority=int(data.get("priority", 100)),
            **common,
        )

    if kind == "editor":
        routing = str(data.get("edge_routing") or "bezier").lower()
        if routing not in ("bezier", "orthogonal"):
            routing = "bezier"
        shapes = data.get("shapes") or []
        if not isinstance(shapes, list):
            raise JsonPluginError("editor.shapes 必须是数组")
        return EditorPlugin(
            node_drag=bool(data.get("node_drag", True)),
            shape_editor=bool(data.get("shape_editor", True)),
            edge_routing=routing,
            shapes=[str(name) for name in shapes],
            priority=int(data.get("priority", 100)),
            **common,
        )

    raise JsonPluginError("type 必须是 format、theme、phylo、editor、image 或 ai")


def load_json_plugin(path: str | Path) -> FormatPlugin | JsonTheme:
    source = str(Path(path).resolve())
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise JsonPluginError(f"无法解析插件 JSON: {exc}") from exc
    return build_json_plugin(data, source=source)


def plugin_filename(name: str, suffix: str = ".atmmp") -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name).strip("_")
    return (slug or "plugin") + suffix

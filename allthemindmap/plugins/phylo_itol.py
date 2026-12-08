"""iTOL 风格的进化树布局与渲染引擎（插件层，API v3）。

支持：
- 矩形（phylogram/cladogram）、环形、扇形、无根放射布局；
- 分支长度、支持率/NHX 注释；
- iTOL 数据集：COLORSTRIP、HEATMAP、SIMPLEBAR、SYMBOLS、TEXT、BINARY；
- 进化枝高亮带、分支样式规则、标签样式、比例尺与图例；
- 同级 ``*.annotations.txt`` 注释文件（iTOL 数据集格式）或插件 JSON 内联 datasets；
- SVG/PDF 矢量输出（PDF 由宿主复用 SVG 渲染）。
"""
from __future__ import annotations

import base64
import math
import re
from pathlib import Path
from typing import Any

from ..layout import LaidEdge, LaidNode, LayoutResult, char_units
from ..model import MapDocument, MindNode
from .. import fonts
from ..svg_render import DEFAULT_FONT, META_ID, doc_to_json

_ACTIVE_FONT = DEFAULT_FONT
from .api import EdgeStyle, NodeStyle

DEFAULT_PALETTE = ["#2B6CB0", "#63B3ED", "#F6E05E", "#F6AD55", "#C53030"]
DEFAULT_BRANCH = {"color": "#475569", "width": 1.6, "dasharray": ""}
DEFAULT_LABELS = {
    "show": True,
    "size": 13,
    "color": "#1E293B",
    "offset": 8,
    "rotation": "radial",
    "support": True,
}
DEFAULT_SCALE_BAR = {"show": True, "length": 0.1, "label": "0.1"}


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _hex(color: str) -> tuple[int, int, int]:
    color = str(color or "").lstrip("#")
    if len(color) == 3:
        color = "".join(ch * 2 for ch in color)
    if len(color) != 6:
        return (100, 116, 139)
    try:
        return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return (100, 116, 139)


def _mix(color_a: str, color_b: str, t: float) -> str:
    a, b = _hex(color_a), _hex(color_b)
    t = max(0.0, min(1.0, t))
    return "#" + "".join(f"{round(a[i] + (b[i] - a[i]) * t):02X}" for i in range(3))


def _palette_color(value: float, palette: list[str]) -> str:
    if not palette:
        palette = DEFAULT_PALETTE
    v = max(0.0, min(1.0, value))
    if len(palette) == 1:
        return palette[0]
    pos = v * (len(palette) - 1)
    index = min(int(pos), len(palette) - 2)
    return _mix(palette[index], palette[index + 1], pos - index)


def _nice_scale(max_dist: float) -> float:
    for candidate in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0):
        if max_dist / candidate <= 8:
            return candidate
    return max(0.01, max_dist / 8)


# --------------------------------------------------------------------------
# 数据集
# --------------------------------------------------------------------------

DATASET_TYPES = ("colorstrip", "heatmap", "simplebar", "symbols", "text", "binary")


def _normalize_type(value: str) -> str:
    name = re.sub(r"[^a-z]", "", str(value or "").lower())
    aliases = {
        "colorstrip": "colorstrip", "colorstrips": "colorstrip",
        "heatmap": "heatmap", "heatmaps": "heatmap",
        "simplebar": "simplebar", "bar": "simplebar", "bars": "simplebar",
        "symbols": "symbols", "symbol": "symbols",
        "text": "text", "labels": "text",
        "binary": "binary", "binaryshape": "binary",
    }
    return aliases.get(name, "")


def _parse_value_map(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    result: dict[str, Any] = {}
    if isinstance(raw, list):
        for row in raw:
            if isinstance(row, dict) and row:
                key = str(row.get("id") or row.get("name") or row.get("label") or "")
                if key:
                    result[key] = {k: v for k, v in row.items() if k not in ("id", "name", "label")}
            elif isinstance(row, (list, tuple)) and row:
                result[str(row[0])] = row[1] if len(row) == 2 else list(row[1:])
    return result


def _normalize_dataset(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    kind = _normalize_type(raw.get("type") or raw.get("kind") or "")
    if not kind:
        return None
    dataset = {
        "type": kind,
        "label": str(raw.get("label") or raw.get("name") or kind),
        "values": _parse_value_map(raw.get("values") or raw.get("data") or {}),
        "colors": [str(c) for c in (raw.get("colors") or raw.get("palette") or [])],
        "color": str(raw.get("color") or "#2F5597"),
        "fields": [str(f) for f in (raw.get("fields") or raw.get("fields_labels") or [])],
        "min": _num(raw.get("min"), 0.0),
        "max": _num(raw.get("max"), 0.0),
        "legend": dict(raw.get("legend") or {}),
        "labels": dict(raw.get("labels") or {}),
        "thickness": _num(raw.get("thickness"), 0.0),
    }
    numbers: list[float] = []
    for value in dataset["values"].values():
        if isinstance(value, list):
            numbers.extend(_num(v) for v in value)
        elif isinstance(value, (int, float)):
            numbers.append(float(value))
    if numbers:
        if not dataset["max"]:
            dataset["max"] = max(numbers)
        if not raw.get("min") and min(numbers) >= 0:
            dataset["min"] = min(numbers)
    if dataset["max"] <= dataset["min"]:
        dataset["max"] = dataset["min"] + 1.0
    return dataset


def parse_itol_datasets(text: str) -> list[dict]:
    """解析 iTOL 数据集文本（DATASET_* 块）。返回规范化数据集列表。"""
    datasets: list[dict] = []
    pattern = re.compile(
        r"(?m)^\s*DATASET_(COLORSTRIP|HEATMAP|SIMPLEBAR|SYMBOLS|TEXT|BINARY)\b[^\n]*$",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(text))
    for index, match in enumerate(matches):
        kind = _normalize_type(match.group(1))
        if not kind:
            continue
        block_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[match.end():block_end]
        data_match = re.search(r"(?m)^\s*DATA\s*$", block)
        if not data_match:
            continue
        head, body = block[:data_match.start()], block[data_match.end():]
        meta: dict[str, str] = {}
        for line in head.splitlines():
            if not line.strip():
                continue
            parts = line.split(None, 1)
            if not parts:
                continue
            key = parts[0].strip().upper()
            meta[key] = parts[1].strip() if len(parts) > 1 else ""
        sep_name = meta.get("SEPARATOR", "TAB").upper()
        separator = {"TAB": "\t", "SPACE": " ", "COMMA": ","}.get(sep_name, "\t")
        values: dict[str, Any] = {}
        labels: dict[str, str] = {}
        for line in body.splitlines():
            if not line.strip():
                continue
            row = [cell.strip() for cell in line.split(separator)]
            if not row or not row[0]:
                continue
            key = row[0]
            if kind == "colorstrip":
                values[key] = row[1] if len(row) > 1 and row[1] else meta.get("COLOR", "#94A3B8")
                if len(row) > 2:
                    labels[key] = row[2]
            elif kind == "heatmap":
                values[key] = [_num(cell) for cell in row[1:] if cell != ""]
            elif kind == "simplebar":
                values[key] = _num(row[1]) if len(row) > 1 else 0.0
            elif kind == "symbols":
                values[key] = row[1] if len(row) > 1 and row[1] else "●"
            elif kind == "text":
                values[key] = separator.join(row[1:])
            elif kind == "binary":
                values[key] = [1 if str(cell).strip() in ("1", "true", "TRUE") else 0
                               for cell in row[1:]]
        dataset = _normalize_dataset({
            "type": kind,
            "label": meta.get("DATASET_LABEL") or kind,
            "values": values,
            "labels": labels,
            "color": meta.get("COLOR", "#2F5597"),
            "colors": [c.strip() for c in meta.get("FIELD_COLORS", "").split(",") if c.strip()],
            "fields": [c.strip() for c in re.split(r"[,\t]", meta.get("FIELD_LABELS", "")) if c.strip()],
            "min": meta.get("COLOR_MIN"),
            "max": meta.get("COLOR_MAX"),
        })
        if dataset:
            datasets.append(dataset)
    return datasets


def _dataset_candidates(doc: MapDocument, cfg: dict) -> list[Path]:
    source = Path(doc.source_path) if doc.source_path else None
    if source is None:
        return []
    folder = source.parent
    name = cfg.get("dataset_file")
    candidates: list[Path] = []
    if name:
        path = Path(str(name))
        candidates.append(path if path.is_absolute() else folder / path)
    stem = source.stem
    for suffix in (".annotations.txt", ".itol.txt", ".datasets.txt"):
        candidates.append(folder / f"{stem}{suffix}")
    return candidates


def load_datasets(doc: MapDocument, cfg: dict) -> list[dict]:
    cached = doc.meta.get("phylo_datasets")
    if isinstance(cached, list) and cached:
        datasets = [dict(item) for item in cached if isinstance(item, dict)]
    else:
        datasets = []
        for path in _dataset_candidates(doc, cfg):
            try:
                if path.is_file():
                    parsed = parse_itol_datasets(path.read_text(encoding="utf-8-sig"))
                    if parsed:
                        datasets.extend(parsed)
                        break
            except OSError:
                continue
        if datasets:
            # 写回文档元数据：保存 SVG 时数据集随树一起保留
            doc.meta["phylo_datasets"] = [dict(item) for item in datasets]
    for raw in cfg.get("datasets") or []:
        dataset = _normalize_dataset(raw)
        if dataset:
            datasets.append(dataset)
    return datasets


# --------------------------------------------------------------------------
# 匹配与样式
# --------------------------------------------------------------------------

def _node_annotation(node: MindNode, key: str) -> str:
    return str((node.annotations or {}).get(str(key).lower(), ""))


def _matches(item: LaidNode, spec: dict | None) -> bool:
    if not spec:
        return True
    node = item.node
    if "id" in spec and node.id != str(spec["id"]):
        return False
    if "title" in spec and node.title != str(spec["title"]):
        return False
    if "depth" in spec and item.depth != int(spec["depth"]):
        return False
    if "min_depth" in spec and item.depth < int(spec["min_depth"]):
        return False
    if "max_depth" in spec and item.depth > int(spec["max_depth"]):
        return False
    if "is_leaf" in spec and bool(node.children) == bool(spec["is_leaf"]):
        return False
    if spec.get("title_contains") and not any(
        str(value) in node.title for value in spec["title_contains"]
    ):
        return False
    if spec.get("title_regex") and not re.search(str(spec["title_regex"]), node.title):
        return False
    annotation = spec.get("annotation") or {}
    if isinstance(annotation, dict):
        for key, value in annotation.items():
            if _node_annotation(node, str(key)) != str(value):
                return False
    key = str(spec.get("annotation_key") or "")
    if key:
        raw = _node_annotation(node, key)
        if raw == "":
            return False
        if "annotation_min" in spec and _num(raw, -1e9) < _num(spec["annotation_min"]):
            return False
        if "annotation_max" in spec and _num(raw, 1e9) > _num(spec["annotation_max"]):
            return False
        if spec.get("annotation_contains") and not any(
            str(value) in raw for value in spec["annotation_contains"]
        ):
            return False
    return True


def _branch_style(node: MindNode, depth: int, cfg: dict) -> dict:
    style = dict(DEFAULT_BRANCH)
    style.update(cfg.get("branch") or {})
    annotations = node.annotations or {}
    if annotations.get("branch_color"):
        style["color"] = annotations["branch_color"]
    if annotations.get("branch_width"):
        style["width"] = _num(annotations["branch_width"], style.get("width", 1.6))
    if annotations.get("branch_dash"):
        style["dasharray"] = annotations["branch_dash"]
    probe = LaidNode(node=node, depth=depth, side=1, w=6, h=6)
    for rule in cfg.get("branch_rules") or []:
        if _matches(probe, rule.get("when") or {}):
            for key in ("color", "width", "dasharray"):
                if rule.get(key) not in (None, ""):
                    style[key] = rule[key]
    return style


# --------------------------------------------------------------------------
# 布局
# --------------------------------------------------------------------------

def _leaves(root: MindNode) -> list[MindNode]:
    return [node for node in root.walk() if not node.children]


def _distances(root: MindNode, cfg: dict) -> tuple[dict[str, float], float]:
    step = _num(cfg.get("cladogram_step"), 1.0) or 1.0
    cladogram = str(cfg.get("branch_mode") or "phylogram").lower() == "cladogram"
    distances: dict[str, float] = {root.id: 0.0}

    def walk(node: MindNode, parent_dist: float) -> None:
        for child in node.children:
            length = child.branch_length
            if cladogram or length is None:
                value = parent_dist + step
            else:
                value = parent_dist + max(0.0, float(length))
            distances[child.id] = value
            walk(child, value)

    walk(root, 0.0)
    return distances, max(distances.values(), default=0.0)


def _node_marker(item: LaidNode, radius: float, default_fill: str,
                 default_stroke: str) -> str:
    """按节点自身 NodeStyle 绘制可见 marker（iTOL 默认只画内部圆点）。"""
    style = item.style or NodeStyle()
    fill = str(style.fill or default_fill)
    stroke = str(style.border or default_stroke)
    shape = str(style.shape or "dot").lower()
    x, y = item.x, item.y
    if shape in ("rect", "round", "square"):
        size = radius * 2.2
        rx = radius * (0.9 if shape == "round" else 0.2)
        parts = [f'<rect x="{x - size / 2:.1f}" y="{y - size / 2:.1f}" '
                 f'width="{size:.1f}" height="{size:.1f}" rx="{rx:.1f}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>']
    elif shape in ("diamond", "rhombus"):
        points = f"{x:.1f},{y - radius * 1.5:.1f} {x + radius * 1.5:.1f},{y:.1f} " \
                 f"{x:.1f},{y + radius * 1.5:.1f} {x - radius * 1.5:.1f},{y:.1f}"
        parts = [f'<polygon points="{points}" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>']
    elif shape in ("hexagon", "star"):
        sides = 6 if shape == "hexagon" else 10
        points = []
        for index in range(sides):
            angle = math.pi * 2 * index / sides - math.pi / 2
            rr = radius * (1.5 if shape == "hexagon" else (1.6 if index % 2 else 0.75))
            points.append(f"{x + math.cos(angle) * rr:.1f},{y + math.sin(angle) * rr:.1f}")
        parts = [f'<polygon points="{" ".join(points)}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="1.2"/>']
    else:
        parts = [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>']
    symbol = str(style.symbol or (item.node.annotations or {}).get("symbol", ""))
    if symbol:
        parts.append(f'<text x="{x + radius + 3:.1f}" y="{y - radius - 2:.1f}" '
                     f'font-size="12" font-family={_ACTIVE_FONT!r} fill="{fill}">'
                     f'{_escape(symbol)}</text>')
    return "".join(parts)


def _has_visible_style(item: LaidNode) -> bool:
    style = item.style or NodeStyle()
    return bool(style.fill or style.border or style.shape or style.symbol
                or style.heatmap is not None or style.stripe)


def _base_node(node: MindNode, depth: int, style: NodeStyle) -> LaidNode:
    return LaidNode(node=node, depth=depth, side=1, w=6.0, h=6.0,
                    lines=[node.title], font_size=13, style=style, meta={})


def _rect_layout(doc: MapDocument, cfg: dict) -> LayoutResult:
    root = doc.root
    leaves = _leaves(root)
    order = {node.id: i for i, node in enumerate(leaves)}
    distances, max_dist = _distances(root, cfg)
    width = _num(cfg.get("tree_width"), 720.0) or 720.0
    left = _num(cfg.get("left_margin"), 50.0)
    top = _num(cfg.get("top_margin"), 40.0)
    row_h = max(10.0, _num(cfg.get("row_height"), 26.0))
    scale = (width - left) / max_dist if max_dist > 0 else 1.0

    items: list[LaidNode] = []
    by_id: dict[str, LaidNode] = {}

    def walk(node: MindNode, depth: int) -> LaidNode:
        laid = _base_node(node, depth, NodeStyle())
        by_id[node.id] = laid
        items.append(laid)
        laid.meta.update({
            "dist": distances.get(node.id, 0.0),
            "is_leaf": not node.children,
            "leaf_index": order.get(node.id),
        })
        if node.children:
            children = [walk(child, depth + 1) for child in node.children]
            laid.meta["children"] = children
            y = sum(child.y for child in children) / len(children)
        else:
            y = top + order[node.id] * row_h
        laid.x = left + distances.get(node.id, 0.0) * scale
        laid.y = y
        return laid

    walk(root, 0)
    edges: list[LaidEdge] = []
    for laid in items:
        for child in laid.meta.get("children") or []:
            path = (f"M {laid.x:.1f} {laid.y:.1f} L {laid.x:.1f} {child.y:.1f} "
                    f"L {child.x:.1f} {child.y:.1f}")
            style = _branch_style(child.node, child.depth, cfg)
            edge = LaidEdge(laid.node.id, child.node.id, path,
                            style.get("color", DEFAULT_BRANCH["color"]),
                            float(style.get("width", 1.6)))
            edge.style = EdgeStyle(color=style.get("color"), width=float(style.get("width", 1.6)),
                                   dasharray=str(style.get("dasharray") or ""))
            edges.append(edge)
    tree_right = left + max_dist * scale
    result = LayoutResult(
        nodes=items, edges=edges,
        width=tree_right + 40, height=top * 2 + max(0, len(leaves) - 1) * row_h,
        by_id=by_id,
        extra={
            "render": "phylo", "engine": "itol", "layout": "rectangular",
            "scale": scale, "max_dist": max_dist, "left": left, "top": top,
            "row_height": row_h, "tree_right": tree_right,
            "leaf_ids": [leaf.id for leaf in leaves],
            "leaf_count": len(leaves),
        },
    )
    return result


def _polar_layout(doc: MapDocument, cfg: dict, layout: str) -> LayoutResult:
    root = doc.root
    leaves = _leaves(root)
    count = max(1, len(leaves))
    distances, max_dist = _distances(root, cfg)
    inner = _num(cfg.get("inner_radius"), 46.0)
    target = _num(cfg.get("tree_radius"), 300.0)
    scale = max(0.0, target - inner) / max_dist if max_dist > 0 else 1.0
    if layout == "fan":
        start = _num(cfg.get("fan_angle_start"), -65.0)
        end = _num(cfg.get("fan_angle_end"), 65.0)
    else:
        start = _num(cfg.get("angle_start"), -90.0)
        end = _num(cfg.get("angle_end"), 270.0)
    span = end - start
    step = span / count

    angles: dict[str, float] = {}
    order = {leaf.id: index for index, leaf in enumerate(leaves)}
    for index, leaf in enumerate(leaves):
        angles[leaf.id] = start + step * (index + 0.5)

    items: list[LaidNode] = []
    by_id: dict[str, LaidNode] = {}

    def radius_of(node: MindNode) -> float:
        dist = distances.get(node.id, 0.0)
        return 0.0 if node is root else inner + dist * scale

    def walk(node: MindNode, depth: int) -> LaidNode:
        laid = _base_node(node, depth, NodeStyle())
        by_id[node.id] = laid
        items.append(laid)
        r = radius_of(node)
        if node.children:
            children = [walk(child, depth + 1) for child in node.children]
            laid.meta["children"] = children
            angle = sum(child.meta["angle"] for child in children) / len(children)
        else:
            angle = angles[node.id]
            laid.meta["leaf_index"] = order.get(node.id)
        laid.meta.update({
            "angle": angle, "radius": r, "dist": distances.get(node.id, 0.0),
            "is_leaf": not node.children,
        })
        laid.x = math.cos(math.radians(angle)) * r
        laid.y = math.sin(math.radians(angle)) * r
        return laid

    walk(root, 0)

    # 画布平移，使所有节点落在正坐标区域
    pad = 40.0
    min_x = min(item.x for item in items) - pad
    max_x = max(item.x for item in items) + pad
    min_y = min(item.y for item in items) - pad
    max_y = max(item.y for item in items) + pad
    dx, dy = -min_x, -min_y
    for item in items:
        item.x += dx
        item.y += dy
    center = (dx, dy)

    edges: list[LaidEdge] = []
    for laid in items:
        for child in laid.meta.get("children") or []:
            pr = laid.meta.get("radius", 0.0)
            pa = laid.meta.get("angle", 0.0)
            ca = child.meta.get("angle", 0.0)
            style = _branch_style(child.node, child.depth, cfg)
            if pr < 1.0:
                path = f"M {laid.x:.1f} {laid.y:.1f} L {child.x:.1f} {child.y:.1f}"
            else:
                xa = center[0] + math.cos(math.radians(ca)) * pr
                ya = center[1] + math.sin(math.radians(ca)) * pr
                delta = ((ca - pa + 180.0) % 360.0) - 180.0
                large = 1 if abs(delta) > 180.0 else 0
                sweep = 1 if delta > 0 else 0
                path = (f"M {laid.x:.1f} {laid.y:.1f} A {pr:.1f} {pr:.1f} 0 {large} {sweep} "
                        f"{xa:.1f} {ya:.1f} L {child.x:.1f} {child.y:.1f}")
            edge = LaidEdge(laid.node.id, child.node.id, path,
                            style.get("color", DEFAULT_BRANCH["color"]),
                            float(style.get("width", 1.6)))
            edge.style = EdgeStyle(color=style.get("color"), width=float(style.get("width", 1.6)),
                                   dasharray=str(style.get("dasharray") or ""))
            edges.append(edge)

    return LayoutResult(
        nodes=items, edges=edges,
        width=max(1.0, max_x - min_x), height=max(1.0, max_y - min_y),
        by_id=by_id,
        extra={
            "render": "phylo", "engine": "itol", "layout": layout,
            "scale": scale, "max_dist": max_dist, "center": center,
            "radius": max(item.meta.get("radius", 0.0) for item in items),
            "leaf_ids": [leaf.id for leaf in leaves],
            "leaf_count": len(leaves),
            "angle_start": start, "angle_end": end, "angle_step": step,
        },
    )


def itol_layout(doc: MapDocument, cfg: dict | None = None) -> LayoutResult:
    cfg = cfg or {}
    layout = str(cfg.get("layout") or "rectangular").lower()
    if layout in ("rect", "phylogram", "cladogram", "rectangle"):
        layout = "rectangular"
    if layout in ("radial", "unrooted", "circular"):
        layout = "circular" if layout != "unrooted" else "unrooted"
    if layout in ("fan", "semicircle"):
        layout = "fan"
    if layout == "rectangular":
        return _rect_layout(doc, cfg)
    return _polar_layout(doc, cfg, layout)


# --------------------------------------------------------------------------
# SVG 渲染
# --------------------------------------------------------------------------

def _leaf_rows(result: LayoutResult) -> list[LaidNode]:
    return [item for item in result.nodes if item.meta.get("is_leaf")]


def _descendant_leaf_indices(item: LaidNode) -> list[int]:
    indices: list[int] = []
    if item.meta.get("is_leaf"):
        if item.meta.get("leaf_index") is not None:
            indices.append(int(item.meta["leaf_index"]))
        return indices
    for child in item.meta.get("children") or []:
        indices.extend(_descendant_leaf_indices(child))
    return indices


def _text_width(text: str, size: float) -> float:
    return char_units(text) * size * 0.62


def _dataset_track_width(dataset: dict) -> float:
    kind = dataset["type"]
    if kind == "colorstrip":
        base = 14.0
    elif kind == "symbols":
        base = 22.0
    elif kind == "simplebar":
        base = 78.0
    elif kind == "text":
        widest = max([len(str(v)) for v in dataset["values"].values()] or [4])
        base = max(50.0, widest * 7.0)
    elif kind in ("heatmap", "binary"):
        fields = len(dataset["fields"]) or max(
            [len(v) for v in dataset["values"].values() if isinstance(v, list)] or [1])
        base = max(12.0, fields * 14.0)
    else:
        base = 40.0
    # 顶部数据集名不能被截断，列宽至少容得下标题
    label_width = len(str(dataset.get("label") or "")) * 7.0 + 8.0
    return max(base, label_width)


def _color_for(dataset: dict, value: Any) -> str:
    kind = dataset["type"]
    if kind == "heatmap":
        low, high = dataset["min"], dataset["max"]
        value_num = _num(value)
        ratio = (value_num - low) / (high - low) if high > low else 0.0
        return _palette_color(ratio, dataset["colors"] or DEFAULT_PALETTE)
    if kind == "simplebar":
        return dataset["color"]
    if kind == "colorstrip":
        return str(value) if str(value).startswith("#") else dataset["color"]
    return dataset["color"]


def _value_for(dataset: dict, leaf: MindNode) -> Any:
    values = dataset["values"]
    return values.get(leaf.title, values.get(leaf.id))


def _leaf_value(item: LaidNode, dataset: dict) -> Any:
    return _value_for(dataset, item.node)


_SYMBOLS = {
    "circle": "●", "filledcircle": "●", "square": "■", "rect": "■",
    "triangle": "▲", "star": "★", "diamond": "◆", "plus": "+", "cross": "×",
    "1": "●", "true": "●", "0": "", "false": "",
}


def _symbol_glyph(value: Any) -> str:
    text = str(value or "").strip()
    return _SYMBOLS.get(text.lower(), text)


def _legend_entries(datasets: list[dict]) -> list[dict]:
    entries: list[dict] = []
    for dataset in datasets:
        if dataset["type"] == "colorstrip":
            seen: dict[str, str] = {}
            for key, value in dataset["values"].items():
                label = dataset["labels"].get(key, str(value))
                if value not in seen:
                    seen[str(value)] = label
            for color, label in seen.items():
                entries.append({"label": f"{dataset['label']}: {label}", "color": color})
        elif dataset["type"] == "heatmap":
            entries.append({"label": dataset["label"], "color": _palette_color(0.75, dataset["colors"] or DEFAULT_PALETTE)})
        elif dataset["type"] == "simplebar":
            entries.append({"label": dataset["label"], "color": dataset["color"]})
        else:
            entries.append({"label": dataset["label"], "color": dataset["color"], "symbol": "●"})
    return entries


def _legend_markup(items: list[dict], cfg: dict, x: float, y: float) -> tuple[str, float, float]:
    if not items:
        return "", 0.0, 0.0
    box_w = float(cfg.get("width") or 230)
    font_size = int(cfg.get("font_size") or 12)
    row_h = float(cfg.get("row_height") or 22)
    title = str(cfg.get("title") or "图例")
    box_h = row_h * (len(items) + 1) + 16
    parts = [
        f'<g id="mm-legend" transform="translate({x:.1f},{y:.1f})">',
        f'<rect x="0" y="0" width="{box_w:.1f}" height="{box_h:.1f}" rx="8" '
        f'fill="#FFFFFF" fill-opacity="0.96" stroke="#CBD5E1" stroke-width="1"/>',
        f'<text x="12" y="{row_h:.1f}" font-size="{font_size + 2}" font-weight="700" '
        f'font-family={_ACTIVE_FONT!r} fill="#1E293B">{title}</text>',
    ]
    for index, item in enumerate(items):
        cy = row_h * (index + 2) - 4
        color = str(item.get("color") or "#94A3B8")
        symbol = str(item.get("symbol") or "")
        if symbol:
            parts.append(
                f'<text x="14" y="{cy:.1f}" font-size="{font_size + 1}" '
                f'font-family={_ACTIVE_FONT!r} fill={color!r}>{symbol}</text>'
            )
        else:
            parts.append(
                f'<rect x="14" y="{cy - font_size + 2:.1f}" width="{font_size}" '
                f'height="{font_size}" rx="3" fill={color!r} stroke="#94A3B8"/>'
            )
        parts.append(
            f'<text x="{font_size + 24}" y="{cy:.1f}" font-size="{font_size}" '
            f'font-family={_ACTIVE_FONT!r} fill="#334155">{item.get("label", "")}</text>'
        )
    parts.append("</g>")
    return "\n".join(parts), box_w, box_h


def _scale_bar_markup(cfg: dict, scale: float, x: float, y: float) -> tuple[str, float]:
    bar = {**DEFAULT_SCALE_BAR, **(cfg or {})}
    if bar.get("show") is False:
        return "", 0.0
    length = _num(bar.get("length"), 0.1) or 0.1
    pixels = max(20.0, length * scale)
    label = str(bar.get("label") or f"{length:g}")
    svg = (
        f'<g id="mm-scalebar" transform="translate({x:.1f},{y:.1f})">'
        f'<path d="M 0 0 L {pixels:.1f} 0" stroke="#334155" stroke-width="1.6"/>'
        f'<path d="M 0 -4 L 0 4 M {pixels:.1f} -4 L {pixels:.1f} 4" stroke="#334155" stroke-width="1.2"/>'
        f'<text x="{pixels / 2:.1f}" y="16" text-anchor="middle" font-size="11" '
        f'font-family={_ACTIVE_FONT!r} fill="#475569">{label}</text></g>'
    )
    return svg, pixels


def _highlight_specs(cfg: dict) -> list[dict]:
    return [item for item in (cfg.get("highlights") or []) if isinstance(item, dict)]


def _group_specs(cfg: dict) -> list[dict]:
    return [item for item in (cfg.get("groups") or []) if isinstance(item, dict)]


def _subtree_ids(doc: MapDocument, root_id: str) -> set[str]:
    for node in doc.root.walk():
        if node.id == root_id:
            return {item.id for item in node.walk()}
    return set()


def _group_for_edge(edge, groups: list[dict], doc: MapDocument) -> dict | None:
    matches: list[tuple[int, dict]] = []
    for group in groups:
        ids = _subtree_ids(doc, str(group.get("root") or ""))
        if edge.child_id not in ids:
            continue
        if str(group.get("scope") or "subtree") == "branch" and edge.child_id != str(group.get("root")):
            continue
        matches.append((len(ids), group))
    if not matches:
        return None
    return min(matches, key=lambda item: item[0])[1]


def _render_rect(doc: MapDocument, result: LayoutResult, cfg: dict,
                 datasets: list[dict], defs: str = "",
                 extra_legend: list[dict] | None = None) -> str:
    labels_cfg = {**DEFAULT_LABELS, **(cfg.get("labels") or {})}
    nodes_cfg = {"show": True, "size": 3.2, "fill": "#1E293B",
                 "stroke": "#0F172A", "leaves": False}
    nodes_cfg.update(cfg.get("nodes") or {})
    extra = result.extra
    left = extra["left"]
    top = extra["top"]
    row_h = extra["row_height"]
    tree_right = extra["tree_right"]
    rows = _leaf_rows(result)
    label_size = float(labels_cfg["size"])
    max_label = max([_text_width(item.node.title, label_size) for item in rows] or [80.0])
    label_gap = float(labels_cfg.get("offset", 8))
    cursor = tree_right + label_gap + (max_label if labels_cfg.get("show") else 0.0) + 12
    track_x: list[float] = []
    for dataset in datasets:
        track_x.append(cursor)
        cursor += _dataset_track_width(dataset) + 8
    tree_left = left - 30
    width = cursor + 30
    height = top * 2 + max(0, len(rows) - 1) * row_h
    scale = float(extra.get("scale") or 1.0)
    legend_items = [*(extra_legend or []), *_legend_entries(datasets)]
    legend_cfg = {**(cfg.get("legend") or {})}
    if legend_items:
        legend_cfg.setdefault("title", "图例")
    if legend_cfg.get("show") is False:
        legend_items = []
    legend_svg, legend_w, legend_h = ("", 0.0, 0.0)
    bottom = 46.0
    if legend_items:
        legend_h = 22.0 * (len(legend_items) + 1) + 16
        bottom = max(bottom, legend_h + 28)
    width = max(width, tree_right + 60.0)
    height += bottom
    legend_svg, legend_w, legend_h = _legend_markup(
        legend_items, legend_cfg, 24.0, height - legend_h - 18.0
    ) if legend_items else ("", 0.0, 0.0)
    scale_pixels = max(20.0, _num((cfg.get("scale_bar") or {}).get("length"), 0.1) * scale)
    scale_svg, _ = _scale_bar_markup(cfg.get("scale_bar") or {}, scale,
                                     max(24.0, width - scale_pixels - 40.0), height - 24.0)

    payload = base64.b64encode(doc_to_json(doc).encode("utf-8")).decode("ascii")
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img">',
        f'<metadata id="{META_ID}"><![CDATA[{payload}]]></metadata>',
        f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{result.background}"/>',
    ]
    if defs:
        parts.append(defs)

    # 分组底色
    for group in _group_specs(cfg):
        fill = str(group.get("fill") or "")
        if not fill:
            continue
        ids = _subtree_ids(doc, str(group.get("root") or ""))
        indices = [index for index, item in enumerate(rows) if item.node.id in ids]
        if not indices:
            continue
        y1 = top + min(indices) * row_h - row_h * 0.45
        y2 = top + max(indices) * row_h + row_h * 0.45
        if str(group.get("fill_scope") or "labels") == "subtree":
            root_item = result.by_id.get(str(group.get("root")))
            x1 = (root_item.x - root_item.w / 2) if root_item else tree_left
        else:
            x1 = tree_right - 4.0
        parts.append(
            f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{max(2.0, width - x1 - 10):.1f}" '
            f'height="{max(2.0, y2 - y1):.1f}" fill="{fill}" '
            f'opacity="{_num(group.get("opacity"), 0.16):.2f}"/>'
        )

    # 高亮带
    for spec in _highlight_specs(cfg):
        target = None
        for item in result.nodes:
            if _matches(item, spec.get("match") or {}):
                target = item
                break
        if target is None:
            continue
        indices = _descendant_leaf_indices(target)
        if not indices:
            continue
        y1 = top + min(indices) * row_h - row_h * 0.45
        y2 = top + max(indices) * row_h + row_h * 0.45
        color = str(spec.get("color") or "#FDE68A")
        opacity = _num(spec.get("opacity"), 0.3)
        parts.append(f'<rect x="{tree_left:.1f}" y="{y1:.1f}" width="{width - tree_left - 10:.1f}" '
                     f'height="{max(2.0, y2 - y1):.1f}" fill="{color}" opacity="{opacity:.2f}"/>')

    # 分支
    parts.append('<g id="mm-edges">')
    groups = _group_specs(cfg)
    for edge in result.edges:
        style = edge.style or EdgeStyle()
        group = _group_for_edge(edge, groups, doc)
        stroke = str(group.get("color") or "") if group else ""
        line_width = _num(group.get("width"), 0.0) if group else 0.0
        dash = f' stroke-dasharray="{style.dasharray}"' if style.dasharray else ""
        parts.append(
            f'<path class="mm-edge" data-parent="{edge.parent_id}" data-child="{edge.child_id}" '
            f'd="{edge.path}" fill="none" stroke="{stroke or style.color or edge.color}" '
            f'stroke-width="{(line_width or (style.width if style.width is not None else edge.width)):.2f}"{dash}/>'
        )
    parts.append('</g>')

    # 内部节点
    parts.append('<g id="mm-nodes">')
    for item in result.nodes:
        is_leaf = bool(item.meta.get("is_leaf"))
        if is_leaf and not nodes_cfg.get("leaves") and not _has_visible_style(item):
            continue
        if not nodes_cfg.get("show", True):
            continue
        parts.append(_node_marker(
            item,
            float(nodes_cfg.get("size", 3.2)) * (1.35 if _has_visible_style(item) else 1.0),
            str(nodes_cfg.get("fill", "#1E293B")),
            str(nodes_cfg.get("stroke", "#0F172A")),
        ))
    parts.append('</g>')

    # 标签
    parts.append('<g id="mm-labels">')
    for item in rows:
        y = item.y + label_size * 0.35
        text = _escape(item.node.title)
        if labels_cfg.get("show"):
            x = item.x + label_gap
            color = item.style.text_color or (item.node.annotations or {}).get("label_color") or \
                (item.node.shape_params.get("label_color") if item.node.shape_params else None)
            parts.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-size="{label_size:.1f}" '
                f'font-family={_ACTIVE_FONT!r} fill="{color or labels_cfg.get("color", "#1E293B")}">{text}</text>'
            )
    if labels_cfg.get("support"):
        for item in result.nodes:
            support = str((item.node.annotations or {}).get("support", ""))
            if support and not item.meta.get("is_leaf"):
                parts.append(
                    f'<text x="{item.x - 4:.1f}" y="{item.y - 5:.1f}" text-anchor="end" '
                    f'font-size="{max(9.0, label_size - 3):.1f}" font-family={_ACTIVE_FONT!r} '
                    f'fill="#64748B">{_escape(support)}</text>'
                )
    parts.append('</g>')

    # 数据集列
    for index, dataset in enumerate(datasets):
        x0 = track_x[index]
        width_track = _dataset_track_width(dataset)
        kind = dataset["type"]
        parts.append(f'<g id="mm-dataset-{index}">')
        parts.append(
            f'<text x="{x0 + width_track / 2:.1f}" y="{top - 16:.1f}" text-anchor="middle" '
            f'font-size="10" font-family={_ACTIVE_FONT!r} fill="#64748B">'
            f'{_escape(dataset["label"])}</text>'
        )
        for item in rows:
            value = _leaf_value(item, dataset)
            if value is None:
                continue
            y = item.y
            if kind == "colorstrip":
                parts.append(f'<rect x="{x0:.1f}" y="{y - row_h * 0.32:.1f}" width="14" '
                             f'height="{row_h * 0.64:.1f}" fill="{_color_for(dataset, value)}"/>')
            elif kind == "heatmap":
                values = value if isinstance(value, list) else [value]
                fields = max(len(dataset["fields"]), len(values))
                cell_w = width_track / max(1, fields)
                for field_index, cell in enumerate(values):
                    parts.append(
                        f'<rect x="{x0 + field_index * cell_w:.1f}" y="{y - row_h * 0.32:.1f}" '
                        f'width="{max(1.0, cell_w - 1):.1f}" height="{row_h * 0.64:.1f}" '
                        f'fill="{_color_for(dataset, cell)}"/>'
                    )
            elif kind == "binary":
                values = value if isinstance(value, list) else [value]
                cell_w = 12.0
                for field_index, cell in enumerate(values):
                    filled = str(cell) in ("1", "true", "True")
                    parts.append(
                        f'<rect x="{x0 + field_index * cell_w:.1f}" y="{y - 5:.1f}" '
                        f'width="10" height="10" fill="{dataset["color"] if filled else "none"}" '
                        f'stroke="{dataset["color"]}" stroke-width="1"/>'
                    )
            elif kind == "simplebar":
                max_value = dataset["max"] or 1.0
                length = max(2.0, min(1.0, _num(value) / max_value) * width_track)
                parts.append(f'<rect x="{x0:.1f}" y="{y - 4:.1f}" width="{length:.1f}" '
                             f'height="8" rx="2" fill="{_color_for(dataset, value)}"/>')
            elif kind == "symbols":
                parts.append(f'<text x="{x0 + 4:.1f}" y="{y + 5:.1f}" font-size="14" '
                             f'font-family={_ACTIVE_FONT!r} fill="{dataset["color"]}">'
                             f'{_escape(_symbol_glyph(value))}</text>')
            elif kind == "text":
                parts.append(f'<text x="{x0:.1f}" y="{y + 4:.1f}" font-size="11" '
                             f'font-family={_ACTIVE_FONT!r} fill="{dataset["color"]}">'
                             f'{_escape(str(value))}</text>')
        parts.append('</g>')

    if scale_svg:
        parts.append(scale_svg)
    if legend_svg:
        parts.append(legend_svg)
    parts.append('</svg>')
    result.width = width
    result.height = height
    return "\n".join(parts)


def _arc_sector(cx: float, cy: float, r1: float, r2: float,
                a1: float, a2: float) -> str:
    if r2 <= r1:
        r1, r2 = r2, r1
    p1 = (cx + math.cos(math.radians(a1)) * r1, cy + math.sin(math.radians(a1)) * r1)
    p2 = (cx + math.cos(math.radians(a2)) * r1, cy + math.sin(math.radians(a2)) * r1)
    p3 = (cx + math.cos(math.radians(a2)) * r2, cy + math.sin(math.radians(a2)) * r2)
    p4 = (cx + math.cos(math.radians(a1)) * r2, cy + math.sin(math.radians(a1)) * r2)
    delta = ((a2 - a1 + 180.0) % 360.0) - 180.0
    large = 1 if abs(delta) > 180.0 else 0
    sweep = 1 if delta > 0 else 0
    return (f"M {p1[0]:.2f} {p1[1]:.2f} A {r1:.2f} {r1:.2f} 0 {large} {sweep} "
            f"{p2[0]:.2f} {p2[1]:.2f} L {p3[0]:.2f} {p3[1]:.2f} "
            f"A {r2:.2f} {r2:.2f} 0 {large} {1 - sweep} {p4[0]:.2f} {p4[1]:.2f} Z")


def _render_polar(doc: MapDocument, result: LayoutResult, cfg: dict,
                  datasets: list[dict], defs: str = "",
                  extra_legend: list[dict] | None = None) -> str:
    labels_cfg = {**DEFAULT_LABELS, **(cfg.get("labels") or {})}
    nodes_cfg = {"show": True, "size": 2.8, "fill": "#1E293B", "stroke": "#0F172A"}
    nodes_cfg.update(cfg.get("nodes") or {})
    extra = result.extra
    center = extra["center"]
    cx, cy = center
    rows = _leaf_rows(result)
    leaf_ids = extra.get("leaf_ids") or []
    step = float(extra.get("angle_step") or (360.0 / max(1, len(rows))))
    label_size = float(labels_cfg["size"])
    label_gap = float(labels_cfg.get("offset", 8))
    max_radius = max([item.meta.get("radius", 0.0) for item in rows] or [0.0])
    max_label = max([_text_width(item.node.title, label_size) for item in rows] or [80.0])
    label_outer = max_radius + label_gap + (max_label if labels_cfg.get("show") else 0.0)
    cursor = label_outer + 12 if labels_cfg.get("show") else max_radius + 12
    track_radii: list[float] = []
    for dataset in datasets:
        track_radii.append(cursor)
        kind = dataset["type"]
        if kind == "colorstrip":
            cursor += 14
        elif kind in ("heatmap", "binary"):
            fields = len(dataset["fields"]) or max(
                [len(v) for v in dataset["values"].values() if isinstance(v, list)] or [1])
            cursor += fields * 8 + 6
        elif kind == "simplebar":
            cursor += 54
        elif kind == "symbols":
            cursor += 20
        else:
            cursor += 34
    max_outer = cursor + 20
    # 按实际扇形/整圆范围收紧画布，避免扇形布局出现大量空白或被裁切
    margin = 90.0
    sample_angles: list[float] = []
    for item in rows:
        angle = float(item.meta.get("angle", 0.0))
        sample_angles.extend([angle - step * 0.5, angle + step * 0.5])
    xs = [cx + math.cos(math.radians(a)) * max_outer for a in sample_angles] or [cx]
    ys = [cy + math.sin(math.radians(a)) * max_outer for a in sample_angles] or [cy]
    min_x, max_x = min([cx, *xs]) - margin, max([cx, *xs]) + margin
    min_y, max_y = min([cy, *ys]) - margin, max([cy, *ys]) + margin
    shift_x, shift_y = -min_x, -min_y
    center = (cx + shift_x, cy + shift_y)
    for item in result.nodes:
        item.x += shift_x
        item.y += shift_y
    cx, cy = center
    layout_width = max_x - min_x
    layout_height = max_y - min_y
    # 分支路径也要平移（重新生成）
    edges: list[LaidEdge] = []
    for item in result.nodes:
        for child in item.meta.get("children") or []:
            pr = item.meta.get("radius", 0.0)
            pa = item.meta.get("angle", 0.0)
            ca = child.meta.get("angle", 0.0)
            style = _branch_style(child.node, child.depth, cfg)
            if pr < 1:
                path = f"M {item.x:.1f} {item.y:.1f} L {child.x:.1f} {child.y:.1f}"
            else:
                xa = cx + math.cos(math.radians(ca)) * pr
                ya = cy + math.sin(math.radians(ca)) * pr
                delta = ((ca - pa + 180.0) % 360.0) - 180.0
                large = 1 if abs(delta) > 180 else 0
                sweep = 1 if delta > 0 else 0
                path = (f"M {item.x:.1f} {item.y:.1f} A {pr:.1f} {pr:.1f} 0 {large} {sweep} "
                        f"{xa:.1f} {ya:.1f} L {child.x:.1f} {child.y:.1f}")
            edge = LaidEdge(item.node.id, child.node.id, path,
                            style.get("color", DEFAULT_BRANCH["color"]),
                            float(style.get("width", 1.6)))
            edge.style = EdgeStyle(color=style.get("color"), width=float(style.get("width", 1.6)),
                                   dasharray=str(style.get("dasharray") or ""))
            edges.append(edge)
    result.edges = edges

    result.extra["center"] = center
    width, height = layout_width, layout_height
    legend_items = [*(extra_legend or []), *_legend_entries(datasets)]
    legend_cfg = {**(cfg.get("legend") or {})}
    if legend_cfg.get("show") is False:
        legend_items = []
    legend_svg, _, _ = _legend_markup(
        legend_items, legend_cfg, 20.0, height - 24.0 * (len(legend_items) + 1) - 24.0
    ) if legend_items else ("", 0.0, 0.0)
    scale = float(extra.get("scale") or 1.0)
    scale_svg, _ = _scale_bar_markup(cfg.get("scale_bar") or {}, scale,
                                     max(40.0, width - 230.0), height - 40.0)
    payload = base64.b64encode(doc_to_json(doc).encode("utf-8")).decode("ascii")
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" role="img">',
        f'<metadata id="{META_ID}"><![CDATA[{payload}]]></metadata>',
        f'<rect x="0" y="0" width="{width:.0f}" height="{height:.0f}" fill="{result.background}"/>',
    ]
    if defs:
        parts.append(defs)

    # 分组扇环
    leaf_angles_all = sorted(
        result.by_id[leaf_id].meta.get("angle", 0.0)
        for leaf_id in (extra.get("leaf_ids") or []) if leaf_id in result.by_id
    )
    for group in _group_specs(cfg):
        fill = str(group.get("fill") or "")
        if not fill or not leaf_angles_all:
            continue
        root_item = result.by_id.get(str(group.get("root") or ""))
        if root_item is None:
            continue
        ids = _subtree_ids(doc, str(group.get("root") or ""))
        indices = [index for index, item in enumerate(rows) if item.node.id in ids]
        if not indices:
            continue
        a1 = leaf_angles_all[min(indices)] - step * 0.45
        a2 = leaf_angles_all[max(indices)] + step * 0.45
        if str(group.get("fill_scope") or "labels") == "subtree":
            r1 = max(4.0, float(root_item.meta.get("radius", 0.0)))
        else:
            r1 = max_outer - 85.0
        parts.append(
            f'<path d="{_arc_sector(cx, cy, r1, max_outer, a1, a2)}" '
            f'fill="{fill}" opacity="{_num(group.get("opacity"), 0.16):.2f}"/>'
        )

    # 高亮扇环
    for spec in _highlight_specs(cfg):
        target = None
        for item in result.nodes:
            if _matches(item, spec.get("match") or {}):
                target = item
                break
        if target is None:
            continue
        indices = _descendant_leaf_indices(target)
        if not indices:
            continue
        leaf_angles = sorted(
            result.by_id[leaf_id].meta.get("angle", 0.0)
            for leaf_id in (extra.get("leaf_ids") or []) if leaf_id in result.by_id
        )
        if not leaf_angles:
            continue
        a1 = leaf_angles[min(indices)] - step * 0.45
        a2 = leaf_angles[max(indices)] + step * 0.45
        r1 = max(4.0, target.meta.get("radius", 0.0))
        parts.append(f'<path d="{_arc_sector(cx, cy, r1, max_outer, a1, a2)}" '
                     f'fill="{spec.get("color", "#FDE68A")}" opacity="{_num(spec.get("opacity"), 0.25):.2f}"/>')

    parts.append('<g id="mm-edges">')
    groups = _group_specs(cfg)
    for edge in result.edges:
        style = edge.style or EdgeStyle()
        group = _group_for_edge(edge, groups, doc)
        stroke = str(group.get("color") or "") if group else ""
        line_width = _num(group.get("width"), 0.0) if group else 0.0
        dash = f' stroke-dasharray="{style.dasharray}"' if style.dasharray else ""
        parts.append(
            f'<path class="mm-edge" data-parent="{edge.parent_id}" data-child="{edge.child_id}" '
            f'd="{edge.path}" fill="none" stroke="{stroke or style.color or edge.color}" '
            f'stroke-width="{(line_width or (style.width if style.width is not None else edge.width)):.2f}"{dash}/>'
        )
    parts.append('</g>')

    parts.append('<g id="mm-nodes">')
    if nodes_cfg.get("show", True):
        for item in result.nodes:
            if item.meta.get("is_leaf") and not _has_visible_style(item):
                continue
            parts.append(_node_marker(
                item,
                float(nodes_cfg.get("size", 2.8)) * (1.35 if _has_visible_style(item) else 1.0),
                str(nodes_cfg.get("fill", "#1E293B")),
                str(nodes_cfg.get("stroke", "#0F172A")),
            ))
    parts.append('</g>')

    # 标签（沿半径方向）
    parts.append('<g id="mm-labels">')
    if labels_cfg.get("show"):
        for item in rows:
            angle = float(item.meta.get("angle", 0.0))
            r = float(item.meta.get("radius", 0.0)) + label_gap
            x = cx + math.cos(math.radians(angle)) * r
            y = cy + math.sin(math.radians(angle)) * r
            anchor = "start"
            rotation = angle
            if labels_cfg.get("rotation", "radial") == "radial":
                if angle > 90 or angle < -90:
                    rotation += 180
                    anchor = "end"
                parts.append(
                    f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="{anchor}" '
                    f'font-size="{label_size:.1f}" font-family={_ACTIVE_FONT!r} '
                    f'fill="{item.style.text_color or (item.node.annotations or {}).get("label_color") or labels_cfg.get("color", "#1E293B")}" '
                    f'transform="rotate({rotation:.1f} {x:.1f} {y:.1f})">'
                    f'{_escape(item.node.title)}</text>'
                )
            else:
                anchor = "start" if -90 <= angle <= 90 else "end"
                parts.append(
                    f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="{anchor}" '
                    f'font-size="{label_size:.1f}" font-family={_ACTIVE_FONT!r} '
                    f'fill="{item.style.text_color or (item.node.annotations or {}).get("label_color") or labels_cfg.get("color", "#1E293B")}">'
                    f'{_escape(item.node.title)}</text>'
                )
    if labels_cfg.get("support"):
        for item in result.nodes:
            support = str((item.node.annotations or {}).get("support", ""))
            if support and not item.meta.get("is_leaf"):
                angle = float(item.meta.get("angle", 0.0))
                r = float(item.meta.get("radius", 0.0))
                x = cx + math.cos(math.radians(angle)) * r
                y = cy + math.sin(math.radians(angle)) * r
                parts.append(f'<text x="{x:.1f}" y="{y - 4:.1f}" text-anchor="middle" '
                             f'font-size="9" font-family={_ACTIVE_FONT!r} fill="#64748B">'
                             f'{_escape(support)}</text>')
    parts.append('</g>')

    # 数据集环
    for index, dataset in enumerate(datasets):
        r0 = track_radii[index]
        kind = dataset["type"]
        parts.append(f'<g id="mm-dataset-{index}">')
        for item in rows:
            value = _leaf_value(item, dataset)
            if value is None:
                continue
            angle = float(item.meta.get("angle", 0.0))
            half = step * 0.42
            if kind == "colorstrip":
                parts.append(f'<path d="{_arc_sector(cx, cy, r0, r0 + 12, angle - half, angle + half)}" '
                             f'fill="{_color_for(dataset, value)}"/>')
            elif kind == "heatmap":
                values = value if isinstance(value, list) else [value]
                fields = max(len(dataset["fields"]), len(values))
                for field_index, cell in enumerate(values):
                    r1 = r0 + field_index * 8
                    parts.append(f'<path d="{_arc_sector(cx, cy, r1, r1 + 7, angle - half, angle + half)}" '
                                 f'fill="{_color_for(dataset, cell)}"/>')
            elif kind == "binary":
                values = value if isinstance(value, list) else [value]
                for field_index, cell in enumerate(values):
                    r1 = r0 + field_index * 8
                    filled = str(cell) in ("1", "true", "True")
                    parts.append(f'<path d="{_arc_sector(cx, cy, r1, r1 + 7, angle - half, angle + half)}" '
                                 f'fill="{dataset["color"] if filled else "none"}" '
                                 f'stroke="{dataset["color"]}" stroke-width="0.6"/>')
            elif kind == "simplebar":
                max_value = dataset["max"] or 1.0
                length = max(2.0, min(1.0, _num(value) / max_value) * 50.0)
                parts.append(f'<path d="{_arc_sector(cx, cy, r0, r0 + length, angle - half * 0.5, angle + half * 0.5)}" '
                             f'fill="{_color_for(dataset, value)}"/>')
            elif kind == "symbols":
                x = cx + math.cos(math.radians(angle)) * (r0 + 10)
                y = cy + math.sin(math.radians(angle)) * (r0 + 10)
                parts.append(f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" font-size="12" '
                             f'font-family={_ACTIVE_FONT!r} fill="{dataset["color"]}">'
                             f'{_escape(_symbol_glyph(value))}</text>')
            elif kind == "text":
                x = cx + math.cos(math.radians(angle)) * (r0 + 4)
                y = cy + math.sin(math.radians(angle)) * (r0 + 4)
                parts.append(f'<text x="{x:.1f}" y="{y + 3:.1f}" font-size="10" '
                             f'font-family={_ACTIVE_FONT!r} fill="{dataset["color"]}" '
                             f'transform="rotate({angle:.1f} {x:.1f} {y:.1f})">'
                             f'{_escape(str(value))}</text>')
        parts.append('</g>')

    if scale_svg:
        parts.append(scale_svg)
    if legend_svg:
        parts.append(legend_svg)
    parts.append('</svg>')
    result.width = width
    result.height = height
    return "\n".join(parts)


def render_itol_svg(doc: MapDocument, result: LayoutResult, manager) -> str:
    global _ACTIVE_FONT
    _ACTIVE_FONT = fonts.doc_css(doc)
    cfg = manager.phylo_config()
    if result.background == "#ffffff" and cfg.get("background"):
        result.background = str(cfg["background"])
    datasets = load_datasets(doc, cfg)
    defs = str(cfg.get("defs") or "")
    theme_defs = manager.svg_defs() if hasattr(manager, "svg_defs") else ""
    defs = (theme_defs + defs) if theme_defs else defs
    extra_legend = list(result.legend or [])
    layout = str(result.extra.get("layout") or "rectangular")
    if layout == "rectangular":
        return _render_rect(doc, result, cfg, datasets, defs, extra_legend)
    return _render_polar(doc, result, cfg, datasets, defs, extra_legend)


def _escape(text: Any) -> str:
    import html

    return html.escape(str(text))

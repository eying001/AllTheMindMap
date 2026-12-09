"""主流思维导图布局：逻辑图、组织图、鱼骨图、时间轴、气泡图、括号图、矩阵图。"""
from __future__ import annotations

import math

from .images import display_size
from .layout import DEPTH_SIZES, LaidEdge, LaidNode, LayoutResult, char_units, finalize, layout, wrap_text
from .model import MindNode
from .shapes import node_box


def _measure(node: MindNode, depth: int, gap_x: float, gap_y: float) -> LaidNode:
    size = int(node.font_size) if node.font_size and node.font_size > 0 else DEPTH_SIZES[min(depth, len(DEPTH_SIZES) - 1)]
    lines = wrap_text(node.title, max_units=19 if depth == 0 else 16)
    max_units = max(char_units(line) for line in lines)
    w = max([60.0, max_units * size + 26.0, 150.0 if depth == 0 else 0.0])
    text_h = len(lines) * (size + 5)
    h = max(30.0, text_h + 14.0)
    image_shape = str(getattr(node, "shape", "") or "").lower() == "image"
    image_w, image_h = ((0.0, 0.0) if image_shape else
                        display_size(getattr(node, "image", None)))
    if image_w and image_h:
        w = max(w, image_w + 22.0)
        h = max(h, text_h + image_h + 18.0)
    w, h = node_box(node, None, w, h)
    if image_w and image_h:
        w = max(w, image_w + 22.0)
        h = max(h, text_h + image_h + 18.0)
    laid = LaidNode(node=node, depth=depth, side=0, w=w, h=h, lines=lines,
                    font_size=size, image_w=image_w, image_h=image_h, text_h=text_h)
    children = [_measure(child, depth + 1, gap_x, gap_y) for child in node.children]
    laid._children = children  # type: ignore[attr-defined]
    laid.subtree_h = max(h, sum(c.subtree_h for c in children) + gap_y * max(0, len(children) - 1))
    laid._subtree_w = max(  # type: ignore[attr-defined]
        w, sum(getattr(c, "_subtree_w", c.w) for c in children) + gap_x * max(0, len(children) - 1)
    )
    laid.meta["children_count"] = len(children)
    return laid


def _all(laid: LaidNode) -> list[LaidNode]:
    items = [laid]
    for child in getattr(laid, "_children", []):
        items.extend(_all(child))
    return items


def _result(root: MindNode, laid: LaidNode, routing: str = "bezier") -> LayoutResult:
    items = _all(laid)
    return finalize(LayoutResult(
        nodes=items, edges=[], width=1.0, height=1.0,
        by_id={item.node.id: item for item in items},
    ), routing)


def _place_side(laid: LaidNode, cx: float, cy: float, side: int, gap_x: float, gap_y: float) -> None:
    laid.x, laid.y, laid.side = cx, cy, side
    children = getattr(laid, "_children", [])
    total = sum(c.subtree_h for c in children) + gap_y * max(0, len(children) - 1)
    cursor = cy - total / 2
    for child in children:
        child_cy = cursor + child.subtree_h / 2
        child_cx = cx + side * (laid.w / 2 + gap_x + child.w / 2)
        _place_side(child, child_cx, child_cy, side, gap_x, gap_y)
        cursor += child.subtree_h + gap_y


def _place_org(laid: LaidNode, cx: float, cy: float, gap_x: float, gap_y: float) -> None:
    laid.x, laid.y, laid.side = cx, cy, 0
    children = getattr(laid, "_children", [])
    widths = [getattr(c, "_subtree_w", c.w) for c in children]
    total = sum(widths) + gap_x * max(0, len(children) - 1)
    cursor = cx - total / 2
    for child, width in zip(children, widths):
        child_cx = cursor + width / 2
        child_cy = cy + laid.h / 2 + gap_y + child.h / 2
        _place_org(child, child_cx, child_cy, gap_x, gap_y)
        cursor += width + gap_x


def _place_free(laid: LaidNode, cx: float, cy: float, gap_x: float, gap_y: float,
                direction: int = 1) -> None:
    laid.x, laid.y, laid.side = cx, cy, direction
    children = getattr(laid, "_children", [])
    total = sum(c.subtree_h for c in children) + gap_y * max(0, len(children) - 1)
    cursor = cy - total / 2
    for child in children:
        child_cx = cx + direction * (laid.w / 2 + gap_x + child.w / 2)
        child_cy = cursor + child.subtree_h / 2
        _place_free(child, child_cx, child_cy, gap_x, gap_y, direction)
        cursor += child.subtree_h + gap_y


def layout_logic(root: MindNode, side: int = 1, gap_x: float = 70.0, gap_y: float = 18.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    _place_side(laid, 0.0, 0.0, side, gap_x, gap_y)
    return _result(root, laid)


def layout_org(root: MindNode, gap_x: float = 50.0, gap_y: float = 54.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    _place_org(laid, 0.0, 0.0, gap_x, gap_y)
    return _result(root, laid, "orthogonal")


def layout_timeline(root: MindNode, gap_x: float = 90.0, gap_y: float = 72.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    children = getattr(laid, "_children", [])
    laid.x, laid.y = 0.0, 0.0
    x = laid.w / 2 + gap_x
    for index, child in enumerate(children):
        y = (-1 if index % 2 == 0 else 1) * (gap_y + 46)
        child.x, child.y = x + child.w / 2, y
        child.side = 1
        _place_free(child, child.x, child.y, gap_x, gap_y * 0.75, 1)
        x += child.w + gap_x + 18
    result = _result(root, laid, "orthogonal")
    if children:
        root_item = result.by_id[root.id]
        axis_y = root_item.y
        start_x = root_item.x + root_item.w / 2
        end_x = result.by_id[children[-1].node.id].x
        edges = [LaidEdge(root.id, children[-1].node.id,
                          f"M {start_x:.1f} {axis_y:.1f} L {end_x:.1f} {axis_y:.1f}",
                          "#94A3B8", 1.8)]
        for child in children:
            child_item = result.by_id[child.node.id]
            edges.append(LaidEdge(
                root.id, child.node.id,
                f"M {child_item.x:.1f} {axis_y:.1f} L {child_item.x:.1f} {child_item.y - child_item.h / 2:.1f}",
                "#94A3B8", 1.6,
            ))
        result.edges = edges
        result.extra["skip_finalize"] = True
    return result


def layout_fishbone(root: MindNode, gap_x: float = 80.0, gap_y: float = 60.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    children = getattr(laid, "_children", [])
    laid.x, laid.y = 0.0, 0.0
    spine_start = laid.x + laid.w / 2
    attach_points: list[float] = []
    x = spine_start + 150
    for index, child in enumerate(children):
        direction = -1 if index % 2 == 0 else 1
        attach = x
        attach_points.append(attach)
        child.x = attach + 120
        child.y = direction * (105 + (index // 2) * 20)
        child.side = 1
        _place_free(child, child.x, child.y, gap_x, gap_y, 1)
        x += 170
    result = _result(root, laid, "bezier")
    if children:
        root_item = result.by_id[root.id]
        spine_y = root_item.y
        edges = [LaidEdge(root.id, children[-1].node.id,
                          f"M {root_item.x + root_item.w / 2:.1f} {spine_y:.1f} L {x - 60:.1f} {spine_y:.1f}",
                          "#64748B", 2.0)]
        for child in children:
            child_item = result.by_id[child.node.id]
            attach = child_item.x - 120
            edges.append(LaidEdge(
                root.id, child.node.id,
                f"M {attach:.1f} {spine_y:.1f} L {child_item.x - child_item.w / 2:.1f} {child_item.y:.1f}",
                "#64748B", 1.8,
            ))
        result.edges = edges
        result.extra["skip_finalize"] = True
    return result


def layout_bubble(root: MindNode, radius: float = 240.0, gap_x: float = 60.0,
                  gap_y: float = 30.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    children = getattr(laid, "_children", [])
    laid.x, laid.y = 0.0, 0.0
    for index, child in enumerate(children):
        angle = -math.pi / 2 + index * 2 * math.pi / max(1, len(children))
        cx = math.cos(angle) * radius
        cy = math.sin(angle) * radius
        child.side = 1 if cx >= 0 else -1
        child.x, child.y = cx, cy
        grandchildren = getattr(child, "_children", [])
        for sub_index, grand in enumerate(grandchildren):
            sub_angle = angle + (sub_index - (len(grandchildren) - 1) / 2) * 0.35
            grand.x = cx + math.cos(sub_angle) * (child.w / 2 + gap_x + grand.w / 2)
            grand.y = cy + math.sin(sub_angle) * (child.h / 2 + gap_y + grand.h / 2)
            grand.side = 1 if grand.x >= cx else -1
    return _result(root, laid, "bezier")


def layout_brace(root: MindNode, gap_x: float = 58.0, gap_y: float = 14.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    _place_side(laid, 0.0, 0.0, 1, gap_x * 0.75, gap_y)
    return _result(root, laid, "orthogonal")


def layout_matrix(root: MindNode, gap_x: float = 70.0, gap_y: float = 38.0) -> LayoutResult:
    laid = _measure(root, 0, gap_x, gap_y)
    children = getattr(laid, "_children", [])
    laid.x, laid.y = 0.0, 0.0
    columns = max(2, min(3, int(math.ceil(math.sqrt(max(1, len(children)))))))
    cell_w = max([getattr(c, "_subtree_w", c.w) for c in children] + [180])
    cell_h = max([c.subtree_h for c in children] + [90])
    origin_x = laid.w / 2 + gap_x
    rows = math.ceil(len(children) / columns)
    for index, child in enumerate(children):
        col = index % columns
        row = index // columns
        child.x = origin_x + col * (cell_w + gap_x) + cell_w / 2
        child.y = (row - (rows - 1) / 2) * (cell_h + gap_y)
        child.side = 1
        _place_free(child, child.x, child.y, gap_x * 0.6, gap_y * 0.7, 1)
    return _result(root, laid, "orthogonal")


LAYOUTS = {
    "mindmap": ("思维导图", "智慧中心 / 左右发散"),
    "logic-right": ("逻辑图 · 向右", "根节点在左，逐级向右展开"),
    "logic-left": ("逻辑图 · 向左", "根节点在右，逐级向左展开"),
    "org-chart": ("组织架构图", "根节点在上，逐级向下"),
    "fishbone": ("鱼骨图", "主干两侧交替展开原因/结果"),
    "timeline": ("时间轴", "一级节点沿水平时间线排列"),
    "bubble": ("气泡图", "围绕中心主题环形展开"),
    "brace": ("括号图", "整体与部分逐级缩进"),
    "matrix": ("矩阵图", "一级节点按网格排列"),
}


def layout_document(doc) -> LayoutResult:
    kind = str(doc.meta.get("layout_type") or "mindmap").lower()
    root = doc.root
    if kind == "logic-right":
        return layout_logic(root, 1)
    if kind == "logic-left":
        return layout_logic(root, -1)
    if kind == "org-chart":
        return layout_org(root)
    if kind == "fishbone":
        return layout_fishbone(root)
    if kind == "timeline":
        return layout_timeline(root)
    if kind == "bubble":
        return layout_bubble(root)
    if kind == "brace":
        return layout_brace(root)
    if kind == "matrix":
        return layout_matrix(root)
    return layout(root)

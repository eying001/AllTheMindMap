"""思维导图自动布局：中心辐射、左右分支、贝塞尔连线。"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import images, shapes
from .model import MindNode
from .plugins.api import EdgeStyle, NodeStyle

DEPTH_FILLS = ["#2F5597", "#E8F1FF", "#FFE9E6", "#E7F6E7", "#FFF3D9", "#F0E9FF", "#E6F7F7"]
DEPTH_BORDERS = ["#1F3A68", "#5B8FD9", "#E07B6A", "#63A96B", "#D6A23C", "#9279CE", "#4DA8A8"]
DEPTH_SIZES = [20, 15, 13, 12, 12, 11]


def char_units(value: str) -> float:
    return sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in value)


def _ellipsize(value: str, max_units: float) -> str:
    kept = ""
    units = 0.0
    for ch in value:
        u = char_units(ch)
        if units + u > max_units:
            break
        kept += ch
        units += u
    return kept.rstrip() + "…"


def wrap_text(value: str, max_units: float = 17.0, max_lines: int = 6) -> list[str]:
    value = " ".join((value or "").split())
    if not value:
        return [""]
    lines: list[str] = []
    current = ""
    units = 0.0
    for ch in value:
        u = char_units(ch)
        if units + u > max_units and current:
            lines.append(current)
            current = ch
            units = u
        else:
            current += ch
            units += u
    if current:
        lines.append(current)
    if len(lines) <= max_lines:
        return lines
    # 超出最大行数时，把剩余文字合并到最后一行并加省略号，而不是直接丢弃
    kept = lines[: max_lines - 1]
    kept.append(_ellipsize("".join(lines[max_lines - 1:]), max_units - 1))
    return kept


@dataclass
class LaidNode:
    node: MindNode
    depth: int
    side: int
    w: float
    h: float
    x: float = 0.0
    y: float = 0.0
    lines: list[str] = field(default_factory=list)
    font_size: int = 13
    subtree_h: float = 0.0
    #: 节点图片显示尺寸（不含文字区域）
    image_w: float = 0.0
    image_h: float = 0.0
    text_h: float = 0.0
    #: 自动布局位置（不含手动偏移），供 finalize 反复计算
    base_x: float = 0.0
    base_y: float = 0.0
    #: 主题插件的样式覆盖，优先级高于节点自身颜色与层级默认色
    style: NodeStyle = field(default_factory=NodeStyle)
    #: 布局引擎附加信息（进化树的角度、半径、叶序号等）
    meta: dict = field(default_factory=dict)

    @property
    def fill(self) -> str:
        return (self.node.fill or self.style.fill
                or DEPTH_FILLS[min(self.depth, len(DEPTH_FILLS) - 1)])

    @property
    def border(self) -> str:
        return (self.node.border or self.style.border
                or DEPTH_BORDERS[min(self.depth, len(DEPTH_BORDERS) - 1)])

    @property
    def text_color(self) -> str:
        if self.node.text_color:
            return self.node.text_color
        if self.style.text_color:
            return self.style.text_color
        return "#FFFFFF" if self.depth == 0 and not self.node.fill else "#22303F"

    @property
    def rect(self) -> tuple[float, float, float, float]:
        return (self.x - self.w / 2, self.y - self.h / 2, self.w, self.h)


@dataclass
class LaidEdge:
    parent_id: str
    child_id: str
    path: str
    color: str
    width: float
    #: 主题插件对该连线的附加样式（分支标签、颜色等）
    style: EdgeStyle | None = None


@dataclass
class LayoutResult:
    nodes: list[LaidNode]
    edges: list[LaidEdge]
    width: float
    height: float
    by_id: dict[str, LaidNode] = field(default_factory=dict)
    #: 画布背景色，主题插件可覆盖
    background: str = "#ffffff"
    #: 插件附加数据（如布局参数、圆心），核心渲染不读取
    extra: dict = field(default_factory=dict)
    #: 插件提供的图例条目：{"label":..., "color":..., "symbol":...}
    legend: list[dict] = field(default_factory=list)


def layout(root: MindNode, gap_x: float = 66.0, gap_y: float = 20.0,
           edge_routing: str = "bezier") -> LayoutResult:
    node_map: dict[str, LaidNode] = {}

    def measure(node: MindNode, depth: int) -> LaidNode:
        size = (int(node.font_size) if node.font_size and node.font_size > 0
                else DEPTH_SIZES[min(depth, len(DEPTH_SIZES) - 1)])
        lines = wrap_text(node.title, max_units=19 if depth == 0 else 16)
        max_units = max(char_units(line) for line in lines)
        w = max([60.0, max_units * size + 26.0, 150.0 if depth == 0 else 0.0])
        text_h = len(lines) * (size + 5)
        h = max(30.0, text_h + 14.0)
        image_w, image_h = images.display_size(getattr(node, "image", None))
        if image_w and image_h:
            w = max(w, image_w + 22.0)
            h = max(h, text_h + image_h + 18.0)
        w, h = shapes.node_box(node, None, w, h)
        if image_w and image_h:
            # 显式宽高不能小于图片，否则图片会溢出节点边框
            w = max(w, image_w + 22.0)
            h = max(h, text_h + image_h + 18.0)
        laid = LaidNode(node=node, depth=depth, side=0, w=w, h=h,
                        lines=lines, font_size=size,
                        image_w=image_w, image_h=image_h, text_h=text_h)
        node_map[node.id] = laid
        child_items = [measure(c, depth + 1) for c in node.children]
        total = sum(c.subtree_h for c in child_items) + gap_y * max(0, len(child_items) - 1)
        laid.subtree_h = max(h, total)
        laid._children = child_items  # type: ignore[attr-defined]
        return laid

    root_laid = measure(root, 0)

    def place_group(children: list[LaidNode], anchor_x: float, anchor_y: float,
                    side: int, depth: int) -> None:
        if not children:
            return
        total = sum(c.subtree_h for c in children) + gap_y * (len(children) - 1)
        cursor = anchor_y - total / 2
        for child in children:
            cy = cursor + child.subtree_h / 2
            cx = anchor_x + side * (root_laid.w / 2 if depth == 1 else 0) + side * (
                (0 if depth == 1 else 0) + gap_x + child.w / 2)
            place(child, cx, cy, side, depth)
            cursor += child.subtree_h + gap_y

    def place(laid: LaidNode, cx: float, cy: float, side: int, depth: int) -> None:
        laid.x, laid.y = cx, cy
        laid.side = side
        children: list[LaidNode] = getattr(laid, "_children", [])
        if not children:
            return
        # 非根节点：子节点全部朝同一侧展开；以自身宽度为锚点
        x_anchor = cx + side * (laid.w / 2)
        total = sum(c.subtree_h for c in children) + gap_y * (len(children) - 1)
        cursor = cy - total / 2
        for child in children:
            child_cy = cursor + child.subtree_h / 2
            child_cx = x_anchor + side * (gap_x + child.w / 2)
            place(child, child_cx, child_cy, side, depth + 1)
            cursor += child.subtree_h + gap_y

    root_laid.x = root_laid.y = 0.0
    root_children: list[LaidNode] = getattr(root_laid, "_children", [])
    right, left = [], []
    for i, child in enumerate(root_children):
        explicit = child.node.side.lower()
        target = right if explicit == "right" or (explicit not in ("left", "right") and i % 2 == 0) else left
        target.append(child)
    place_group(right, 0, 0, 1, 1)
    place_group(left, 0, 0, -1, 1)

    all_laid = list(node_map.values())
    for laid in all_laid:
        laid.base_x, laid.base_y = laid.x, laid.y
        laid._base_ready = True  # type: ignore[attr-defined]

    result = LayoutResult(
        nodes=all_laid, edges=[],
        width=1.0, height=1.0,
        by_id={l.node.id: l for l in all_laid},
    )
    return finalize(result, edge_routing)


def _inline_shape(item: LaidNode) -> bool:
    shape = str(getattr(item.node, "shape", "") or getattr(item.style, "shape", "")).lower()
    return shape in {"none", "text"}


def edge_path(parent: LaidNode, child: LaidNode, routing: str = "bezier") -> str:
    """按当前节点矩形生成连线路径；支持贝塞尔与直角折线。"""
    child_inline = _inline_shape(child)
    parent_inline = _inline_shape(parent)
    if child_inline or parent_inline:
        side = child.side or (1 if child.x >= parent.x else -1)
        sx = parent.x + (0 if parent_inline else side * parent.w / 2)
        sy = parent.y + (parent.h / 2 if parent_inline else 0)
        ex = child.x if child_inline else child.x - side * child.w / 2
        ey = child.y + (child.h / 2 if child_inline else 0)
        bend = (ex - sx) * 0.55
        return (f"M {sx:.1f} {sy:.1f} C {sx + bend:.1f} {sy:.1f}, "
                f"{ex - bend:.1f} {ey:.1f}, {ex:.1f} {ey:.1f}")
    if routing == "orthogonal":
        if abs(child.x - parent.x) >= abs(child.y - parent.y):
            side = 1 if child.x >= parent.x else -1
            sx = parent.x + side * parent.w / 2
            ex = child.x - side * child.w / 2
            if abs(child.y - parent.y) < 1.5:
                return f"M {sx:.1f} {parent.y:.1f} L {ex:.1f} {child.y:.1f}"
            mx = (sx + ex) / 2
            return (f"M {sx:.1f} {parent.y:.1f} L {mx:.1f} {parent.y:.1f} "
                    f"L {mx:.1f} {child.y:.1f} L {ex:.1f} {child.y:.1f}")
        side = 1 if child.y >= parent.y else -1
        sy = parent.y + side * parent.h / 2
        ey = child.y - side * child.h / 2
        my = (sy + ey) / 2
        return (f"M {parent.x:.1f} {sy:.1f} L {parent.x:.1f} {my:.1f} "
                f"L {child.x:.1f} {my:.1f} L {child.x:.1f} {ey:.1f}")

    side = child.side or (1 if child.x >= parent.x else -1)
    sx = parent.x + side * parent.w / 2
    sy = parent.y
    ex = child.x - side * child.w / 2
    ey = child.y
    bend = (ex - sx) * 0.55
    return (f"M {sx:.1f} {sy:.1f} C {sx + bend:.1f} {sy:.1f}, "
            f"{ex - bend:.1f} {ey:.1f}, {ex:.1f} {ey:.1f}")


def finalize(result: LayoutResult, edge_routing: str = "bezier") -> LayoutResult:
    """应用节点形状尺寸/手动偏移，重算画布边界与全部连线。

    可重复调用：节点位置始终由 ``base_x/base_y + offset`` 得到，
    因此主题插件、拖拽或尺寸修改后再次渲染不会累积位移。
    """
    routing = "orthogonal" if str(edge_routing).lower() == "orthogonal" else "bezier"
    items = result.nodes
    if not items:
        return result

    for item in items:
        if not getattr(item, "_base_ready", False):
            item.base_x, item.base_y = item.x, item.y
            item._base_ready = True  # type: ignore[attr-defined]
        item.w, item.h = shapes.node_box(item.node, item.style, item.w, item.h)
        item.x = item.base_x + float(item.node.offset_x or 0.0)
        item.y = item.base_y + float(item.node.offset_y or 0.0)

    pad = 48.0
    min_x = min(item.x - item.w / 2 for item in items) - pad
    min_y = min(item.y - item.h / 2 for item in items) - pad
    max_x = max(item.x + item.w / 2 for item in items) + pad
    max_y = max(item.y + item.h / 2 for item in items) + pad
    dx, dy = -min_x, -min_y
    for item in items:
        item.x += dx
        item.y += dy

    edges: list[LaidEdge] = []
    for item in items:
        for child in getattr(item, "_children", []):
            edges.append(LaidEdge(
                item.node.id, child.node.id,
                edge_path(item, child, routing),
                item.border, max(1.6, 3.4 - item.depth * 0.35),
            ))
    result.edges = edges
    result.width = max(1.0, max_x - min_x)
    result.height = max(1.0, max_y - min_y)
    result.extra["edge_routing"] = routing
    return result

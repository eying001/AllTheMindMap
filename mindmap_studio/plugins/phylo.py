"""进化树（Newick）解析、环形/扇形布局与诊断。

本模块由 ``type: "phylo"`` 插件调用，普通思维导图不受影响。
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from ..model import MapDocument, MindNode

_DELIMS = set("(),:;[]")


def _hex(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    if len(color) == 3:
        color = "".join(ch * 2 for ch in color)
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def heat_color(value: float) -> str:
    """把 0~1 热力值映射为蓝→黄→红渐变色。"""
    v = max(0.0, min(1.0, float(value)))
    stops = [(0.0, "#2B6CB0"), (0.5, "#F6E05E"), (1.0, "#C53030")]
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            x, y = _hex(ca), _hex(cb)
            return "#" + "".join(f"{int(x[i] + (y[i] - x[i]) * t):02X}" for i in range(3))
    return "#C53030"


def parse_annotation(text: str) -> dict[str, str]:
    """解析 Newick 注释里的 ``key=value;key2=value2``。"""
    result: dict[str, str] = {}
    for part in re.split(r"[;,]", text or ""):
        part = part.strip()
        if not part:
            continue
        upper = part.upper()
        if upper.startswith("&&NHX:"):
            # NHX：&&NHX:S=human:B=95:E=1.2E-5
            for token in part[6:].split(":"):
                if "=" not in token:
                    continue
                key, value = token.split("=", 1)
                key = key.strip().lower()
                if key:
                    result[key] = value.strip()
            continue
        if "=" in part:
            key, value = part.split("=", 1)
        else:
            key, value = "tag", part
        key = key.strip().lower()
        if key:
            result[key] = value.strip()
    # NHX 常用字段别名
    if "b" in result and "support" not in result:
        result["support"] = result["b"]
    if "s" in result and "name" not in result:
        result["name"] = result["s"]
    return result


class _NewickParser:
    def __init__(self, text: str, prefix: str) -> None:
        self.text = text
        self.pos = 0
        self.prefix = prefix
        self.counter = 0
        self.warnings: list[str] = []

    def skip(self) -> dict[str, str]:
        ann: dict[str, str] = {}
        while self.pos < len(self.text):
            ch = self.text[self.pos]
            if ch.isspace():
                self.pos += 1
            elif ch == "[":
                end = self.text.find("]", self.pos + 1)
                if end < 0:
                    self.warnings.append("存在未闭合的 [] 注释，已忽略到文件末尾")
                    break
                ann.update(parse_annotation(self.text[self.pos + 1:end]))
                self.pos = end + 1
            else:
                break
        return ann

    def read_label(self) -> str:
        if self.pos >= len(self.text):
            return ""
        if self.text[self.pos] == "'":
            self.pos += 1
            out: list[str] = []
            while self.pos < len(self.text):
                ch = self.text[self.pos]
                if ch == "'":
                    if self.pos + 1 < len(self.text) and self.text[self.pos + 1] == "'":
                        out.append("'")
                        self.pos += 2
                        continue
                    self.pos += 1
                    break
                out.append(ch)
                self.pos += 1
            return "".join(out).strip()
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] not in _DELIMS:
            self.pos += 1
        return self.text[start:self.pos].strip()

    def parse_subtree(self, depth: int = 0) -> MindNode:
        ann = self.skip()
        label_before = ""
        if self.pos < len(self.text) and self.text[self.pos] not in _DELIMS:
            label_before = self.read_label()
        ann.update(self.skip())
        children: list[MindNode] = []
        if self.pos < len(self.text) and self.text[self.pos] == "(":
            self.pos += 1
            while True:
                children.append(self.parse_subtree(depth + 1))
                self.skip()
                if self.pos >= len(self.text):
                    self.warnings.append("括号未闭合：在文件末尾自动结束")
                    break
                if self.text[self.pos] == ",":
                    self.pos += 1
                    continue
                if self.text[self.pos] == ")":
                    self.pos += 1
                    break
                self.pos += 1
        ann.update(self.skip())
        label_after = ""
        if children and self.pos < len(self.text) and self.text[self.pos] not in _DELIMS:
            label_after = self.read_label()
        label = label_after or label_before
        ann.update(self.skip())
        branch: float | None = None
        if self.pos < len(self.text) and self.text[self.pos] == ":":
            self.pos += 1
            start = self.pos
            while self.pos < len(self.text) and self.text[self.pos] not in _DELIMS:
                self.pos += 1
            raw = self.text[start:self.pos].strip()
            try:
                branch = float(raw)
            except ValueError:
                branch = None
                self.warnings.append(f"分支长度 '{raw}' 不是数字，已按等距显示")
        self.counter += 1
        default = f"{'Internal' if children else 'Leaf'}_{self.counter}"
        node = MindNode(
            title=label or default,
            id=f"{self.prefix}-{self.counter}",
            branch_length=branch,
            annotations=ann,
        )
        node.children = children
        if children and label and re.fullmatch(r"[0-9.]+", label):
            node.annotations.setdefault("support", label)
        return node


def parse_newick(path: str, cfg: dict | None = None) -> MapDocument:
    """读取 Newick / NHX 文本并转为统一树模型。"""
    cfg = cfg or {}
    source = Path(path)
    text = source.read_text(encoding=str(cfg.get("encoding") or "utf-8-sig"), errors="replace")
    text = re.sub(r"^\s*#.*$", "", text, flags=re.M)  # 允许首行注释
    parser = _NewickParser(text, re.sub(r"[^\w]", "_", source.stem)[:18] or "tree")
    root = parser.parse_subtree()
    if root.title.startswith("Internal_"):
        root.title = source.stem
    for node in root.walk():
        parts: list[str] = []
        if node.branch_length is not None:
            parts.append(f"branch_length={node.branch_length:g}")
        for key, value in node.annotations.items():
            parts.append(f"{key}={value}")
        if parts:
            node.note = "; ".join(parts)
    doc = MapDocument(
        root=root,
        title=source.stem,
        source_format="nwk",
        source_path=str(source),
    )
    doc.meta = {
        "phylo": True,
        "parse_warnings": parser.warnings,
        "leaf_count": root.leaf_count,
        "with_branch_length": any(n.branch_length is not None for n in root.walk()),
    }
    return doc


def _max_depth(node: MindNode, depth: int = 0) -> int:
    return depth if not node.children else max(_max_depth(c, depth + 1) for c in node.children)


def phylo_layout(root: MindNode, config: dict | None = None) -> Any:
    """环形/扇形布局；``layout: "rect"`` 回退到普通左右树布局。"""
    from ..layout import LaidEdge, LaidNode, LayoutResult, layout as rect_layout
    from ..plugins.api import NodeStyle

    cfg = config or {}
    mode = str(cfg.get("layout") or "radial").lower()
    if mode in ("rect", "mindmap", "tree"):
        result = rect_layout(root)
        result.extra = {"layout": "rect", "render": "phylo"}
        return result

    if mode == "fan":
        start, end = float(cfg.get("angle_start", -65)), float(cfg.get("angle_end", 65))
    else:
        start, end = float(cfg.get("angle_start", -90)), float(cfg.get("angle_end", 270))
    inner = float(cfg.get("inner_radius", 96))
    step = float(cfg.get("radius_step", 82))
    scale = float(cfg.get("branch_scale", 42))
    label_margin = float(cfg.get("label_margin", 170))
    font_size = int(cfg.get("font_size", 13))
    curvature = float(cfg.get("curvature", 0.35))

    leaves: list[MindNode] = [n for n in root.walk() if not n.children]
    angles: dict[str, float] = {}
    if len(leaves) == 1:
        angles[leaves[0].id] = (start + end) / 2
    else:
        for i, leaf in enumerate(leaves):
            angles[leaf.id] = start + (end - start) * i / (len(leaves) - 1)

    def assign_angle(node: MindNode) -> float:
        if node.children:
            values = [assign_angle(c) for c in node.children]
            angle = sum(values) / len(values)
        else:
            angle = angles.get(node.id, (start + end) / 2)
        angles[node.id] = angle
        return angle

    assign_angle(root)

    def radius_of(node: MindNode, depth: int, parent_radius: float) -> float:
        """节点到圆心的距离。

        Newick 的 ``:0.12`` 是**这条边到父节点**的长度，不是到根的累计距离，
        因此必须在父节点半径上累加；否则支长较短的子节点会被画到父节点内侧。
        """
        if depth == 0:
            return 0.0
        # 第一层与圆心之间留出 inner_radius；更深的层从父节点半径接着累加
        base = parent_radius if depth > 1 else inner
        if node.branch_length is not None:
            return base + max(0.0, node.branch_length) * scale
        return base + step

    items: list[LaidNode] = []

    def place(node: MindNode, depth: int, parent_radius: float = 0.0) -> None:
        angle = math.radians(angles.get(node.id, 0.0))
        radius = radius_of(node, depth, parent_radius)
        laid = LaidNode(
            node=node, depth=depth, side=1, w=10.0, h=10.0,
            lines=[node.title], font_size=font_size, style=NodeStyle(),
        )
        laid.x, laid.y = math.cos(angle) * radius, math.sin(angle) * radius
        laid.subtree_h = 0.0
        items.append(laid)
        for child in node.children:
            place(child, depth + 1, radius)

    place(root, 0)
    by_id = {item.node.id: item for item in items}

    pad = 40.0
    min_x = min(i.x for i in items) - label_margin
    max_x = max(i.x for i in items) + label_margin
    min_y = min(i.y for i in items) - label_margin * 0.5
    max_y = max(i.y for i in items) + label_margin * 0.5
    dx, dy = pad - min_x, pad - min_y
    for item in items:
        item.x += dx
        item.y += dy

    edges: list[LaidEdge] = []
    for item in items:
        for child_node in item.node.children:
            child = by_id[child_node.id]
            sx, sy = item.x, item.y
            ex, ey = child.x, child.y
            vx, vy = ex - sx, ey - sy
            dist = math.hypot(vx, vy) or 1.0
            ox, oy = -vy / dist * dist * curvature * 0.18, vx / dist * dist * curvature * 0.18
            path = f"M {sx:.1f} {sy:.1f} Q {(sx + ex) / 2 + ox:.1f} {(sy + ey) / 2 + oy:.1f} {ex:.1f} {ey:.1f}"
            edges.append(LaidEdge(item.node.id, child_node.id, path, "#64748B", 1.5))

    return LayoutResult(
        nodes=items, edges=edges, width=max(1.0, max_x - min_x + 2 * pad),
        height=max(1.0, max_y - min_y + 2 * pad), by_id=by_id,
        extra={
            "render": "phylo",
            "layout": mode, "angle_start": start, "angle_end": end,
            "inner_radius": inner, "max_depth": _max_depth(root),
            "center": (dx, dy),
        },
    )


def diagnose(doc: MapDocument, result: Any | None = None) -> list[str]:
    """常见报错排查：节点匹配、分支长度、字体、注释映射。"""
    messages: list[str] = []
    warnings = list(doc.meta.get("parse_warnings") or [])
    messages.extend(f"解析警告：{w}" for w in warnings)
    titles: dict[str, int] = {}
    for node in doc.root.walk():
        titles[node.title] = titles.get(node.title, 0) + 1
    duplicates = [name for name, count in titles.items() if count > 1]
    if duplicates:
        messages.append(
            f"节点匹配失败风险：{len(duplicates)} 个重名标签（{', '.join(duplicates[:5])}）。"
            "注释请优先使用节点 ID 匹配。"
        )
    if not doc.meta.get("with_branch_length"):
        messages.append("文件未提供分支长度，已按层级等距绘制；如需真实支长请在 Newick 中写 :0.1。")
    if result is not None and result.extra.get("render") == "phylo":
        for item in result.nodes:
            if item.node.branch_length is not None and item.node.branch_length < 0:
                messages.append(f"节点 {item.node.title} 的分支长度为负数，已按 0 处理。")
    known = {"color", "border", "text_color", "shape", "heatmap", "stripe", "symbol",
             "group", "note", "tag"}
    used = {key for node in doc.root.walk() for key in node.annotations}
    unknown = sorted(used - known)
    if unknown:
        messages.append(f"未识别的注释键：{', '.join(unknown)}；可在插件 annotation_rules 中自定义映射。")
    if not messages:
        messages.append("未发现问题：Newick 结构、分支长度与注释均可正常渲染。")
    return messages

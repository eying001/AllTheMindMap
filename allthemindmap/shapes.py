"""节点形状几何：参数解析、尺寸计算与 SVG 图形生成。

支持矩形、圆角矩形、椭圆、菱形、三角形、正多边形、多角星与钢笔闭合曲线。
形状既可由节点自身的 ``shape``/``shape_params`` 指定（GUI 编辑器写入），
也可由主题插件的 ``NodeStyle`` 规则提供；节点自身的设置优先。
"""
from __future__ import annotations

import math
from typing import Any

#: 节点形状参数中所有可持久化/可编辑的键
PARAM_KEYS = (
    "width", "height", "radius", "side", "sides", "star_points",
    "outer_radius", "inner_radius", "inner_ratio", "rotation",
    "direction", "pen_points", "pen_aspect", "smooth", "tension",
    "gradient", "gradient_color", "gradient_span",
    "gradient_position", "gradient_angle",
)

SHAPES = ("rect", "round", "ellipse", "diamond", "triangle", "hexagon",
          "polygon", "star", "pen", "none", "line", "image")

SHAPE_LABELS = {
    "rect": "矩形",
    "round": "圆角矩形",
    "ellipse": "椭圆",
    "diamond": "菱形",
    "triangle": "三角形",
    "hexagon": "六边形",
    "polygon": "多边形",
    "star": "多角星",
    "pen": "钢笔曲线",
    "none": "无形状文字（纯文字）",
    "line": "线段",
    "image": "图片形状",
}

_ALIASES = {
    "rectangle": "rect",
    "rounded": "round",
    "roundrect": "round",
    "round_rect": "round",
    "oval": "ellipse",
    "rhombus": "diamond",
    "poly": "polygon",
    "multipolygon": "polygon",
    "path": "pen",
    "dot": "ellipse",
    "text": "none",
    "plain": "none",
}

_NUMERIC = {"width", "height", "radius", "side", "outer_radius",
            "inner_radius", "inner_ratio", "rotation", "tension",
            "pen_aspect", "gradient_span", "gradient_position", "gradient_angle"}


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def normalize_shape(value: Any) -> str:
    name = str(value or "").strip().lower()
    name = _ALIASES.get(name, name)
    return name if name in SHAPES else "round"


def resolve(node: Any, style: Any = None) -> dict[str, Any]:
    """合并主题样式与节点自身设置，返回 ``{"shape": ..., **params}``。"""
    style_shape = getattr(style, "shape", "") if style is not None else ""
    shape = normalize_shape(getattr(node, "shape", "") or style_shape)
    params: dict[str, Any] = {}
    for key in PARAM_KEYS:
        value = getattr(style, key, None) if style is not None else None
        if value not in (None, "", []):
            params[key] = value
    for key, value in (getattr(node, "shape_params", None) or {}).items():
        if key in PARAM_KEYS and value not in (None, ""):
            params[key] = value
    if "pen_points" in params:
        points = []
        for item in params["pen_points"] or []:
            try:
                points.append((float(item[0]), float(item[1])))
            except (TypeError, ValueError, IndexError):
                continue
        params["pen_points"] = points
    for key in _NUMERIC:
        if key in params:
            number = _num(params[key])
            if number is None:
                params.pop(key, None)
            else:
                params[key] = number
    return {"shape": shape, **params}


def node_box(node: Any, style: Any, default_w: float, default_h: float) -> tuple[float, float]:
    """节点最终外接矩形尺寸；显式 width/height 优先。"""
    spec = resolve(node, style)
    shape = spec["shape"]
    width = _num(spec.get("width"))
    height = _num(spec.get("height"))
    w = width if width and width > 0 else default_w
    h = height if height and height > 0 else default_h

    if shape == "image":
        if width and height:
            return max(40.0, w), max(30.0, h)
        from .images import display_size

        image_w, image_h = display_size(getattr(node, "image", None), 260.0, 180.0)
        return (max(40.0, image_w or 120.0), max(30.0, image_h or 80.0))
    if shape == "diamond":
        side = _num(spec.get("side"))
        if side and side > 0:  # 边长优先于宽高
            w = h = side * math.sqrt(2)
    elif shape in ("polygon", "star"):
        radius = _num(spec.get("outer_radius"))
        if radius and radius > 0 and not (width and height):
            w = h = radius * 2
    elif shape in ("triangle", "pen") and not (width and height):
        w, h = max(w, 150.0 if shape == "triangle" else 170.0), \
               max(h, 120.0)

    return max(40.0, w), max(30.0, h)


# --------------------------------------------------------------------------
# 顶点与路径
# --------------------------------------------------------------------------

def _rotate(points: list[tuple[float, float]], angle_deg: float,
            cx: float, cy: float) -> list[tuple[float, float]]:
    if not angle_deg:
        return points
    angle = math.radians(angle_deg)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    out = []
    for px, py in points:
        dx, dy = px - cx, py - cy
        out.append((cx + dx * cos_a - dy * sin_a, cy + dx * sin_a + dy * cos_a))
    return out


def _regular_points(sides: int, radius: float, cx: float, cy: float,
                    start_deg: float) -> list[tuple[float, float]]:
    sides = max(3, min(64, int(sides)))
    return [
        (cx + math.cos(math.radians(start_deg + 360.0 * i / sides)) * radius,
         cy + math.sin(math.radians(start_deg + 360.0 * i / sides)) * radius)
        for i in range(sides)
    ]


def _star_vertices(count: int, outer: float, inner: float, cx: float, cy: float,
                   start_deg: float) -> list[tuple[float, float]]:
    count = max(3, min(64, int(count)))
    inner = max(1.0, min(inner, outer - 1.0))
    return [
        (cx + math.cos(math.radians(start_deg + 180.0 * i / count)) *
         (outer if i % 2 == 0 else inner),
         cy + math.sin(math.radians(start_deg + 180.0 * i / count)) *
         (outer if i % 2 == 0 else inner))
        for i in range(count * 2)
    ]


def vertices(shape: str, params: dict[str, Any], w: float,
             h: float) -> list[tuple[float, float]] | None:
    """直线型形状的顶点（节点局部坐标）；曲线/矩形返回 None。"""
    shape = normalize_shape(shape)
    cx, cy = w / 2.0, h / 2.0
    rotation = _num(params.get("rotation")) or 0.0
    if shape == "diamond":
        return _rotate([(cx, 0.0), (w, cy), (cx, h), (0.0, cy)], rotation, cx, cy)
    if shape == "triangle":
        direction = str(params.get("direction") or "up").lower()
        base = {
            "up": [(cx, 0.0), (w, h), (0.0, h)],
            "down": [(0.0, 0.0), (w, 0.0), (cx, h)],
            "left": [(0.0, cy), (w, 0.0), (w, h)],
            "right": [(0.0, 0.0), (w, cy), (0.0, h)],
        }.get(direction, [(cx, 0.0), (w, h), (0.0, h)])
        return _rotate(base, rotation, cx, cy)
    if shape in ("polygon", "hexagon"):
        sides = 6 if shape == "hexagon" else int(_num(params.get("sides")) or 6)
        radius = min(w, h) / 2.0 * 0.94
        return _regular_points(sides, radius, cx, cy, -90.0 + rotation)
    if shape == "star":
        count = int(_num(params.get("star_points")) or 5)
        outer = min(w, h) / 2.0 * 0.96
        ratio = _num(params.get("inner_ratio"))
        if params.get("inner_radius") is not None and outer:
            ratio = (_num(params.get("inner_radius")) or 0.0) / outer
        inner = outer * (ratio if ratio and 0 < ratio < 1 else 0.45)
        return _star_vertices(count, outer, inner, cx, cy, -90.0 + rotation)
    return None


def _catmull_closed(points: list[tuple[float, float]], tension: float = 1.0) -> str:
    count = len(points)
    if count < 3:
        return ""
    parts = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    for i in range(count):
        p0 = points[(i - 1) % count]
        p1 = points[i]
        p2 = points[(i + 1) % count]
        p3 = points[(i + 2) % count]
        c1 = (p1[0] + (p2[0] - p0[0]) * tension / 6.0,
              p1[1] + (p2[1] - p0[1]) * tension / 6.0)
        c2 = (p2[0] - (p3[0] - p1[0]) * tension / 6.0,
              p2[1] - (p3[1] - p1[1]) * tension / 6.0)
        parts.append(
            f"C {c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} "
            f"{p2[0]:.2f} {p2[1]:.2f}"
        )
    parts.append("Z")
    return " ".join(parts)


def pen_fit_points(points: list[tuple[float, float]], w: float, h: float,
                   aspect: float = 1.0) -> list[tuple[float, float]]:
    """把 0..1 的钢笔点按绘制画布宽高比等比放入节点框，避免被拉伸。"""
    if not points:
        return []
    aspect = _num(aspect) or 1.0
    aspect = max(0.05, min(20.0, aspect))
    scale = min(w / aspect, h)
    offset_x = (w - scale * aspect) / 2.0
    offset_y = (h - scale) / 2.0
    fitted: list[tuple[float, float]] = []
    for x, y in points:
        px = max(0.0, min(1.0, float(x))) * aspect
        py = max(0.0, min(1.0, float(y)))
        fitted.append((offset_x + px * scale, offset_y + py * scale))
    return fitted


def pen_path(points: list[tuple[float, float]], w: float, h: float,
             smooth: bool = True, tension: float = 1.0,
             aspect: float = 1.0) -> str:
    if len(points) < 3:
        return ""
    scaled = pen_fit_points(points, w, h, aspect)
    if smooth:
        return _catmull_closed(scaled, max(0.2, min(2.0, tension)))
    parts = [f"M {scaled[0][0]:.2f} {scaled[0][1]:.2f}"]
    parts.extend(f"L {x:.2f} {y:.2f}" for x, y in scaled[1:])
    parts.append("Z")
    return " ".join(parts)


def gradient_def(name: str, fill: str, params: dict[str, Any]) -> tuple[str, str]:
    """返回 (linearGradient 定义, 节点填充值)；未启用渐变时返回 ("", fill)。"""
    from xml.sax.saxutils import quoteattr

    if not params.get("gradient"):
        return "", fill
    base = str(fill or "").strip()
    if not base or base.startswith("url("):
        base = "#E8F1FF"
    end = str(params.get("gradient_color") or "#FFFFFF").strip() or "#FFFFFF"
    span = max(1.0, min(100.0, _num(params.get("gradient_span")) or 100.0)) / 100.0
    position = max(0.0, min(100.0, _num(params.get("gradient_position")) if _num(params.get("gradient_position")) is not None else 50.0)) / 100.0
    angle = math.radians(_num(params.get("gradient_angle")) or 0.0)
    dx, dy = math.cos(angle), math.sin(angle)
    cx = 0.5 + (position - 0.5) * dx
    cy = 0.5 + (position - 0.5) * dy
    half = span / 2.0
    x1, y1 = cx - dx * half, cy - dy * half
    x2, y2 = cx + dx * half, cy + dy * half
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(name or "node"))[:48]
    gid = f"mm-grad-{safe or 'node'}"
    definition = (
        f'<linearGradient id={quoteattr(gid)} x1="{x1:.4f}" y1="{y1:.4f}" '
        f'x2="{x2:.4f}" y2="{y2:.4f}" gradientUnits="objectBoundingBox">'
        f'<stop offset="0" stop-color={quoteattr(base)}/>'
        f'<stop offset="1" stop-color={quoteattr(end)}/>'
        f'</linearGradient>'
    )
    return definition, f"url(#{gid})"


def path_d(shape: str, params: dict[str, Any], w: float, h: float) -> str:
    """节点局部坐标里的闭合路径；矩形/椭圆/未知形状返回空串。"""
    shape = normalize_shape(shape)
    if shape == "pen":
        tension = _num(params.get("tension"))
        return pen_path(params.get("pen_points") or [], w, h,
                        bool(params.get("smooth", True)),
                        tension if tension is not None else 1.0,
                        _num(params.get("pen_aspect")) or 1.0)
    points = vertices(shape, params, w, h)
    if not points:
        return ""
    return "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in points) + " Z"


def markup(shape: str, params: dict[str, Any], x: float, y: float, w: float, h: float,
           fill: str, border: str, stroke_width: float = 2.2,
           dasharray: str = "", opacity: float | None = None) -> str:
    """生成节点底图 SVG（不含文字）。"""
    from xml.sax.saxutils import quoteattr

    shape = normalize_shape(shape)
    common = (f'fill={quoteattr(fill)} stroke={quoteattr(border)} '
              f'stroke-width="{stroke_width:.2f}"')
    if dasharray:
        common += f' stroke-dasharray={quoteattr(dasharray)}'
    if opacity is not None:
        common += f' opacity="{opacity:.2f}"'
    if shape == "none":
        # 纯文字：不绘制任何底图
        return ""
    if shape == "line":
        # 线段：使用边框颜色，无填充
        return (f'<path d="M {x:.1f} {y + h:.1f} L {x + w:.1f} {y + h:.1f}" '
                f'fill="none" stroke={quoteattr(border)} stroke-width="{stroke_width:.2f}"/>')
    if shape == "ellipse":
        return (f'<ellipse cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" '
                f'rx="{w / 2:.1f}" ry="{h / 2:.1f}" {common}/>')
    if shape == "rect":
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'{common}/>')
    if shape == "round":
        radius = _num(params.get("radius"))
        radius = 22.0 if radius is None else max(0.0, radius)
        radius = min(radius, min(w, h) / 2.0)
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                f'rx="{radius:.1f}" {common}/>')
    points = vertices(shape, params, w, h)
    if points:
        coords = " ".join(f"{x + px:.1f},{y + py:.1f}" for px, py in points)
        return f'<polygon points="{coords}" {common}/>'
    local = pen_path(params.get("pen_points") or [], w, h,
                     bool(params.get("smooth", True)),
                     _num(params.get("tension")) or 1.0,
                     _num(params.get("pen_aspect")) or 1.0)
    if local:
        return (f'<path d="{local}" transform="translate({x:.1f},{y:.1f})" '
                f'{common}/>')
    radius = min(9.0, min(w, h) / 2.0)
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{radius:.1f}" {common}/>')

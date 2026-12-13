"""将布局结果渲染为纯 SVG 矢量图；SVG 自带可回读的元数据。"""
from __future__ import annotations

import base64
import html
import json
import os
from xml.sax.saxutils import quoteattr

from . import fonts, images, shapes
from .layout import LayoutResult, LaidNode, finalize, layout
from .layout_types import layout_document
from .model import MapDocument, MindNode
from .plugins import plugin_manager
from .plugins.api import EdgeStyle, NodeStyle

META_ID = "allthemindmap-data"
DEFAULT_FONT = fonts.css_family()


def shape_markup(item: LaidNode, x: float, y: float, w: float, h: float,
                 style: NodeStyle, fill_override: str | None = None) -> str:
    """按节点/主题指定的形状生成图形；插件渲染器也可复用。"""
    spec = shapes.resolve(item.node, style)
    if spec["shape"] == "image":
        try:
            uri = images.data_uri(item.node.image)
        except Exception:  # noqa: BLE001
            uri = ""
        if not uri:
            return ""
        return (
            f'<image class="mm-node-image-shape" x="{x:.1f}" y="{y:.1f}" '
            f'width="{w:.1f}" height="{h:.1f}" preserveAspectRatio="none" '
            f'href={quoteattr(uri)}/>'
        )
    if spec["shape"] == "round" and spec.get("radius") is None:
        spec["radius"] = 22 if item.depth == 0 else 9
    stroke_width = style.stroke_width if style.stroke_width is not None else 2.2
    return shapes.markup(
        spec["shape"], spec, x, y, w, h,
        item.fill if fill_override is None else fill_override,
        item.border, stroke_width, style.stroke_dasharray,
    )


_DASH_PATTERNS = {
    "dash": (4.0, 3.0),
    "dot": (1.0, 3.0),
    "dashdot": (6.0, 3.0, 1.0, 3.0),
}


def _text_layout(item: LaidNode, line_h: float, total_h: float) -> tuple[float, str, float]:
    """节点文字在节点框内的对齐方式和自定义偏移。"""
    params = dict(getattr(item.node, "shape_params", None) or {})
    try:
        dx = float(params.get("text_dx") or 0.0)
        dy = float(params.get("text_dy") or 0.0)
    except (TypeError, ValueError):
        dx = dy = 0.0
    align = str(params.get("text_align") or "center").lower()
    valign = str(params.get("text_valign") or "middle").lower()
    if align == "left":
        x = item.x - item.w / 2 + 8.0
        anchor = "start"
    elif align == "right":
        x = item.x + item.w / 2 - 8.0
        anchor = "end"
    else:
        x = item.x
        anchor = "middle"
    if valign == "top":
        y = item.y - item.h / 2 + 7.0 + line_h / 2
    elif valign == "bottom":
        y = item.y + item.h / 2 - 7.0 - total_h + line_h / 2
    else:
        y = item.y - total_h / 2 + line_h / 2
    return x + dx, anchor, y + dy


def _edge_dash(kind: str, density: float) -> str:
    pattern = _DASH_PATTERNS.get(str(kind or "").lower())
    if not pattern:
        return ""
    factor = max(0.25, min(3.0, density))
    return " ".join(f"{value * factor:.2f}" for value in pattern)


def edge_routing_for(doc: MapDocument) -> str:
    """节点连线方式：文档设置优先，其次编辑器插件默认值。"""
    routing = str(doc.meta.get("edge_routing") or "").lower()
    if routing not in ("bezier", "orthogonal"):
        routing = getattr(plugin_manager, "default_edge_routing", lambda: "bezier")()
    return "orthogonal" if str(routing).lower() == "orthogonal" else "bezier"


def doc_to_json(doc: MapDocument) -> str:
    def pack(node: MindNode) -> dict:
        return {
            "id": node.id, "title": node.title, "fill": node.fill,
            "border": node.border, "text_color": node.text_color,
            "font_family": node.font_family, "font_size": node.font_size,
            "note": node.note, "side": node.side,
            "branch_length": node.branch_length,
            "annotations": node.annotations,
            "offset_x": node.offset_x, "offset_y": node.offset_y,
            "shape": node.shape, "shape_params": node.shape_params,
            "image": node.image,
            "children": [pack(c) for c in node.children],
        }
    return json.dumps({"title": doc.title, "root": pack(doc.root),
                       "meta": doc.meta}, ensure_ascii=False, separators=(",", ":"))


def json_to_doc(payload: str) -> MapDocument:
    data = json.loads(payload)

    def unpack(item: dict) -> MindNode:
        return MindNode(
            title=item.get("title", ""), id=item.get("id", "") or None,
            fill=item.get("fill", ""), border=item.get("border", ""),
            text_color=item.get("text_color", ""), note=item.get("note", ""),
            font_family=item.get("font_family", ""),
            font_size=item.get("font_size"), side=item.get("side", ""),
            branch_length=item.get("branch_length"),
            annotations=dict(item.get("annotations") or {}),
            offset_x=item.get("offset_x"), offset_y=item.get("offset_y"),
            shape=item.get("shape", ""),
            shape_params=dict(item.get("shape_params") or {}),
            image=dict(item.get("image") or {}),
            children=[unpack(c) for c in item.get("children", [])],
        )

    root = unpack(data["root"])
    return MapDocument(root=root, title=data.get("title", root.title),
                       source_format="svg", meta=dict(data.get("meta") or {}))


def render_svg(doc: MapDocument, result: LayoutResult | None = None) -> tuple[str, LayoutResult]:
    routing = edge_routing_for(doc)
    if result is None:
        # 插件可以提供自己的布局（如自定义树形）；没有插件时始终使用内置思维导图布局
        result = plugin_manager.plugin_layout(doc)
        if result is None:
            result = layout_document(doc)
    # 主题插件在渲染前调整样式；返回值与原 result 为同一对象
    plugin_manager.apply_themes(doc, result)
    if result.extra.get("render") != "phylo" and not result.extra.get("skip_finalize"):
        # 应用节点手动位置/形状尺寸，并按最终坐标重算连线与画布
        finalize(result, routing)
    if not result.legend:
        result.legend = plugin_manager.legend_items(doc, result)
    # 插件可以提供自己的渲染器；返回 None 时走下方的内置思维导图渲染
    plugin_svg = plugin_manager.plugin_render(doc, result)
    if plugin_svg is not None:
        return plugin_svg, result
    payload = base64.b64encode(doc_to_json(doc).encode("utf-8")).decode("ascii")
    width, height = int(result.width + 1), int(result.height + 1)
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label={quoteattr(doc.title)}>',
        f'<metadata id="{META_ID}"><![CDATA[{payload}]]></metadata>',
        '<title>' + html.escape(doc.title) + '</title>',
        '<style>'
        '.mm-edge{fill:none;stroke-linecap:round}'
        '.mm-node rect,.mm-node ellipse,.mm-node polygon{filter:drop-shadow(0 2px 3px rgba(20,40,70,.16))}'
        '.mm-node text{text-anchor:middle;dominant-baseline:middle;pointer-events:none}'
        '</style>',
    ]
    defs = plugin_manager.svg_defs()
    if defs:
        parts.append(defs)
    canvas = doc.meta.get("canvas_background")
    if not isinstance(canvas, dict):
        canvas = {}
    canvas_base = str(canvas.get("color") or result.background)
    canvas_def, canvas_fill = shapes.gradient_def("canvas", canvas_base, canvas)
    if canvas_def:
        parts.append("<defs>" + canvas_def + "</defs>")
    background_fill = canvas_fill if canvas_def else canvas_base
    parts.extend([
        f'<rect x="0" y="0" width="{width}" height="{height}" '
        f'fill={quoteattr(background_fill)}/>',
        '<g id="mm-edges">',
    ])
    doc_edge = doc.meta.get("edge_style")
    if not isinstance(doc_edge, dict):
        doc_edge = {}
    for edge in result.edges:
        own = edge.style or EdgeStyle()
        override = plugin_manager.edge_style(edge, result)
        stroke = override.color or own.color or edge.color
        line_width = (override.width if override.width is not None else
                      own.width if own.width is not None else edge.width)
        extra = ""
        dasharray = override.dasharray or own.dasharray
        if doc_edge:
            stroke = str(doc_edge.get("color") or stroke)
            if doc_edge.get("width_pt") is not None:
                try:
                    line_width = max(0.1, min(50.0, float(doc_edge["width_pt"]) * 96.0 / 72.0))
                except (TypeError, ValueError):
                    pass
            dash_kind = str(doc_edge.get("dash") or "").lower()
            if dash_kind == "solid":
                dasharray = ""
            elif dash_kind in _DASH_PATTERNS:
                try:
                    density = float(doc_edge.get("density") or 1.0)
                except (TypeError, ValueError):
                    density = 1.0
                dasharray = _edge_dash(dash_kind, density)
        if dasharray:
            extra += f' stroke-dasharray={quoteattr(dasharray)}'
        opacity = override.opacity if override.opacity is not None else own.opacity
        if opacity is not None:
            extra += f' opacity="{opacity:.2f}"'
        parts.append(
            f'<path class="mm-edge" data-parent={quoteattr(edge.parent_id)} '
            f'data-child={quoteattr(edge.child_id)} d={quoteattr(edge.path)} '
            f'stroke={quoteattr(stroke)} stroke-width="{line_width:.2f}"{extra}/>'
        )
    parts.append('</g>')
    gradient_defs: list[str] = []
    gradient_fills: dict[str, str] = {}
    for item in result.nodes:
        params = item.node.shape_params or {}
        definition, gradient_fill = shapes.gradient_def(
            item.node.id, item.fill or item.style.fill or "#E8F1FF", params
        )
        if definition:
            gradient_defs.append(definition)
            gradient_fills[item.node.id] = gradient_fill
    if gradient_defs:
        parts.append("<defs>" + "".join(gradient_defs) + "</defs>")
    parts.append('<g id="mm-nodes">')
    for item in result.nodes:
        x, y, w, h = item.rect
        style = item.style
        opacity = (f' opacity="{style.opacity:.2f}"' if style.opacity is not None else "")
        parts.append(
            f'<g class="mm-node" data-node-id={quoteattr(item.node.id)} '
            f'data-depth="{item.depth}"{opacity}>'
            + shape_markup(item, x, y, w, h, style, gradient_fills.get(item.node.id))
        )
        if style.extra_svg:
            parts.append(style.extra_svg)
        if (item.image_w and item.image_h and item.node.image
                and shapes.normalize_shape(getattr(item.node, "shape", "") or
                                            getattr(style, "shape", "")) != "image"):
            try:
                uri = images.data_uri(item.node.image)
            except Exception:
                uri = ""
            if uri:
                image_x = item.x - item.image_w / 2
                image_y = (item.y - (item.text_h + item.image_h + 9) / 2
                           + item.text_h + 9)
                parts.append(
                    f'<image class="mm-image" x="{image_x:.1f}" y="{image_y:.1f}" '
                    f'width="{item.image_w:.1f}" height="{item.image_h:.1f}" '
                    f'preserveAspectRatio="xMidYMid meet" href={quoteattr(uri)}/>'
                )
        node_size = getattr(item.node, "font_size", None)
        font_size = (int(node_size) if node_size and node_size > 0
                     else style.font_size if style.font_size is not None
                     else item.font_size)
        node_font = str(getattr(item.node, "font_family", "") or "")
        requested_font = str(doc.meta.get("font_family") or "") if isinstance(doc.meta, dict) else ""
        if node_font:
            font_family = fonts.css_family(fonts.resolve_family(node_font))
        elif requested_font:
            font_family = fonts.doc_css(doc)
        elif style.font_family:
            font_family = fonts.css_family(style.font_family)
        else:
            font_family = fonts.doc_css(doc)
        font_weight = style.font_weight if style.font_weight is not None else (
            700 if item.depth == 0 else 500
        )
        line_h = font_size + 5
        total_h = len(item.lines) * line_h
        text_x, text_anchor, start_y = _text_layout(item, line_h, total_h)
        # QtSvg 对 tspan 支持不完整：每行使用独立 text 元素，保证预览和 PNG 导出一致
        for i, line in enumerate(item.lines):
            parts.append(
                f'<text x="{text_x:.1f}" y="{start_y + i * line_h:.1f}" '
                f'style="text-anchor:{text_anchor}" '
                f'fill={quoteattr(item.text_color)} font-size="{font_size}" '
                f'font-family={quoteattr(font_family)} font-weight="{font_weight}">'
                f'{html.escape(line)}</text>'
            )
        parts.append('</g>')
    parts.append('</g></svg>')
    return "\n".join(parts), result


def export_pdf(svg: str, path: str, settings: dict | None = None) -> None:
    """把 SVG 以矢量方式写入 PDF，供出版级导出使用。"""
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QPdfWriter, QPageLayout, QPageSize, QPainter
    from PySide6.QtCore import QByteArray, QMarginsF, QRectF
    from PySide6.QtSvg import QSvgRenderer

    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication([])
    fonts.ensure_bundled_font()
    settings = settings or {}
    writer = QPdfWriter(str(path))
    page = str(settings.get("page") or "A4").upper()
    page_id = getattr(QPageSize.PageSizeId, page, QPageSize.PageSizeId.A4)
    writer.setPageSize(QPageSize(page_id))
    orientation = str(settings.get("orientation") or "landscape").lower()
    writer.setPageOrientation(
        QPageLayout.Orientation.Portrait if orientation == "portrait"
        else QPageLayout.Orientation.Landscape
    )
    writer.setResolution(int(settings.get("dpi") or 300))
    margin = float(settings.get("margin_mm") or 10)
    writer.setPageMargins(QMarginsF(margin, margin, margin, margin),
                          QPageLayout.Unit.Millimeter)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        raise ValueError("SVG 内容无效，无法导出 PDF")
    painter = QPainter(writer)
    renderer.render(painter, QRectF(0, 0, writer.width(), writer.height()))
    painter.end()


def export_raster(doc: MapDocument, path: str, fmt: str = "png",
                  scale: float = 2.0) -> None:
    """把导图渲染为 PNG/JPEG 位图；图片节点会一并绘制。"""
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication([])
    fonts.ensure_bundled_font()
    svg, result = render_svg(doc)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        raise ValueError("SVG 内容无效，无法导出位图")
    factor = max(1.0, min(8.0, float(scale or 1.0)))
    width = max(1, int(round(result.width * factor)))
    height = max(1, int(round(result.height * factor)))
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor("#ffffff"))
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()
    kind = str(fmt or "png").lower()
    if kind in ("jpg", "jpeg"):
        # JPEG 不支持透明通道，先把画布压到白底
        rgb = QImage(width, height, QImage.Format.Format_RGB32)
        rgb.fill(QColor("#ffffff"))
        p = QPainter(rgb)
        p.drawImage(0, 0, image)
        p.end()
        if not rgb.save(str(path), "JPEG", 95):
            raise ValueError("JPEG 写入失败")
        return
    if not image.save(str(path), "PNG"):
        raise ValueError("PNG 写入失败")


def _first_shape(group) -> object | None:
    """取节点分组内第一个带 fill/stroke 的图形（兼容主题插件的椭圆/多边形）。"""
    for child in list(group):
        tag = child.tag.rsplit("}", 1)[-1].lower()
        if tag in ("rect", "ellipse", "polygon", "path") and "fill" in child.attrib:
            return child
    return next((c for c in list(group) if c.tag.rsplit("}", 1)[-1].lower() in
                 ("rect", "ellipse", "polygon", "path")), None)


def parse_svg(path: str) -> MapDocument:
    """读取本工具导出的 SVG（含元数据），并同步外部编辑器修改过的颜色。"""
    import re
    import xml.etree.ElementTree as ET
    from pathlib import Path

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    meta = re.search(r'<metadata[^>]*id="' + META_ID + r'"[^>]*>\s*<!\[CDATA\[(.*?)\]\]>', text, re.S)
    if meta:
        doc = json_to_doc(base64.b64decode(meta.group(1)).decode("utf-8"))
    else:
        doc = MapDocument(root=MindNode(title=Path(path).stem), title=Path(path).stem, source_format="svg")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return doc

    # 没有内置元数据时，从 SVG 的 <g>/<rect>/<text> 图形中恢复主题
    if not meta:
        nodes: dict[str, MindNode] = {}
        for group in root.iter():
            if group.tag.rsplit("}", 1)[-1] != "g":
                continue
            rect = _first_shape(group)
            if rect is None:
                continue
            label = " ".join(t.strip() for t in group.itertext() if t.strip())
            node_id = group.attrib.get("data-node-id") or f"svg-{len(nodes) + 1}"
            node = MindNode(
                title=label[:120] or "图形",
                id=node_id,
                fill=rect.attrib.get("fill", ""),
                border=rect.attrib.get("stroke", ""),
            )
            nodes[node_id] = node
        if nodes:
            for edge in root.iter():
                if not edge.tag.endswith("path"):
                    continue
                parent = edge.attrib.get("data-parent", "")
                child = edge.attrib.get("data-child", "")
                if parent in nodes and child in nodes and nodes[child] not in nodes[parent].children:
                    nodes[parent].children.append(nodes[child])
            child_ids = {c.id for n in nodes.values() for c in n.children}
            orphans = [n for n in nodes.values() if n.id not in child_ids]
            if len(orphans) == 1:
                doc.root = orphans[0]
            else:
                doc.root.children = orphans
            doc.title = Path(path).stem

    if not meta:
        # 外部 SVG 没有内置元数据时，才从图形属性恢复颜色；
        # 本软件导出的 SVG 以 metadata 为准，避免把渐变 url() 写回节点底色。
        for group in root.iter():
            if group.tag.rsplit("}", 1)[-1] != "g" or "mm-node" not in group.attrib.get("class", ""):
                continue
            node_id = group.attrib.get("data-node-id", "")
            node = doc.find(node_id)
            if node is None:
                continue
            rect = _first_shape(group)
            if rect is not None:
                node.fill = rect.attrib.get("fill", node.fill)
                node.border = rect.attrib.get("stroke", node.border)
    doc.source_format = "svg"
    doc.source_path = str(path)
    return doc

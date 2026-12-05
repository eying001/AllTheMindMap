"""进化树 SVG 渲染（插件层实现，核心思维导图不依赖本模块）。"""
from __future__ import annotations

import base64
import html
from xml.sax.saxutils import quoteattr

from ..layout import LayoutResult
from ..model import MapDocument
from .. import fonts
from ..svg_render import DEFAULT_FONT, META_ID, doc_to_json, shape_markup
from .api import EdgeStyle


def _legend_markup(items: list[dict], cfg: dict, width: int, height: int) -> str:
    if not items:
        return ""
    position = str(cfg.get("position") or "bottom-left")
    box_w = float(cfg.get("width") or 190)
    font_size = int(cfg.get("font_size") or 12)
    row_h = float(cfg.get("row_height") or 22)
    title = str(cfg.get("title") or "图例")
    box_h = row_h * (len(items) + 1) + 18
    x = 20.0 if "left" in position else max(20.0, width - box_w - 20)
    y = 20.0 if "top" in position else max(20.0, height - box_h - 20)
    parts = [
        f'<g id="mm-legend" transform="translate({x:.1f},{y:.1f})">',
        f'<rect x="0" y="0" width="{box_w:.1f}" height="{box_h:.1f}" rx="8" '
        f'fill="#FFFFFF" fill-opacity="0.94" stroke="#CBD5E1" stroke-width="1"/>',
        f'<text x="12" y="{row_h:.1f}" font-size="{font_size + 2}" font-weight="700" '
        f'font-family={quoteattr(DEFAULT_FONT)} fill="#1E293B">{html.escape(title)}</text>',
    ]
    for i, item in enumerate(items):
        cy = row_h * (i + 2) - 4
        color = str(item.get("color") or "#94A3B8")
        symbol = str(item.get("symbol") or "")
        if symbol:
            parts.append(
                f'<text x="14" y="{cy:.1f}" font-size="{font_size}" '
                f'font-family={quoteattr(DEFAULT_FONT)} fill={quoteattr(color)}>'
                f'{html.escape(symbol)}</text>'
            )
        else:
            parts.append(
                f'<rect x="14" y="{cy - font_size + 2:.1f}" width="{font_size}" '
                f'height="{font_size}" rx="3" fill={quoteattr(color)} stroke="#94A3B8"/>'
            )
        parts.append(
            f'<text x="{font_size + 24}" y="{cy:.1f}" font-size="{font_size}" '
            f'font-family={quoteattr(DEFAULT_FONT)} fill="#334155">'
            f'{html.escape(str(item.get("label") or ""))}</text>'
        )
    parts.append('</g>')
    return "\n".join(parts)


def render_phylo_svg(doc: MapDocument, result: LayoutResult, manager) -> str:
    """进化树渲染：节点为圆点、标签外置，支持条纹/热力图/符号与图例。"""
    payload = base64.b64encode(doc_to_json(doc).encode("utf-8")).decode("ascii")
    width, height = int(result.width + 1), int(result.height + 1)
    center_x = float(result.extra.get("center", (width / 2, height / 2))[0]) \
        if result.extra.get("center") else width / 2
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label={quoteattr(doc.title)}>',
        f'<metadata id="{META_ID}"><![CDATA[{payload}]]></metadata>',
        '<title>' + html.escape(doc.title) + '</title>',
        '<style>'
        '.mm-edge{fill:none;stroke-linecap:round;stroke-linejoin:round}'
        '.mm-node text{pointer-events:none}'
        '</style>',
    ]
    defs = manager.svg_defs()
    if defs:
        parts.append(defs)
    parts.append(
        f'<rect x="0" y="0" width="{width}" height="{height}" '
        f'fill={quoteattr(result.background)}/>'
    )
    parts.append('<g id="mm-edges">')
    for edge in result.edges:
        own = edge.style or EdgeStyle()
        override = manager.edge_style(edge, result)
        stroke = override.color or own.color or edge.color
        line_width = (override.width if override.width is not None else
                      own.width if own.width is not None else edge.width)
        dasharray = override.dasharray or own.dasharray
        opacity = override.opacity if override.opacity is not None else own.opacity
        extra = ""
        if dasharray:
            extra += f' stroke-dasharray={quoteattr(dasharray)}'
        if opacity is not None:
            extra += f' opacity="{opacity:.2f}"'
        parts.append(
            f'<path class="mm-edge" data-parent={quoteattr(edge.parent_id)} '
            f'data-child={quoteattr(edge.child_id)} d={quoteattr(edge.path)} '
            f'stroke={quoteattr(stroke)} stroke-width="{line_width:.2f}"{extra}/>'
        )
        label = override.label or own.label
        child = result.by_id.get(edge.child_id)
        if label and child is not None:
            parts.append(
                f'<text x="{child.x + 6:.1f}" y="{child.y - 8:.1f}" font-size="10" '
                f'font-family={quoteattr(DEFAULT_FONT)} fill="#64748B">'
                f'{html.escape(label)}</text>'
            )
    parts.append('</g><g id="mm-nodes">')
    for item in result.nodes:
        style = item.style
        x, y = item.x, item.y
        opacity = (f' opacity="{style.opacity:.2f}"' if style.opacity is not None else "")
        parts.append(
            f'<g class="mm-node" data-node-id={quoteattr(item.node.id)} '
            f'data-depth="{item.depth}"{opacity}>'
        )
        shape = (style.shape or "dot").lower()
        if shape == "dot":
            radius = float(style.radius or (6 if item.depth == 0 else 4))
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" '
                f'fill={quoteattr(item.fill)} stroke={quoteattr(item.border)} stroke-width="1.6"/>'
            )
        else:
            parts.append(shape_markup(item, x - 6, y - 6, 12, 12, style))
        if style.symbol:
            parts.append(
                f'<text x="{x + 8:.1f}" y="{y - 8:.1f}" font-size="14" '
                f'font-family={quoteattr(DEFAULT_FONT)} fill={quoteattr(item.fill)}>'
                f'{html.escape(style.symbol)}</text>'
            )
        if style.extra_svg:
            parts.append(style.extra_svg)
        font_size = style.font_size if style.font_size is not None else item.font_size
        requested_font = str(doc.meta.get("font_family") or "") if isinstance(doc.meta, dict) else ""
        if requested_font:
            font_family = fonts.doc_css(doc)
        elif style.font_family:
            font_family = fonts.css_family(style.font_family)
        else:
            font_family = fonts.doc_css(doc)
        anchor = style.label_anchor or ("end" if x < center_x else "start")
        dx = style.label_dx if style.label_dx is not None else (-10 if anchor == "end" else 10)
        dy = style.label_dy if style.label_dy is not None else 4
        label = html.escape(item.lines[0] if item.lines else item.node.title)
        rotation = (f' transform="rotate({style.label_rotate:.1f} {x + dx:.1f} {y + dy:.1f})"'
                    if style.label_rotate is not None else "")
        parts.append(
            f'<text x="{x + dx:.1f}" y="{y + dy:.1f}" text-anchor={quoteattr(anchor)} '
            f'dominant-baseline="middle" font-size="{font_size}" '
            f'font-family={quoteattr(font_family)} '
            f'font-weight="{style.font_weight or 500}" '
            f'fill={quoteattr(item.text_color)}{rotation}>{label}</text>'
        )
        parts.append('</g>')
    parts.append('</g>')
    parts.append(_legend_markup(result.legend, manager.legend_config(), width, height))
    parts.append('</svg>')
    return "\n".join(parts)

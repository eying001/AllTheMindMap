"""格式注册表：自动识别、统一读取与写出。"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .model import MapDocument
from . import svg_render
from .formats import generic_tree, mindmanager, mindmapper, markdown_fmt, outline_fmt, xmind_fmt
from .formats.common import read_bytes
from .plugins import plugin_manager


@dataclass(frozen=True)
class FormatSpec:
    ext: str
    label: str
    reader: Callable[[str], MapDocument] | None
    writer: Callable[[MapDocument, str], None] | None
    vector: bool = False


def _write_svg(doc: MapDocument, path: str) -> None:
    svg, _ = svg_render.render_svg(doc)
    Path(path).write_text(svg, encoding="utf-8")


def _write_pdf(doc: MapDocument, path: str) -> None:
    svg, _ = svg_render.render_svg(doc)
    svg_render.export_pdf(svg, path, plugin_manager.export_settings())


def _write_png(doc: MapDocument, path: str) -> None:
    svg_render.export_raster(doc, path, "png")


def _write_jpg(doc: MapDocument, path: str) -> None:
    svg_render.export_raster(doc, path, "jpg")


def _write_mmap(doc: MapDocument, path: str) -> None:
    mindmanager.write_mindmanager(doc, path, zipped=True)


def _write_mmat(doc: MapDocument, path: str) -> None:
    mindmanager.write_mindmanager(doc, path, zipped=True)


FORMATS: dict[str, FormatSpec] = {
    "opml": FormatSpec("opml", "OPML 大纲", outline_fmt.parse_opml, outline_fmt.write_opml),
    "xmind": FormatSpec("xmind", "XMind", xmind_fmt.parse_xmind, xmind_fmt.write_xmind),
    "mm": FormatSpec("mm", "FreeMind / Freeplane", outline_fmt.parse_freemind, outline_fmt.write_freemind),
    "mmap": FormatSpec("mmap", "MindManager 导图", mindmanager.parse_mindmanager, _write_mmap),
    "xmmap": FormatSpec("xmmap", "MindManager XML 导图", mindmanager.parse_mindmanager,
                        lambda d, p: mindmanager.write_mindmanager(d, p, zipped=False)),
    "mmat": FormatSpec("mmat", "MindManager 模板", mindmanager.parse_mindmanager, _write_mmat),
    "xmmat": FormatSpec("xmmat", "MindManager XML 模板", mindmanager.parse_mindmanager,
                        lambda d, p: mindmanager.write_mindmanager(d, p, zipped=False)),
    "twdx": FormatSpec("twdx", "MindMapper XML 导图", mindmapper.parse_twdx, mindmapper.write_twdx),
    "md": FormatSpec("md", "Markdown", markdown_fmt.parse_markdown, markdown_fmt.write_markdown),
    "markdown": FormatSpec("markdown", "Markdown", markdown_fmt.parse_markdown, markdown_fmt.write_markdown),
    "svg": FormatSpec("svg", "SVG 矢量图", svg_render.parse_svg, _write_svg, vector=True),
    "pdf": FormatSpec("pdf", "PDF 文档（矢量）", None, _write_pdf),
    "png": FormatSpec("png", "PNG 位图", None, _write_png),
    "jpg": FormatSpec("jpg", "JPEG 位图", None, _write_jpg),
    "jpeg": FormatSpec("jpeg", "JPEG 位图", None, _write_jpg),
}

for _ext, _label in generic_tree.GENERIC_EXTENSIONS.items():
    FORMATS[_ext] = FormatSpec(
        _ext, _label,
        lambda path, ext=_ext: generic_tree.read_generic(path, ext),
        None,
    )

#: 启动时加载外部插件；重复调用是安全的。
plugin_manager.load_all()


def available_formats() -> dict[str, FormatSpec]:
    """返回内置格式与已启用插件格式的合并视图。"""
    result = dict(FORMATS)
    for ext, plugin in plugin_manager.formats.items():
        if not plugin.enabled or ext in result:
            continue
        result[ext] = FormatSpec(
            ext=ext,
            label=plugin.label or plugin.name or ext.upper(),
            reader=plugin.reader,
            writer=plugin.writer,
            vector=plugin.vector,
        )
    return result


class _FormatNames:
    """动态格式名列表，使插件在运行时注册后立即可见于 GUI/CLI。"""

    def __init__(self, predicate) -> None:
        self._predicate = predicate

    def _exts(self) -> list[str]:
        return [ext for ext, spec in available_formats().items() if self._predicate(spec)]

    def __iter__(self):
        return iter(self._exts())

    def __len__(self) -> int:
        return len(self._exts())

    def __contains__(self, item: object) -> bool:
        return item in self._exts()

    def __getitem__(self, index: int) -> str:
        return self._exts()[index]

    def __repr__(self) -> str:
        return repr(self._exts())


READABLE = _FormatNames(lambda spec: spec.reader is not None)
WRITABLE = _FormatNames(lambda spec: spec.writer is not None)


def file_filter() -> str:
    """生成包含插件格式的文件选择过滤器。"""
    exts = list(dict.fromkeys(ext for ext, spec in available_formats().items()
                              if spec.reader is not None))
    return ("思维导图文件 (" + " ".join(f"*.{ext}" for ext in exts) + ");;"
            "所有文件 (*.*)")


#: 兼容旧调用方；需要包含运行时新增插件时请使用 file_filter()。
FILE_FILTER = file_filter()


def detect_format(path: str) -> str:
    ext = Path(path).suffix.lower().lstrip(".")
    data = read_bytes(path)
    if ext in generic_tree.GENERIC_EXTENSIONS:
        return ext
    # 插件格式优先按扩展名识别；没有扩展名时再交给 sniff 钩子按内容识别
    plugin_spec = plugin_manager.formats.get(ext)
    if plugin_spec is not None and plugin_spec.enabled and plugin_spec.reader:
        return ext
    if ext not in FORMATS:
        for plugin_ext, plugin in plugin_manager.formats.items():
            if not plugin.enabled or plugin.reader is None or plugin.sniff is None:
                continue
            try:
                if plugin.sniff(path, data):
                    return plugin_ext
            except Exception as exc:  # noqa: BLE001 - 嗅探失败不应阻断打开
                plugin_manager.warn(f"格式插件 {plugin.name} sniff(): {exc}")
    if ext == "xmind":
        return "xmind"
    if ext == "opml":
        return "opml"
    if ext in ("md", "markdown", "txt"):
        return "md"
    if ext == "svg":
        return "svg"
    if ext in ("mmap", "xmmap", "mmat", "xmmat"):
        if not zipfile.is_zipfile(path) and data[:256].lstrip()[:1] == b"<":
            head = data[:512].decode("utf-8", errors="replace").lower()
            if "<opml" in head:
                return "opml"
            if "<map " in head or "<map>" in head:
                return "mm"
        return ext
    if ext == "twdx":
        return "twdx"
    if ext == "mm":
        if zipfile.is_zipfile(path):
            return "mmap"  # 新版 MindMaster .mm 容器，按 MindManager XML 结构尝试解析
        return "mm"
    # 未知扩展名：按内容猜测
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "content.json" in names or "content.xml" in names:
                return "xmind"
            if any(n.lower().endswith("document.xml") for n in names):
                return "mmap"
    head = data[:1024].decode("utf-8", errors="replace").lower()
    if "<opml" in head:
        return "opml"
    if "<map " in head or "<map>" in head:
        return "mm"
    if "<svg" in head:
        return "svg"
    return "md"


def read_document(path: str, fmt: str | None = None) -> MapDocument:
    fmt = fmt or detect_format(path)
    formats = available_formats()
    if fmt not in formats or formats[fmt].reader is None:
        raise ValueError(f"暂不支持读取格式: {fmt}")
    doc = formats[fmt].reader(path)  # type: ignore[misc]
    doc.source_format = fmt
    doc.source_path = str(path)
    return doc


def write_document(doc: MapDocument, path: str, fmt: str | None = None) -> str:
    fmt = fmt or Path(path).suffix.lower().lstrip(".")
    formats = available_formats()
    if fmt not in formats or formats[fmt].writer is None:
        raise ValueError(f"暂不支持写出格式: {fmt}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    formats[fmt].writer(doc, path)  # type: ignore[misc]
    return path

"""图片资源处理：识别、尺寸解析、嵌入数据与导出辅助。

节点图片以字典保存，便于随 SVG 元数据、XMind 资源包一起往返：

    {
        "data": "<base64>",
        "mime": "image/png",
        "name": "photo.png",
        "width": 800,
        "height": 600,
        "display_width": 240,   # 可选
        "display_height": 180,
    }
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
import struct
from pathlib import Path
from typing import Any

MIME_BY_EXT = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "svg": "image/svg+xml",
    "webp": "image/webp",
}
EXT_BY_MIME = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/svg+xml": "svg",
    "image/webp": "webp",
}
SUPPORTED_EXTENSIONS = tuple(MIME_BY_EXT)
MAX_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_WIDTH = 240.0
DEFAULT_MAX_HEIGHT = 200.0


class ImageError(ValueError):
    """图片无法读取或格式不受支持。"""


def sniff_mime(data: bytes) -> str:
    """按文件头识别图片格式；SVG 需要少量文本检查。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    head = data[:2048].lstrip()
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:].lstrip()
    if head.startswith(b"<"):
        text = head.decode("utf-8", errors="replace").lower()
        if "<svg" in text or ("<?xml" in text and "svg" in text):
            return "image/svg+xml"
    raise ImageError("不支持的图片格式（支持 JPG/JPEG/PNG/GIF/SVG/WebP）")


def _png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24:
        raise ImageError("PNG 文件不完整")
    return struct.unpack(">II", data[16:24])


def _gif_size(data: bytes) -> tuple[int, int]:
    if len(data) < 10:
        raise ImageError("GIF 文件不完整")
    return struct.unpack("<HH", data[6:10])


def _jpeg_size(data: bytes) -> tuple[int, int]:
    pos = 2
    length = len(data)
    while pos + 4 < length:
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        pos += 2
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > length:
            break
        segment = struct.unpack(">H", data[pos:pos + 2])[0]
        if segment < 2:
            break
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF) and pos + 7 <= length:
            height, width = struct.unpack(">HH", data[pos + 3:pos + 7])
            return width, height
        pos += segment
    raise ImageError("无法读取 JPEG 尺寸")


def _webp_size(data: bytes) -> tuple[int, int]:
    if len(data) < 30:
        raise ImageError("WebP 文件不完整")
    kind = data[12:16]
    if kind == b"VP8X" and len(data) >= 30:
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    if kind == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return width, height
    if kind == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
        return width, height
    raise ImageError("无法读取 WebP 尺寸")


_SVG_LENGTH = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)")


def _svg_size(text: str) -> tuple[int, int]:
    """从 width/height 或 viewBox 提取尺寸；无单位时按像素处理。"""
    head = text[:8192]
    width = height = 0.0
    match = re.search(r"<svg\b[^>]*", head, re.I | re.S)
    tag = match.group(0) if match else head
    for name in ("width", "height"):
        attr = re.search(rf"\b{name}\s*=\s*['\"]([^'\"]+)['\"]", tag, re.I)
        if attr:
            value = _SVG_LENGTH.match(attr.group(1))
            if value:
                number = float(value.group(1))
                if name == "width":
                    width = number
                else:
                    height = number
    if (width <= 0 or height <= 0):
        view_box = re.search(r"\bviewBox\s*=\s*['\"]([^'\"]+)['\"]", tag, re.I)
        if view_box:
            parts = re.split(r"[\s,]+", view_box.group(1).strip())
            if len(parts) == 4:
                try:
                    vb_w, vb_h = float(parts[2]), float(parts[3])
                    width = width or vb_w
                    height = height or vb_h
                except ValueError:
                    pass
    return max(1, round(width or 320)), max(1, round(height or 240))


def dimensions(data: bytes, mime: str | None = None) -> tuple[int, int]:
    mime = mime or sniff_mime(data)
    if mime == "image/png":
        return _png_size(data)
    if mime == "image/jpeg":
        return _jpeg_size(data)
    if mime == "image/gif":
        return _gif_size(data)
    if mime == "image/webp":
        return _webp_size(data)
    if mime == "image/svg+xml":
        return _svg_size(data.decode("utf-8", errors="replace"))
    raise ImageError(f"不支持的图片 MIME: {mime}")


def read_image_file(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise ImageError(f"无法读取图片: {exc}") from exc
    if not data:
        raise ImageError("图片文件为空")
    if len(data) > MAX_BYTES:
        raise ImageError(f"图片超过 {MAX_BYTES // (1024 * 1024)} MB 限制")
    mime = sniff_mime(data)
    if source.suffix.lower().lstrip(".") in ("svg",) and mime != "image/svg+xml":
        raise ImageError("文件扩展名是 SVG，但内容不是有效的 SVG")
    width, height = dimensions(data, mime)
    return {
        "data": base64.b64encode(data).decode("ascii"),
        "mime": mime,
        "name": source.name,
        "width": width,
        "height": height,
    }


def from_bytes(data: bytes, name: str = "image") -> dict[str, Any]:
    mime = sniff_mime(data)
    width, height = dimensions(data, mime)
    return {
        "data": base64.b64encode(data).decode("ascii"),
        "mime": mime,
        "name": name or "image",
        "width": width,
        "height": height,
    }


def to_bytes(image: dict[str, Any] | None) -> bytes:
    if not image or not image.get("data"):
        return b""
    try:
        return base64.b64decode(str(image["data"]), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageError("图片数据损坏") from exc


def data_uri(image: dict[str, Any]) -> str:
    mime = str(image.get("mime") or "application/octet-stream")
    return f"data:{mime};base64,{image.get('data', '')}"


def mime_of(image: dict[str, Any] | None) -> str:
    if not image:
        return ""
    mime = str(image.get("mime") or "")
    if mime:
        return mime
    try:
        return sniff_mime(to_bytes(image))
    except ImageError:
        return ""


def extension_of(image: dict[str, Any] | None) -> str:
    return EXT_BY_MIME.get(mime_of(image), "bin")


def display_size(image: dict[str, Any] | None,
                 max_width: float = DEFAULT_MAX_WIDTH,
                 max_height: float = DEFAULT_MAX_HEIGHT) -> tuple[float, float]:
    """计算节点内显示尺寸，保持宽高比，默认不放大。"""
    if not image:
        return (0.0, 0.0)
    try:
        width = float(image.get("width") or 0)
        height = float(image.get("height") or 0)
        display_w = float(image.get("display_width") or 0)
        display_h = float(image.get("display_height") or 0)
    except (TypeError, ValueError):
        width = height = display_w = display_h = 0.0
    if display_w > 0 and display_h > 0:
        return (max(20.0, round(display_w, 2)),
                max(20.0, round(display_h, 2)))
    if width <= 0 or height <= 0:
        return (0.0, 0.0)
    scale = min(1.0, max_width / width, max_height / height)
    return (max(20.0, round(width * scale, 2)),
            max(20.0, round(height * scale, 2)))


def resource_name(image: dict[str, Any], existing: set[str] | None = None) -> str:
    """为 XMind 等资源包生成稳定、无冲突的文件名。"""
    data = to_bytes(image)
    digest = hashlib.sha1(data).hexdigest()[:12]
    ext = extension_of(image)
    base = f"image-{digest}.{ext}"
    if not existing:
        return base
    name = base
    index = 2
    while name in existing:
        name = f"image-{digest}-{index}.{ext}"
        index += 1
    return name


def is_embedded_format(fmt: str) -> bool:
    """支持把图片真正写入文件的格式。"""
    return fmt.lower() in {"xmind", "svg", "pdf", "png", "jpg", "jpeg"}

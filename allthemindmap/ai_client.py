"""AI 思维导图助手：API 客户端、文件提取、提示词与 JSON 树解析。

插件只负责声明预设/提示词；本模块负责实际网络请求和把模型返回的
结构化主题树转换成 ``MapDocument``。
"""
from __future__ import annotations

import base64
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Iterable

from . import images
from .model import MapDocument, MindNode
from .registry import read_document

MAX_RESPONSE = 1024 * 1024
MAX_FILE_CHARS = 12000
MAX_TOTAL_CHARS = 60000
MAX_FILES = 24


class AIError(RuntimeError):
    """AI 请求或响应处理失败。"""


def _join_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if isinstance(item.get("text"), str):
                    parts.append(item["text"])
                elif isinstance(item.get("content"), str):
                    parts.append(item["content"])
        return "".join(parts)
    return ""


def _request_json(url: str, payload: dict, key: str,
                  timeout: int = 120) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "AllTheMindMap-AI/1.0",
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE)
            return json.loads(body.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(2000).decode("utf-8", errors="replace")
        raise AIError(f"API HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise AIError(f"API 连接失败：{exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise AIError(f"API 返回的不是 JSON：{exc}") from exc


def http_request(url: str, method: str = "GET", headers: dict | None = None,
                 body: bytes | str | dict | None = None,
                 timeout: int = 60) -> str:
    """通用 HTTP 原语，供 schema 4 工作流使用。"""
    if not url:
        raise AIError("HTTP URL 为空")
    data = None
    request_headers = {"User-Agent": "AllTheMindMap-Workflow/1.0"}
    if headers:
        request_headers.update({str(k): str(v) for k, v in headers.items()})
    if isinstance(body, dict):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    elif isinstance(body, str):
        data = body.encode("utf-8")
    elif isinstance(body, bytes):
        data = body
    request = urllib.request.Request(
        url, data=data, headers=request_headers, method=method.upper()
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(MAX_RESPONSE).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace")
        raise AIError(f"HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise AIError(f"HTTP 连接失败：{exc.reason}") from exc


def _chat_endpoint(url: str) -> str:
    value = (url or "").strip().rstrip("/")
    if not value:
        raise AIError("请先填写文字模型 API URL")
    if value.endswith("/chat/completions"):
        return value
    return value + "/chat/completions"


def _openai_response_text(data: dict) -> str:
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if isinstance(message, dict):
            content = _join_content(message.get("content"))
            if content.strip():
                return content.strip()
    output = _join_content(data.get("output_text"))
    if output.strip():
        return output.strip()
    raise AIError("API 返回中没有可用的文本内容")


def _gemini_response_text(data: dict) -> str:
    candidates = data.get("candidates")
    if isinstance(candidates, list) and candidates:
        content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
        parts = content.get("parts") if isinstance(content, dict) else None
        text = _join_content(parts)
        if text.strip():
            return text.strip()
    raise AIError("Gemini 返回中没有可用的文本内容")


def call_text(url: str, model: str, key: str, prompt: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 4096,
    }
    data = _request_json(_chat_endpoint(url), payload, key)
    return _openai_response_text(data)


def _openai_vision(url: str, model: str, key: str, prompt: str,
                   pictures: list[dict]) -> str:
    content: list[dict] = [{"type": "text", "text": prompt}]
    for picture in pictures:
        content.append({
            "type": "image_url",
            "image_url": {"url": images.data_uri(picture)},
        })
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.1,
        "max_tokens": 4096,
    }
    data = _request_json(_chat_endpoint(url), payload, key)
    return _openai_response_text(data)


def _gemini_vision(base_url: str, model: str, key: str, prompt: str,
                   pictures: list[dict]) -> str:
    if not key:
        raise AIError("Gemini API Key 为空")
    parts: list[dict] = [{"text": prompt}]
    for picture in pictures:
        mime = images.mime_of(picture) or "image/png"
        raw = base64.b64encode(images.to_bytes(picture)).decode("ascii")
        parts.append({"inline_data": {"mime_type": mime, "data": raw}})
    url = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    url = f"{url}/models/{model}:generateContent?key={urllib.parse.quote(key)}"
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096},
    }
    data = _request_json(url, payload, "")
    return _gemini_response_text(data)


def call_vision(provider: dict, key: str, prompt: str,
                pictures: list[dict]) -> str:
    kind = str(provider.get("kind") or "openai").lower()
    url = str(provider.get("url") or provider.get("base_url") or "")
    model = str(provider.get("model") or "")
    if not model:
        raise AIError("视觉模型未配置模型 ID")
    if not pictures:
        raise AIError("没有可分析的图片")
    if kind == "gemini":
        return _gemini_vision(url, model, key, prompt, pictures)
    return _openai_vision(url, model, key, prompt, pictures)


def parse_tree(text: str) -> MindNode:
    """从模型输出中提取 JSON 主题树，容忍 Markdown 代码围栏和前后说明。"""
    value = (text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.I)
        value = re.sub(r"\s*```$", "", value)
    starts = [i for i in (value.find("{"), value.find("[")) if i >= 0]
    if not starts:
        raise AIError("AI 响应中没有 JSON 对象")
    start = min(starts)
    end = max(value.rfind("}"), value.rfind("]"))
    if end <= start:
        raise AIError("AI 响应中的 JSON 不完整")
    try:
        data = json.loads(value[start:end + 1])
    except json.JSONDecodeError as exc:
        raise AIError(f"AI 返回的 JSON 无法解析：{exc}") from exc
    if isinstance(data, dict):
        for key in ("mindmap", "map", "data", "root"):
            if isinstance(data.get(key), (dict, list)):
                data = data[key]
                break
    if isinstance(data, list):
        data = {"title": "AI 思维导图", "children": data}
    if not isinstance(data, dict):
        raise AIError("AI 返回的 JSON 不是主题树")

    nodes = 0

    def build(item: Any, depth: int = 0) -> MindNode:
        nonlocal nodes
        nodes += 1
        if nodes > 500 or depth > 12:
            return MindNode(title="…")
        if isinstance(item, str):
            return MindNode(title=item.strip() or "未命名主题")
        if not isinstance(item, dict):
            return MindNode(title=str(item))
        title = str(
            item.get("title") or item.get("name") or item.get("topic")
            or item.get("label") or "未命名主题"
        ).strip()
        note = str(item.get("note") or item.get("description") or "").strip()
        node = MindNode(title=title or "未命名主题", note=note)
        children = item.get("children")
        if children is None:
            children = item.get("topics") or item.get("subtopics") or []
        if isinstance(children, dict):
            children = children.get("attached") or children.get("topics") or []
        if isinstance(children, list):
            node.children = [build(child, depth + 1) for child in children]
        return node

    return build(data)


def make_document(text: str, title: str = "") -> MapDocument:
    root = parse_tree(text)
    if title and root.title in ("AI 思维导图", "未命名主题"):
        root.title = title
    return MapDocument(root=root, title=root.title or title or "AI 思维导图")


def render_prompt(template: str, **values: Any) -> str:
    result = str(template or "")
    for key, value in values.items():
        result = result.replace("{" + key + "}", str(value))
    return result


# --------------------------------------------------------------------------
# 文件读取
# --------------------------------------------------------------------------

TEXT_EXTS = {
    "txt", "md", "markdown", "csv", "tsv", "json", "xml", "html", "htm",
    "yaml", "yml", "ini", "log", "rst", "tex", "py", "js", "ts", "java",
    "c", "cpp", "h", "hpp", "cs", "go", "rs", "sql",
}
MINDMAP_EXTS = {
    "opml", "xmind", "mm", "mmap", "xmmap", "mmat", "xmmat", "twdx",
    "svg",
}
OOXML_EXTS = {"docx", "pptx", "xlsx"}


def _xml_text(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"<w:tab[^>]*/>", "\t", text)
    text = re.sub(r"<w:br[^>]*/>", "\n", text)
    text = re.sub(r"</(?:w:p|a:p|text:p|row)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(re.sub(r"[ \t]+", " ", text)).strip()


def _ooxml_text(path: Path) -> str:
    chunks: list[str] = []
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        for name in names:
            lower = name.lower()
            if lower.endswith(".xml") and (
                "document" in lower or "slide" in lower or "sharedstrings" in lower
            ):
                chunks.append(_xml_text(zf.read(name)))
    return "\n".join(chunk for chunk in chunks if chunk)


def _pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception as exc:
        raise AIError(
            "读取 PDF 需要安装 pypdf（pip install pypdf）；"
            "也可以先把 PDF 转成文本或 Markdown 再分析。"
        ) from exc
    reader = PdfReader(str(path))
    pages: list[str] = []
    for page in reader.pages[:80]:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            continue
    return "\n".join(pages).strip()


def flatten_document(doc: MapDocument) -> str:
    lines: list[str] = []

    def walk(node: MindNode, depth: int = 0) -> None:
        lines.append("  " * depth + node.title)
        if node.note:
            lines.append("  " * (depth + 1) + "备注: " + node.note)
        for child in node.children:
            walk(child, depth + 1)

    walk(doc.root)
    return "\n".join(lines)


def read_source_text(path: str | Path) -> str:
    source = Path(path)
    ext = source.suffix.lower().lstrip(".")
    if ext in MINDMAP_EXTS:
        return flatten_document(read_document(str(source)))
    if ext == "pdf":
        return _pdf_text(source)
    if ext in OOXML_EXTS:
        return _ooxml_text(source)
    if ext in TEXT_EXTS or ext == "":
        data = source.read_bytes()
        for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = data.decode("utf-8", errors="replace")
        if ext in ("html", "htm"):
            text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text,
                          flags=re.I | re.S)
            text = re.sub(r"<[^>]+>", " ", text)
            text = html.unescape(text)
        return text
    raise AIError(f"暂不支持读取该文件类型：{source.suffix or '(无扩展名)'}")


def file_summary(path: str | Path, limit: int = MAX_FILE_CHARS) -> dict:
    source = Path(path)
    text = re.sub(r"\n{3,}", "\n\n", read_source_text(source)).strip()
    truncated = len(text) > limit
    return {
        "name": source.name,
        "path": str(source),
        "text": text[:limit],
        "truncated": truncated,
    }


def iter_folder_files(folder: str | Path, max_files: int = MAX_FILES) -> list[Path]:
    root = Path(folder)
    allowed = TEXT_EXTS | MINDMAP_EXTS | OOXML_EXTS | {"pdf"}
    skip_dirs = {".git", ".svn", "__pycache__", "node_modules", ".venv", "venv"}
    found: list[Path] = []
    for path in sorted(root.rglob("*")):
        if len(found) >= max_files:
            break
        if not path.is_file():
            continue
        if any(part in skip_dirs or part.startswith(".") for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower().lstrip(".") in allowed and path.stat().st_size <= 40 * 1024 * 1024:
            found.append(path)
    return found


def pack_files(files: list[dict], max_total: int = MAX_TOTAL_CHARS) -> str:
    chunks: list[str] = []
    used = 0
    for item in files:
        block = f"### {item['name']}\n{item['text']}"
        if used + len(block) > max_total:
            remain = max_total - used
            if remain > 1000:
                chunks.append(block[:remain] + "\n[内容已截断]")
            break
        chunks.append(block)
        used += len(block)
    return "\n\n".join(chunks)


def prepare_vision_image(image: dict) -> dict:
    """把 SVG 转成 PNG，避免视觉接口不接受 SVG。"""
    if images.mime_of(image) != "image/svg+xml":
        return image
    try:
        from PySide6.QtCore import QByteArray, QRectF
        from PySide6.QtGui import QColor, QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer

        renderer = QSvgRenderer(QByteArray(images.to_bytes(image)))
        if not renderer.isValid():
            return image
        size = renderer.defaultSize()
        scale = min(1.0, 1400 / max(1, max(size.width(), size.height())))
        width = max(1, int(size.width() * scale))
        height = max(1, int(size.height() * scale))
        result = QImage(width, height, QImage.Format.Format_ARGB32)
        result.fill(QColor("#ffffff"))
        painter = QPainter(result)
        renderer.render(painter, QRectF(0, 0, width, height))
        painter.end()
        from PySide6.QtCore import QBuffer

        buffer = QBuffer()
        buffer.open(QBuffer.OpenModeFlag.WriteOnly)
        result.save(buffer, "PNG")
        buffer.close()
        raw = bytes(buffer.data())
        return images.from_bytes(raw, Path(str(image.get("name") or "image")).stem + ".png")
    except Exception:
        return image

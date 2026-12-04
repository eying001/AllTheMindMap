"""Markdown 与思维导图互转：标题与缩进列表映射为父子主题。"""
from __future__ import annotations

import re
from pathlib import Path

from ..model import MindNode, MapDocument
from .common import clean_text, new_document, read_text


def parse_markdown(path: str) -> MapDocument:
    lines = read_text(path).splitlines()
    root = MindNode(title=Path(path).stem)
    stack: list[tuple[int, MindNode]] = [(0, root)]
    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            continue
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        bullet = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.+)$", line)
        if heading:
            level = len(heading.group(1))
            title = clean_text(heading.group(2))
            node = MindNode(title=title)
            while len(stack) > 1 and stack[-1][0] >= level:
                stack.pop()
            stack[-1][1].children.append(node)
            stack.append((level, node))
        elif bullet:
            indent = len(bullet.group(1).replace("\t", "  "))
            title = clean_text(bullet.group(3).replace("**", "").replace("`", ""))
            parent_level, parent = stack[-1]
            level = parent_level + 1 + indent // 2
            node = MindNode(title=title)
            while len(stack) > 1 and stack[-1][0] >= level:
                stack.pop()
            stack[-1][1].children.append(node)
            stack.append((level, node))
    if not root.children:
        raise ValueError("Markdown 中没有找到标题或列表项")
    if len(root.children) == 1:
        # 单一顶层标题直接作为中心主题，避免多出一层虚拟节点
        root = root.children[0]
    return new_document(root, "markdown", path, root.title)


def write_markdown(doc: MapDocument, path: str) -> None:
    lines: list[str] = []

    def build(node: MindNode, depth: int) -> None:
        title = node.title.replace("\n", " ")
        if depth <= 6:
            lines.append("#" * depth + " " + title)
        else:
            lines.append("  " * (depth - 7) + "- " + title)
        if node.note:
            lines.append("")
            lines.append("> " + node.note.replace("\n", " "))
            lines.append("")
        for child in node.children:
            build(child, depth + 1)

    build(doc.root, 1)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")

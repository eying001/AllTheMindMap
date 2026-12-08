"""节点文字中的显式换行标记。

- 普通 ``\\n``：换行，渲染时不显示这两个字符。
- ``$\\n``：显示字面量 ``\\n``，不换行；``$`` 只在这个位置被消耗。
- 没有换行标记时保持单行，不做自动折行。
"""
from __future__ import annotations


def expand_title_lines(value: str) -> list[str]:
    text = str(value or "")
    lines: list[str] = []
    current: list[str] = []
    index = 0
    while index < len(text):
        if text.startswith("$\\n", index):
            current.append("\\n")
            index += 3
            continue
        if text.startswith("\\n", index):
            lines.append("".join(current))
            current = []
            index += 2
            continue
        char = text[index]
        if char == "\n":
            lines.append("".join(current))
            current = []
            index += 1
            continue
        if char == "\r":
            index += 1
            if index < len(text) and text[index] == "\n":
                index += 1
            lines.append("".join(current))
            current = []
            continue
        current.append(char)
        index += 1
    lines.append("".join(current))
    return lines or [""]

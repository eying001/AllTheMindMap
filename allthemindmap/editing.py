"""思维导图的纯逻辑编辑操作（不依赖界面，便于测试与 CLI 复用）。"""
from __future__ import annotations

from .model import MapDocument, MindNode, new_id


def parent_of(doc: MapDocument, node: MindNode) -> MindNode | None:
    """返回节点的父节点；根节点返回 None。"""
    if node is doc.root:
        return None
    for parent in doc.root.walk():
        if node in parent.children:
            return parent
    return None


def index_of(parent: MindNode, node: MindNode) -> int:
    for index, child in enumerate(parent.children):
        if child is node:
            return index
    return -1


def add_child(doc: MapDocument, node: MindNode, title: str = "新主题") -> MindNode:
    child = MindNode(title=title or "新主题", id=new_id())
    node.children.append(child)
    return child


def add_sibling(doc: MapDocument, node: MindNode, title: str = "新主题") -> MindNode | None:
    parent = parent_of(doc, node)
    if parent is None:
        return None
    sibling = MindNode(title=title or "新主题", id=new_id())
    index = index_of(parent, node)
    parent.children.insert(index + 1, sibling)
    return sibling


def move_under(doc: MapDocument, node: MindNode, target: MindNode) -> bool:
    """把节点及其整个子树移动到 target 下面。"""
    if node is doc.root or node is target:
        return False
    if target is node or target in list(node.walk()):
        return False
    parent = parent_of(doc, node)
    if parent is None:
        return False
    parent.children.remove(node)
    target.children.append(node)
    return True


def delete_node(doc: MapDocument, node: MindNode) -> bool:
    """删除非根节点；成功返回 True。"""
    parent = parent_of(doc, node)
    if parent is None:
        return False
    parent.children.remove(node)
    return True


def rename_node(doc: MapDocument, node: MindNode, title: str) -> None:
    title = (title or "").strip()
    if not title:
        return
    node.title = title
    if node is doc.root:
        doc.title = title


def set_note(doc: MapDocument, node: MindNode, note: str) -> None:
    node.note = note or ""


def move_sibling(doc: MapDocument, node: MindNode, delta: int) -> bool:
    """在同级节点中上移（-1）或下移（+1）。"""
    parent = parent_of(doc, node)
    if parent is None or delta == 0:
        return False
    index = index_of(parent, node)
    target = index + delta
    if index < 0 or target < 0 or target >= len(parent.children):
        return False
    parent.children[index], parent.children[target] = parent.children[target], parent.children[index]
    return True


def set_side(doc: MapDocument, node: MindNode, side: str) -> bool:
    """设置根节点子节点所在的分支方向。"""
    if parent_of(doc, node) is not doc.root:
        return False
    if side not in ("left", "right"):
        return False
    node.side = side
    return True

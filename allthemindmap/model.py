"""统一思维导图数据模型：所有格式最终都归一为一棵树。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator
import uuid


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class MindNode:
    title: str = ""
    id: str = field(default_factory=new_id)
    children: list["MindNode"] = field(default_factory=list)
    fill: str = ""          # 节点填充色，空串表示按层级自动配色
    border: str = ""        # 节点边框色
    text_color: str = ""    # 文字颜色
    font_family: str = ""   # 节点文字字体；空串表示跟随文档/主题
    font_size: float | None = None  # 节点文字字号；None 表示按层级自动
    note: str = ""          # 备注
    side: str = ""          # 根节点子节点的左右提示: left / right
    #: 插件扩展字段：分支长度；普通思维导图布局与渲染不使用
    branch_length: float | None = None
    #: 插件扩展字段：节点注释（如 group=深海; heatmap=0.8; symbol=★）
    annotations: dict[str, str] = field(default_factory=dict)
    #: 手动位置偏移（相对自动布局位置），由节点拖拽/插件写入
    offset_x: float | None = None
    offset_y: float | None = None
    #: 显式节点形状与参数，覆盖主题插件；见 shapes.py
    shape: str = ""
    shape_params: dict = field(default_factory=dict)
    #: 节点图片（内嵌 base64）；见 images.py
    image: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        # 很多格式（如 OPML）没有节点 id，必须补全，否则布局与 SVG 会互相覆盖
        if not self.id:
            self.id = new_id()

    def walk(self) -> Iterator["MindNode"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, key: str) -> "MindNode | None":
        """按 id 或完整标题查找节点。"""
        for node in self.walk():
            if node.id == key or node.title == key:
                return node
        return None

    @property
    def leaf_count(self) -> int:
        if not self.children:
            return 1
        return sum(c.leaf_count for c in self.children)

    def __repr__(self) -> str:
        return f"MindNode({self.title!r}, children={len(self.children)})"


@dataclass
class MapDocument:
    root: MindNode
    title: str = "思维导图"
    source_format: str = ""
    source_path: str = ""
    #: 插件扩展数据（如插件布局配置），不参与普通格式转换
    meta: dict = field(default_factory=dict)

    @property
    def node_count(self) -> int:
        return sum(1 for _ in self.root.walk())

    def find(self, key: str) -> MindNode | None:
        return self.root.find(key)

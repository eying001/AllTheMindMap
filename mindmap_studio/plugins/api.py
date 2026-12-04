"""宿主内部插件对象契约（插件作者只需编写 JSON）。

插件作者唯一需要遵守的是 ``api_version``：宿主接受 ``<= API_VERSION`` 的插件，
旧版 ``1`` 插件继续可用。版本 ``2`` 新增进化树布局、注释、图例、导出等扩展点。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Protocol

if TYPE_CHECKING:  # 避免与主程序模块形成循环依赖
    from ..layout import LaidEdge, LayoutResult
    from ..model import MapDocument

#: 当前插件接口版本。插件声明版本不得高于此值。
API_VERSION = 3

#: 额外插件目录的环境变量名（多个目录用系统路径分隔符分隔）。
PLUGIN_PATH_ENV = "MINDMAP_STUDIO_PLUGINS"


@dataclass
class NodeStyle:
    """主题插件可对单个节点覆盖的显示样式；``None``/空串表示沿用原值。"""

    fill: str | None = None
    border: str | None = None
    text_color: str | None = None
    font_family: str | None = None
    font_size: int | None = None
    font_weight: int | None = None
    radius: int | None = None
    #: round（默认圆角矩形）、rect、ellipse、diamond、hexagon、dot
    shape: str = ""
    stroke_width: float | None = None
    stroke_dasharray: str = ""
    opacity: float | None = None
    #: 追加在该节点 SVG 分组内的原始 SVG 片段，可用于图标等装饰
    extra_svg: str = ""
    # ---- API v2：进化树 / 注释系统 ----
    #: 条纹图案 ID，渲染为 fill=url(#id)
    stripe: str = ""
    #: 热力图数值（0~1），由插件规则映射为颜色后写入 fill
    heatmap: float | None = None
    #: 节点旁绘制的符号（如 ★、●）
    symbol: str = ""
    #: 该节点入边的颜色/宽度；进化树中可单独调整分支样式
    branch_color: str | None = None
    branch_width: float | None = None
    #: 标签相对节点中心的偏移、锚点与旋转
    label_dx: float | None = None
    label_dy: float | None = None
    label_anchor: str = ""
    label_rotate: float | None = None
    # ---- 形状参数（由 shapes.py 解析，节点自身设置优先）----
    width: float | None = None
    height: float | None = None
    #: 菱形边长；给出时自动换算外接矩形
    side: float | None = None
    #: 正多边形边数
    sides: int | None = None
    #: 多角星角数
    star_points: int | None = None
    outer_radius: float | None = None
    inner_radius: float | None = None
    #: 多角星内外半径比（0~1）
    inner_ratio: float | None = None
    rotation: float | None = None
    #: 三角形朝向：up/down/left/right
    direction: str = ""
    #: 钢笔曲线控制点，归一化到 0~1
    pen_points: list = field(default_factory=list)
    smooth: bool | None = None
    tension: float | None = None


@dataclass
class EdgeStyle:
    """主题插件可对单条连线覆盖的样式。"""

    color: str | None = None
    width: float | None = None
    dasharray: str = ""
    opacity: float | None = None
    #: 进化树分支标签（如分支长度）
    label: str = ""
    #: 连线弯曲程度，仅进化树布局使用
    curvature: float | None = None


@dataclass
class Plugin:
    """所有插件的基类。"""

    name: str
    version: str = "1.0.0"
    description: str = ""
    api_version: int = API_VERSION
    enabled: bool = True
    #: 加载器自动填写：插件文件或 entry point 的来源
    source: str = ""

    def setup(self, api: "PluginAPI") -> None:
        """可选钩子：通过 ``api.register_*`` 注册扩展。"""


@dataclass
class FormatPlugin(Plugin):
    """新增一种可读取/可写出的文件格式。

    ``reader(path) -> MapDocument``、``writer(doc, path) -> None``。
    ``sniff(path, data) -> bool`` 用于按文件内容识别扩展名未知的文件。
    """

    extensions: tuple[str, ...] = ()
    label: str = ""
    reader: Callable[[str], "MapDocument"] | None = None
    writer: Callable[["MapDocument", str], None] | None = None
    sniff: Callable[[str, bytes], bool] | None = None
    vector: bool = False


@dataclass
class ThemePlugin(Plugin):
    """思维导图/树状图的显示美化插件。"""

    #: 数值越小越先执行，默认 100
    priority: int = 100

    def decorate(self, doc: "MapDocument", result: "LayoutResult") -> None:
        """在渲染前调整样式。应写成幂等操作，重复调用结果一致。"""

    def edge_style(self, edge: "LaidEdge", result: "LayoutResult") -> EdgeStyle | None:
        """返回该连线的样式覆盖；返回 ``None`` 表示不修改。"""

    def svg_defs(self) -> str:
        """返回插入到 SVG 中的原始片段，例如 ``<defs>…</defs>``。"""

    def legend_items(self, doc: "MapDocument", result: "LayoutResult") -> list[dict] | None:
        """返回图例条目；``None`` 表示未提供。"""

    def export_settings(self) -> dict:
        """返回出版级导出默认设置。"""


@dataclass
class PhyloPlugin(FormatPlugin, ThemePlugin):
    """进化树专用插件：Newick 解析 + 布局 + 注释 + 图例 + 导出。

    JSON 中 ``type: "phylo"`` 会构造本类型。它同时是一种格式插件，
    注册 ``.nwk/.newick/.tre`` 读取器，并向布局/渲染管线提供配置。
    布局、渲染与工作台实现全部位于插件层（``plugins/phylo.py`` 等），
    核心思维导图模块不依赖本类型。
    """

    layout: str = "radial"
    layout_config: dict = field(default_factory=dict)
    annotation_rules: list[dict] = field(default_factory=list)
    legend: dict = field(default_factory=dict)
    export: dict = field(default_factory=dict)
    diagnostics: dict = field(default_factory=dict)
    #: 布局/渲染引擎：``radial``（默认旧引擎）或 ``itol``（iTOL 风格引擎）
    engine: str = ""
    #: iTOL 风格数据集（COLORSTRIP/HEATMAP/SIMPLEBAR/SYMBOLS/TEXT/BINARY）
    datasets: list[dict] = field(default_factory=list)
    #: 标签样式：show/size/color/rotation/support 等
    labels: dict = field(default_factory=dict)
    #: 分支默认样式与规则
    branch: dict = field(default_factory=dict)
    #: 分支样式规则 [{"when": {...}, "color": ..., "width": ..., "dasharray": ...}]
    branch_rules: list[dict] = field(default_factory=list)
    #: 进化枝高亮带 [{"match": {...}, "color": "#..", "opacity": 0.12}]
    highlights: list[dict] = field(default_factory=list)
    #: 比例尺 {"show": true, "length": 0.1, "label": "0.1"}
    scale_bar: dict = field(default_factory=dict)
    #: 同级注释文件（相对树文件）；为空时自动查找 <stem>.annotations.txt
    dataset_file: str = ""
    #: 「插件」菜单中工作台入口的显示名；为空表示该插件不提供工作台
    workbench_label: str = "进化树工作台"


@dataclass
class EditorPlugin(Plugin):
    """节点编辑能力插件：拖拽节点、逐节点形状编辑、连线方式切换。

    JSON 中 ``type: "editor"`` 会构造本类型。它本身不绘制任何内容，
    只向宿主开启通用的编辑能力；未启用时软件保持普通思维导图行为。
    """

    #: 允许在画布上拖动节点（连线自动跟随）
    node_drag: bool = True
    #: 允许「节点形状…」对话框逐节点编辑图形与尺寸
    shape_editor: bool = True
    #: 新建/未指定时的默认连线方式：bezier 或 orthogonal
    edge_routing: str = "bezier"
    #: 形状对话框可选形状；为空表示全部
    shapes: list[str] = field(default_factory=list)
    priority: int = 100


class PluginAPI(Protocol):
    """传给 ``Plugin.setup`` 的受限注册接口。"""

    def register_format(self, plugin: FormatPlugin) -> None:
        """注册一个格式插件。"""

    def register_theme(self, plugin: ThemePlugin) -> None:
        """注册一个主题插件。"""

    def register_phylo(self, plugin: PhyloPlugin) -> None:
        """注册一个进化树插件。"""

    def register_editor(self, plugin: EditorPlugin) -> None:
        """注册一个节点编辑能力插件。"""

    def warn(self, message: str) -> None:
        """向加载错误列表写入一条提示。"""

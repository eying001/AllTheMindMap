# AllTheMindMap 插件开发说明（JSON）

AllTheMindMap 的插件**只用 JSON 编写**，不需要 Python 或 JavaScript 编程，也不需要修改或重新编译源码。插件分四类：

1. **格式插件 `type: "format"`**：增加可读取/可导出的思维导图或树状图文件格式。
2. **美化插件 `type: "theme"`**：修改画布背景、节点形状与配色、字体、连线样式，或注入 SVG 片段。
3. **进化树插件 `type: "phylo"`**（API v2/v3）：Newick 读取、矩形/环形/扇形布局、iTOL 数据集、注释、图例与导出，见第 5 节。
4. **节点编辑插件 `type: "editor"`**（API v2）：拖动节点、逐节点形状编辑、切换直角/贝塞尔连线，见第 6 节。

插件必须包含 `"api_version"`：宿主接受 `1`、`2` 或 `3`，新插件推荐 `3`。高于宿主版本的插件会被拒绝加载。

---

## 1. 安装插件的三种方式

| 方式 | 操作 |
| --- | --- |
| 自动加载 | 把 `.json` 文件放进项目根目录的 `plugins/` 文件夹，重启软件。 |
| 拖入安装 | 打开菜单 **插件 → 插件管理…**，把 `.json` 插件文件拖进窗口中的虚线区域，自动校验、复制并加载。 |
| 按钮安装 | 在插件管理窗口点击 **安装插件…** 选择 `.json` 文件；同名插件会询问是否覆盖。 |

也可设置环境变量 `ALLTHEMINDMAP_PLUGINS` 指向额外插件目录（旧名 `MINDMAP_STUDIO_PLUGINS` 仍兼容）（多个目录用系统路径分隔符分隔）。

安装后插件立即生效：新增格式会进入打开/导出对话框和命令行，美化主题会在下一次预览时应用。GUI 的插件管理窗口可查看错误、启用/禁用插件（状态持久化），并可重新加载。功能入口按插件动态生成：**只有启用进化树插件时**，“插件”菜单才会出现对应的“进化树工作台”项；插件被禁用或移除后该项自动消失，多个插件则各显示一项。

---

## 2. 通用字段

```json
{
  "api_version": 1,
  "type": "format",
  "name": "CSV 大纲格式",
  "version": "1.0.0",
  "description": "简短说明",
  "enabled": true
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `api_version` | 是 | `1`、`2` 或 `3`；`3` 新增 iTOL 风格引擎，见第 5.5 节。 |
| `type` | 是 | `format`、`theme`、`phylo`（第 5 节）或 `editor`（第 6 节）。 |
| `name` | 是 | 插件名称，需唯一；禁用状态按名称保存。 |
| `version` | 否 | 默认 `1.0.0`。 |
| `description` | 否 | 显示在插件管理窗口。 |
| `enabled` | 否 | 默认 `true`。 |

---

## 3. 格式插件

### 3.1 最小示例

完整文件见 [`examples/plugins/csv_format.json`](examples/plugins/csv_format.json)：

```json
{
  "api_version": 1,
  "type": "format",
  "name": "CSV 大纲格式",
  "description": "用 depth,title 两列 CSV 表示树状大纲",
  "extensions": ["csv"],
  "label": "CSV 大纲",
  "read": {
    "kind": "csv",
    "encoding": "utf-8-sig",
    "delimiter": ",",
    "header": true,
    "depth_column": 0,
    "title_column": 1
  },
  "write": {
    "kind": "csv",
    "encoding": "utf-8-sig",
    "header": true,
    "header_row": ["depth", "title"],
    "depth_column": 0,
    "title_column": 1
  },
  "sniff": {
    "contains": ["depth,title"],
    "prefix": ["层级,主题"]
  }
}
```

| 字段 | 说明 |
| --- | --- |
| `extensions` | 扩展名数组，不带点；至少提供扩展名或 `sniff`。 |
| `label` | 导出格式下拉框显示名。 |
| `read` | 读取配置；不写表示只读不写。 |
| `write` | 写出配置；不写表示只写不读。 |
| `sniff` | 扩展名未知时按内容识别。 |
| `vector` | 是否标记为矢量格式，仅作说明。 |

### 3.2 `read.kind` 支持的解析器

| kind | 适用文件 | 主要配置 |
| --- | --- | --- |
| `csv` | 表格大纲 | `encoding`、`delimiter`、`header`、`depth_column`、`title_column`；单列时可用 `indent`/`indent_size` 按缩进判断层级。 |
| `lines` | 缩进文本大纲 | `encoding`、`indent`、`indent_size`、`skip_regex`（正则数组，匹配行被跳过）。 |
| `json` | JSON 树 | `encoding`、`root_path`（键数组）、`title_key`、`children_key`、`id_key`、`note_key`。 |
| `xml` | XML 主题树 | `encoding`、`node_tag`、`title_attribute`、`title_element`、`children_container_tags`、`root_path`。 |

层级约定：每条记录形如 `(深度, 标题)`，深度 `0` 为根节点；后续行若深度大于当前节点则成为子节点，否则回退到同级或上级。

**JSON 读取示例**：

```json
"read": {
  "kind": "json",
  "root_path": ["mindmap", "root"],
  "title_key": "text",
  "children_key": "nodes",
  "note_key": "note"
}
```

**XML 读取示例**：

```json
"read": {
  "kind": "xml",
  "node_tag": "topic",
  "title_attribute": "text",
  "children_container_tags": ["children", "topics"]
}
```

### 3.3 `write.kind` 支持的写出器

| kind | 主要配置 |
| --- | --- |
| `csv` | `encoding`、`delimiter`、`header`、`header_row`、`depth_column`、`title_column`。 |
| `lines` | `encoding`、`indent`（默认两个空格）。 |
| `json` | `encoding`、`root_path`、`title_key`、`children_key`、`id_key`、`note_key`、`ensure_ascii`。 |
| `xml` | `encoding`、`root_tag`、`node_tag`、`title_attribute`（为空则写入元素文本）。 |

写出时始终以统一主题树为基础；目标格式专有的关系线、图片、任务等无法保留。

### 3.4 `sniff` 内容识别

扩展名未知时读取文件前 4096 字节进行匹配，任意一项命中即识别为该插件格式：

```json
"sniff": {
  "contains": ["depth,title"],
  "prefix": ["{\"mindmap\":", "层级,主题"],
  "regex": ["^\\s*<topic\\b"]
}
```

---

## 4. 美化插件

完整示例见 [`examples/plugins/aurora_theme.json`](examples/plugins/aurora_theme.json)。

```json
{
  "api_version": 1,
  "type": "theme",
  "name": "极光深色主题",
  "priority": 50,
  "background": "#0F172A",
  "defs": "<defs><linearGradient id=\"g\">…</linearGradient></defs>",
  "rules": [
    {
      "when": {"depth": 0},
      "style": {"fill": "url(#g)", "shape": "ellipse", "text_color": "#FFFFFF"}
    },
    {
      "when": {"min_depth": 1},
      "style": {"fill": "#1E3A8A", "border": "#60A5FA", "radius": 14}
    }
  ],
  "edge": {"color": "#94A3B8", "width": 1.8, "dasharray": "4 3", "opacity": 0.9}
}
```

| 字段 | 说明 |
| --- | --- |
| `priority` | 数字越小越先应用，默认 `100`；多个主题按顺序叠加。 |
| `background` | SVG 画布背景色。 |
| `defs` | 原始 SVG 片段，通常放 `<defs>` 渐变/图案，可被 `fill` 用 `url(#id)` 引用。 |
| `rules` | 样式规则数组；按书写顺序匹配，后匹配的字段覆盖前面。 |
| `edge` | 连线样式，字段同 `EdgeStyle`。 |

### 4.1 规则条件 `when`

同一对象中的所有条件都要满足才算匹配：

| 条件 | 说明 |
| --- | --- |
| `depth` | 节点深度精确匹配，根节点为 `0`。 |
| `min_depth` / `max_depth` | 深度范围。 |
| `id` | 匹配节点 ID（精确字符串）。 |
| `title_contains` | 标题包含数组中任意字符串。 |
| `title_not_contains` | 标题不得包含数组中任意字符串。 |
| `title_regex` | 标题匹配正则表达式。 |

### 4.2 可设置的样式 `style`

`fill`、`border`、`text_color`、`font_family`、`font_size`、`font_weight`、`radius`、`shape`、`stroke_width`、`stroke_dasharray`、`opacity`、`extra_svg`。

`shape` 可选：`round`（默认圆角矩形）、`rect`、`ellipse`、`diamond`、`hexagon`、`dot`（进化树节点）。`extra_svg` 是插入该节点分组的原始 SVG 片段，可用来画图标。

---

## 5. 进化树插件（API v2 / v3）

`type: "phylo"` 是 API v2 新增的插件类型，专门面向 Newick 进化树。它同时注册：

- `.nwk/.newick/.tre` 原生读取器；
- 主题规则（沿用 `rules`/`defs`/`edge`，并新增注释字段映射）；
- 布局配置（环形 `radial`、扇形 `fan`、矩形 `rect`）；
- 图例与出版级 SVG/PDF 导出设置；
- 错误诊断信息。

完整可用示例见 `examples/phylo/phylo_newick.json`，配套说明见该目录的 `README_Newick插件说明.md`。

实现位于插件层：`plugins/phylo.py`（Newick 解析、环形/扇形布局）、`plugins/phylo_render.py`（SVG 渲染）、`plugins/phylo_gui.py`（工作台）。核心的 `layout.py`、`svg_render.py`、`gui.py` 只通过 `PluginManager.plugin_layout()` / `plugin_render()` / `workbench_plugins()` / `open_workbench()` 调用插件，不包含任何进化树代码；没有启用该类插件时这些入口不会被触发。

### 5.1 最小结构

```json
{
  "api_version": 2,
  "type": "phylo",
  "name": "Newick 进化树",
  "extensions": ["nwk", "newick", "tre"],
  "read": {"kind": "newick", "encoding": "utf-8-sig"},
  "layout": "radial",
  "layout_config": {
    "angle_start": -90, "angle_end": 270,
    "radius_step": 82, "branch_scale": 42,
    "label_margin": 170, "font_size": 13, "curvature": 0.35
  },
  "annotation_rules": [],
  "legend": {"show": true, "title": "图例", "position": "bottom-left", "items": []},
  "export": {"dpi": 300, "page": "A4", "orientation": "landscape", "margin_mm": 10}
}
```

半径计算：Newick 里的 `:0.12` 表示**到父节点**的边长，因此节点半径 = 父节点半径 + 支长 × `branch_scale`（第一层另加 `inner_radius`）；没有支长时按 `radius_step` 逐层累加。支长很小而 `branch_scale` 很小时叶子会挤在一起，可在工作台调大 `branch_scale`。

### 5.2 Newick 注释

插件把 `[key=value;key2=value2]` 当作数据集注释：

```text
(A[group=甲;color=#EF4444;heatmap=0.92;symbol=★]:0.12,B:0.18)Root;
```

### 5.3 新增规则条件

| 条件 | 说明 |
| --- | --- |
| `is_leaf` | 是否为叶节点。 |
| `branch_min` / `branch_max` | 分支长度范围。 |
| `note_contains` / `note_regex` | 备注文本匹配。 |
| `annotation` | 注释键值精确匹配，如 `{"group":"甲"}`。 |
| `annotation_key` | 指定注释键，配合 `annotation_min/max/contains` 使用。 |

### 5.4 新增样式字段

| 字段 | 说明 |
| --- | --- |
| `stripe` | 条纹图案 ID，等价于 `fill: url(#id)`。 |
| `heatmap` / `heatmap_from` | 直接设置热力值，或从注释键读取 0~1 数值并映射为蓝→黄→红。 |
| `color_from` / `border_from` / `symbol_from` | 从注释键读取填充色、边框色、符号。 |
| `branch_color` / `branch_width` | 单独设置该节点入边样式。 |
| `label_dx` / `label_dy` / `label_anchor` / `label_rotate` | 标签偏移、锚点与旋转。 |

图例条目形如 `{"label":"甲组","color":"#EF4444","symbol":"★"}`，颜色也支持 `url(#pattern_id)`。

### 5.5 iTOL 风格引擎（API v3）

在 `type: "phylo"` 插件上设置 `"engine": "itol"` 即可启用新引擎；不设置时沿用原引擎，旧插件无需修改。
完整示例见 `examples/phylo_itol/`。

| 能力 | 说明 |
| --- | --- |
| 布局 | `rectangular`（默认，phylogram/cladogram）、`circular`、`fan`、`unrooted`（放射近似）。 |
| 分支长度 | 自动累加并按画布/半径缩放；`branch_mode` 为 `phylogram`（按支长）或 `cladogram`（等距）。 |
| 数据集 | 同级 `<树名>.annotations.txt`（或 `.itol.txt`/`.datasets.txt`），也可用 JSON `datasets` 内联；支持 `COLORSTRIP`、`HEATMAP`、`SIMPLEBAR`、`SYMBOLS`、`TEXT`、`BINARY`。 |
| 高亮 | `highlights` 按 id/title/depth/annotation 匹配进化枝，绘制背景带或扇环。 |
| 分支样式 | `branch` 默认色/宽/虚线；`branch_rules` 按节点注释或标题覆盖。 |
| 标签 | `labels.show/size/color/offset/rotation`（`radial`/`horizontal`）与 `support` 支持率。 |
| 比例尺/图例 | `scale_bar` 与 `legend`，图例自动汇总数据集条目。 |
| 导出 | 沿用宿主的 SVG/PDF 导出与工作台设置。 |

API v3 新增的 `PhyloPlugin` 字段：

| 字段 | 说明 |
| --- | --- |
| `engine` | `"itol"` 启用新引擎。 |
| `datasets` | 内联数据集数组，格式同 `_normalize_dataset`。 |
| `labels` / `branch` / `scale_bar` | 标签、分支、比例尺样式对象。 |
| `branch_rules` / `highlights` | 分支样式规则与高亮规则数组。 |
| `legend` | 图例标题/位置/是否显示。 |
| `dataset_file` | 指定注释文件路径；为空时自动查找同级 `*.annotations.txt`。 |

iTOL 数据集文件示例（TAB 分隔）：

```text
DATASET_COLORSTRIP
SEPARATOR	TAB
DATASET_LABEL	Group
DATA
A	#EF4444	甲组
B	#0EA5E9	乙组

DATASET_HEATMAP
SEPARATOR	TAB
DATASET_LABEL	Expression
FIELD_LABELS	Root	Stem	Leaf
COLOR_MIN	0
COLOR_MAX	1
DATA
A	0.18	0.82	0.95
```

布局结果通过 `extra["engine"] = "itol"`、`extra["layout"]` 标记，节点角度/半径/叶序号保存在
`LaidNode.meta` 中，供插件层渲染器使用。

---

## 6. 节点编辑插件（API v2 / v3）

`type: "editor"` 不绘制任何内容，只向宿主开启通用编辑能力；未启用时软件保持原思维导图行为。

```json
{
  "api_version": 3,
  "type": "editor",
  "name": "节点布局与形状编辑器",
  "node_drag": true,
  "shape_editor": true,
  "edge_routing": "bezier",
  "shapes": ["rect", "round", "ellipse", "diamond", "triangle", "polygon", "star", "pen"],
  "priority": 10
}
```

| 字段 | 说明 |
| --- | --- |
| `node_drag` | 允许在画布上左键拖动节点；拖动时按最终位置重算父子连线，`Ctrl+Z` 可撤销。 |
| `shape_editor` | 在「编辑 → 节点形状…」中逐节点编辑形状、尺寸、背景色、渐变与连线样式。 |
| `edge_routing` | 新文档默认连线方式：`bezier` 贝塞尔曲线 或 `orthogonal` 直角折线。 |
| `shapes` | 形状对话框里可选的形状；为空表示全部。 |
| `priority` | 多个编辑插件同时启用时按从小到大叠加能力。 |

完整示例见 `examples/plugins/node_editor.json`。把该文件放入项目根目录的 `plugins/`
即可在本地启用；仓库只包含示例插件与源码，不包含安装包或预装插件。

### 6.1 形状与参数

形状既可通过对话框逐节点设置（存入节点的 `shape`/`shape_params`，随 SVG 元数据保存），
也可写在主题规则 `style` 里（`NodeStyle` 同名字段）；节点自身设置优先。

| `shape` | 参数 |
| --- | --- |
| `rect` | `width`、`height` |
| `round` | `width`、`height`、`radius`（圆角弧度） |
| `ellipse` | `width`、`height` |
| `diamond` | `width`、`height`，或 `side`（边长，自动换算外接矩形） |
| `triangle` | `width`、`height`、`direction`（up/down/left/right）、`rotation` |
| `hexagon` | `width`、`height`、`rotation` |
| `polygon` | `width`、`height`、`sides`、`outer_radius`、`rotation` |
| `star` | `width`、`height`、`star_points`、`outer_radius`、`inner_ratio`（或 `inner_radius`）、`rotation` |
| `pen` | `width`、`height`、`pen_points`（0~1 归一化点数组）、`pen_aspect`（绘制画布宽高比）、`smooth`、`tension` |

`width`/`height` 为 0 或缺省时按文字尺寸自动计算；钢笔点少于 3 个时回退为圆角矩形。
钢笔曲线使用 Catmull-Rom 闭合平滑，`tension` 控制弯曲程度（默认 1.0）；
`pen_aspect` 让钢笔画布与节点框按等比缩放，避免宽画布上的图形被左右压扁。

### 6.2 连线方式

- `bezier`：三次贝塞尔曲线（原默认）。
- `orthogonal`：`M/L` 直角折线，先横后竖再横（或先竖后横再竖），连线端点在节点矩形边缘。

使用「编辑 → 连线方式」或节点形状对话框切换，写入文档 `meta.edge_routing`。

### 6.3 背景色与渐变

节点填写 `fill` 作为形状背景/填充色；渐变参数保存在 `shape_params`：

| 键 | 说明 |
| --- | --- |
| `gradient` | 是否启用渐变 |
| `gradient_color` | 渐变末端颜色（起点为节点 `fill` 或主题填充色） |
| `gradient_span` | 渐变跨度 1–100（%） |
| `gradient_position` | 渐变位置 0–100（50 为居中） |
| `gradient_angle` | 任意角度：0° 左→右，90° 上→下 |

渲染时按节点生成独立 `linearGradient`，并写入 SVG `<defs>`；SVG 的 `<metadata>` 会保存这些参数。

整张图的背景写在 `doc.meta["canvas_background"]`，字段同上（`color`、`gradient`、`gradient_color`、`gradient_span`、`gradient_position`、`gradient_angle`）。设置后覆盖主题背景；为空时跟随主题。

### 6.4 连线颜色、粗细与虚线

`doc.meta["edge_style"]` 控制整张导图的连线：

| 键 | 说明 |
| --- | --- |
| `color` | 连线颜色；空字符串表示跟随主题 |
| `width_pt` | 线宽，单位 pt（Office 常用 0.5/0.75/1/1.5/2.25/3/4.5/6 pt）；渲染按 96 DPI 换算为像素 |
| `dash` | `solid`、`dash`（短横线）、`dot`（点线）、`dashdot`（横杠与点交叉） |
| `density` | 虚线密度倍数 0.25–3；数值越大，线段和间隔越长 |

### 6.5 文字格式、多选与右键菜单

- 按住 `Ctrl` 点击画布节点或左侧大纲可多选；多选后“文字格式 / 图形颜色 / 删除”会作用于全部选中主题。
- 右键主题：`新增子级主题`、`文字格式…`、`图形格式…`、`图形颜色`、重命名、删除；右键空白画布：新建/打开/保存/导出/适应窗口 + `背景颜色设置…`。
- 启用本插件时，“新增子级主题”打开窗口自定义主题名、字体、字号、文字颜色与形状；未启用时直接创建默认名为“主题”的子节点。
- 节点文字字段：
  - `node.font_family`：逐主题字体，空串表示跟随文档/主题；
  - `node.font_size`：逐主题字号，空值表示按层级自动；
  - `node.text_color`：文字颜色。

### 6.6 持久化

节点偏移（`offset_x`/`offset_y`）、形状/渐变（`shape`/`shape_params`）、
文字字体/字号/颜色（`font_family`/`font_size`/`text_color`）、连线方式与
连线样式（`meta.edge_routing`/`meta.edge_style`）随 SVG 的 `<metadata>` 一起保存，重新打开 SVG 可继续编辑。OPML/XMind/Markdown 等格式不支持这些信息，
导出后只保留主题树。

---

## 7. 调试与限制

- JSON 语法错误、缺少必填字段、`api_version` 不匹配、未知解析器类型等都会在插件管理窗口显示，且不影响其他插件或主程序。
- 扩展名与内置格式（`.opml`、`.xmind`、`.mm`、`.mmap` 等）冲突时，内置格式优先，插件扩展会被忽略。
- 未启用 `type: "phylo"` 插件时，核心不会导入 `phylo*` 模块：菜单里没有进化树入口，格式列表中也没有 `.nwk/.newick/.tre`，软件行为与普通思维导图工具一致。
- 主题渲染会在每次预览时执行；JSON 声明式规则天然是幂等的，不会因反复预览而改变结果。
- 旧版 `type` 插件只是声明式配置；schema 4 工作流可以按声明步骤访问文件/网络/API，安装前请检查 `permissions` 与步骤内容。
- 若项目目录只读导致插件无法写入，请把源码复制到可写目录，或用 `ALLTHEMINDMAP_PLUGINS` 指向一个可写目录后再安装插件。

---

## 8. 贡献插件

把通用插件放进 `examples/plugins/`，在 PR 中附上用途说明、示例输入和效果截图。插件文件格式保持稳定；破坏性变更会提升 `API_VERSION`。


---

## 9. schema 4：通用插件与工作流

从 schema 4 开始，插件不再需要新增顶层 `type`。一个 JSON 文件可以同时贡献格式、主题、节点编辑、图片、进化树等能力，也可以声明菜单与工作流命令。

```json
{
  "schema": 4,
  "name": "示例插件",
  "version": "1.0.0",
  "permissions": ["fs.read", "net", "ai", "doc.write"],
  "contributes": {
    "formats": [
      {
        "extensions": ["myext"],
        "label": "我的格式",
        "read": {"kind": "lines"},
        "write": {"kind": "lines"}
      }
    ],
    "editor": {"node_drag": true, "shape_editor": true},
    "image": {"extensions": ["png", "svg"]},
    "themes": {"background": "#0F172A", "rules": []},
    "phylo": {"extensions": ["nwk"], "read": {"kind": "newick"}},
    "commands": {
      "my_command": {
        "title": "批量处理…",
        "input": "files",
        "steps": [
          {"call": "fs.collect"},
          {"call": "http.request", "url": "https://example.com/api", "method": "POST"},
          {"call": "doc.from_tree"}
        ]
      }
    },
    "menus": [
      {"label": "批量处理…", "command": "my_command"}
    ]
  }
}
```

### 工作流步骤

| `call` | 说明 |
| --- | --- |
| `fs.collect` | 收集 `input` 指定的文件/文件夹并提取文本 |
| `ai.vision` | 调用视觉模型；`prompt` 指向 `contributes.ai.prompts` |
| `ai.chat` | 调用文字模型；`prompt` 指向内置提示词 |
| `http.request` | 通用 HTTP 请求，支持 method/headers/body |
| `template.render` | 简单占位符模板 |
| `doc.from_tree` | 把当前响应解析为 JSON 主题树并保存 XMind/OPML |

`input` 可为 `images`、`files`、`folder` 或 `none`。工作流会为每个命令生成“插件”菜单项；API 设置保存在本机 QSettings。

### 兼容性

- 旧版 `type: "format" / "theme" / "phylo" / "editor" / "image" / "ai"` 继续可用；
- schema 4 的 `contributes` 会被展开成对应的宿主能力；
- 复杂插件可继续使用 `workbench_label` 工作台；后续可加入 JS 运行时作为逃生舱。

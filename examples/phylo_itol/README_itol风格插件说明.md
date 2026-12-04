# iTOL 风格进化树插件（API v3）

`itol_style.json` 是 MindMapStudio 的 JSON 声明式进化树插件，目标是提供接近 iTOL 的
**Newick 读取 + 出版级美化**能力，并保持单文件数据（树 + 注释）即可交付。

---

## 1. 安装

任选一种：

1. 软件内 **插件 → 插件管理… → 安装插件…**，选择 `itol_style.json`；
2. 将 `itol_style.json` 拖进软件窗口；
3. 把 `itol_style.json` 放进 `plugins/`，或设置：

```text
MINDMAP_STUDIO_PLUGINS=D:\path\to\phylo_itol
```

> 与旧版 `phylo_newick.json` 二选一安装：两者都注册 `.nwk`，同时启用会争用扩展名。

启用后：

- 打开 `.nwk/.newick/.tre` 即按 iTOL 风格渲染；
- **插件 → iTOL 风格进化树 · 进化树工作台…** 可切换 `rectangular/circular/fan/unrooted`、
  角度、半径、标签字号、图例与导出设置；
- 数据集（色条/热图/条形等）通过同级注释文件配置，工作台不编辑数据集内容。

---

## 2. 数据集文件

把注释文件放在树文件旁边，命名任意一个即可自动加载（加载后会缓存进文档元数据；
保存为 SVG 时数据集随树嵌入，修改注释文件后请重新打开树文件以刷新）：

```text
example_tree.annotations.txt
example_tree.itol.txt
example_tree.datasets.txt
```

也可以用插件字段 `"dataset_file": "relative/path.txt"` 指定。

支持 iTOL `DATASET_*` 文本格式（TAB/SPACE/COMMA 分隔）：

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
B	0.24	0.76	0.88

DATASET_SIMPLEBAR
SEPARATOR	TAB
DATASET_LABEL	Trait
COLOR	#0F766E
DATA
A	8.4
B	6.7

DATASET_SYMBOLS
SEPARATOR	TAB
DATASET_LABEL	Habitat
COLOR	#B45309
DATA
A	★
B	▲

DATASET_TEXT
SEPARATOR	TAB
DATASET_LABEL	ID
COLOR	#334155
DATA
A	AA-01
B	AA-02

DATASET_BINARY
SEPARATOR	TAB
DATASET_LABEL	Domains
COLOR	#7C3AED
DATA
A	1	1	0	0
B	1	0	1	0
```

| 类型 | 列 | 渲染 |
| --- | --- | --- |
| `COLORSTRIP` | 叶标签、颜色、可选分组名 | 矩形色条 / 圆环色带 + 分组图例 |
| `HEATMAP` | 叶标签、若干数值 | 多列热图 / 多圈热力环 |
| `SIMPLEBAR` | 叶标签、数值 | 水平条 / 径向条 |
| `SYMBOLS` | 叶标签、符号 | 叶旁符号（★●▲■ 等） |
| `TEXT` | 叶标签、文本 | 文本列 / 径向文本 |
| `BINARY` | 叶标签、0/1 序列 | 实心/空心方块矩阵 / 圆环矩阵 |

也支持在插件 JSON 里用 `datasets` 内联（无需注释文件），格式见
`mindmap_studio/plugins/phylo_itol.py` 的 `_normalize_dataset`。

---

## 3. 主要配置

```json
{
  "engine": "itol",
  "layout": "rectangular",
  "layout_config": {
    "layout": "rectangular",
    "tree_width": 720,
    "row_height": 26,
    "angle_start": -90,
    "angle_end": 270,
    "fan_angle_start": -65,
    "fan_angle_end": 65,
    "tree_radius": 300,
    "inner_radius": 46,
    "branch_mode": "phylogram"
  },
  "labels": {"show": true, "size": 13, "rotation": "radial", "support": true},
  "branch": {"color": "#475569", "width": 1.5},
  "branch_rules": [
    {"when": {"annotation": {"group": "甲"}}, "color": "#DC2626", "width": 2.6}
  ],
  "highlights": [
    {"match": {"title": "C"}, "color": "#FEE2E2", "opacity": 0.45}
  ],
  "scale_bar": {"show": true, "length": 0.1, "label": "0.1 substitutions/site"}
}
```

- 布局：`rectangular`（phylogram/cladogram）、`circular`、`fan`、`unrooted`（放射近似）。
- 分支模式：`branch_mode` 为 `phylogram`（按支长）或 `cladogram`（等距）。
- 标签：`rotation` 为 `radial`（沿半径）或 `horizontal`；`support` 显示 NHX/注释支持率。
- 分支规则：`when` 支持 `id`/`title`/`depth`/`min_depth`/`max_depth`/`annotation` 等。
- 高亮：按匹配节点的所有叶范围绘制背景带（矩形）或扇环（圆形）。
- 节点符号：Newick 注释里的 `symbol=★` 会绘制在节点旁；支持率可从 NHX `B=` 或数值节点标签读取。
- 比例尺：`length` 为分支长度单位，自动换算像素。

---

## 4. 对标 iTOL 的范围

已实现：

- Newick/NHX 解析（引号标签、注释、支长、支持率）；
- 矩形/环形/扇形/放射布局，分支长度缩放；
- 6 类数据集、多列/多环、图例、比例尺、分支样式规则、进化枝高亮；
- SVG/PDF 出版级矢量导出，SVG 可回读继续编辑。

暂未实现（与 iTOL 的差距）：

- 交互式网页编辑器、拖拽旋转子树、剪枝/重根/排序；
- iTOL 全部数据集类型（如蛋白结构域、图像、渐变环、popup 富文本）；
- 多棵树对齐、树间比较、脚本模板（`template` 导出）；
- 注释文件中的 `LEGEND_*` 自定义图例样式（当前自动生成图例）；
- 有根/无根树重排（`unrooted` 为放射近似，不做真正的无根能量布局）。

---

## 5. 示例

```text
examples/phylo_itol/
├── itol_style.json
├── example_tree.nwk
└── example_tree.annotations.txt
```

打开 `example_tree.nwk` 即可看到：分组色条、3 列表达热图、性状条形、栖息地符号、
样本编号文本、结构域二值矩阵、两条进化枝高亮、支持率与比例尺。

# MindMapStudio Newick 进化树插件（API v2）

这个目录里的 `phylo_newick.json` 是一个 **JSON 声明式插件**，不需要 Python/JS 编程。
它把 MindMapStudio 升级为可用的进化树查看/美化工具：原生读取 Newick、环形/扇形/矩形布局、
分支长度、数据集注释（颜色 / 条纹 / 热力图 / 符号）、图例、出版级 SVG/PDF 导出与错误诊断。

---

## 1. 安装插件

推荐方式（**不安装、不复制插件文件，JSON 留在桌面**）：

设置环境变量后启动软件：

```text
MINDMAP_STUDIO_PLUGINS=D:\path\to\MindMapStudio-Newick插件
```

软件启动时会直接从桌面目录读取 `phylo_newick.json`，菜单 **插件 → Newick 进化树插件 · 进化树工作台…** 随即可用。软件升级或重装都不会影响桌面上的插件文件。

可选方式（会把插件复制进软件目录，如需保持桌面独立可不使用）：

1. 打开软件 → **插件 → 插件管理…** → 把 `phylo_newick.json` 拖进虚线框。
2. 点击插件管理窗口的 **安装插件…**，选择 `phylo_newick.json`。

> 旧版 `api_version: 1` 的插件仍然兼容；本插件使用 `api_version: 2`。

---

## 2. 快速使用

1. 把 `example_tree.nwk` 拖进软件窗口（或 **文件 → 打开**）。
2. 软件会自动调用插件解析 Newick，并按插件配置绘制为环形进化树。
3. 打开 **插件 → Newick 进化树插件 · 进化树工作台…**：
   - **展示模式与分支样式**：切换 `radial` 环形、`fan` 扇形、`rect` 矩形树；调整角度范围、层级半径、支长比例、标签字号与留白。
   - **数据集注释**：直接编辑规则 JSON；支持从注释字段取值生成颜色、热力图、符号。
   - **图例配置**：标题、位置、条目 JSON；条目颜色可写 `#RRGGBB` 或 `url(#pattern_id)`。
   - **出版级导出**：DPI、纸张、方向、页边距；一键导出 SVG 或矢量 PDF。
   - **常见报错排查**：自动检查重名标签、分支长度、注释键与解析警告。
4. 点击 **应用并刷新** 立即看到效果；点击 **保存配置到插件文件** 把当前设置写回 JSON，下次启动仍然生效。

---

## 3. 功能清单

| 需求 | 是否支持 | 说明 |
| --- | --- | --- |
| 读取 `.nwk/.newick/.tre` | ✅ | 原生解析器，支持括号树、内部标签、引号标签、`[key=value;...]` 注释、分支长度 `:0.1`。 |
| 导入与预处理 | ✅ | 拖入即解析；注释写在 Newick 里，无需外部脚本。 |
| 环形 / 扇形 / 矩形展示 | ✅ | `layout_config.layout = radial / fan / rect`，角度、半径、支长比例均可调。 |
| 分支与标签样式 | ✅ | 分支颜色/宽度/虚线/曲率；标签字体、字号、偏移、锚点、旋转、颜色。 |
| 数据集注释：颜色条纹 | ✅ | `defs` 里定义 `<pattern>`，规则中用 `fill: url(#phylo_stripe)`。 |
| 数据集注释：热力图 | ✅ | `heatmap_from` 读取注释数值（0~1），自动映射蓝→黄→红。 |
| 数据集注释：符号标注 | ✅ | `symbol_from` 读取注释值，在节点旁绘制 ★/● 等符号。 |
| 图例配置 | ✅ | 标题、四角位置、条目颜色/符号，导出 SVG/PDF 时一并绘制。 |
| 出版级 SVG 导出 | ✅ | 纯矢量，保留节点 ID 元数据；可回读再编辑。 |
| 出版级 PDF 导出 | ✅ | 通过 Qt 矢量绘制，支持 DPI/纸张/方向/页边距。 |
| 节点匹配失败排查 | ✅ | 自动检查重名标签并提示优先使用 ID 匹配。 |
| 字体错乱排查 | ✅ | 工作台显示注释键检查；建议把字体设为系统已安装的中文字体。 |
| 上传解析错误排查 | ✅ | 括号不闭合、非法支长、未闭合注释等都会给出警告。 |

---

## 4. Newick 注释写法

Newick 标准用 `[...]` 表示注释。插件会把其中的 `key=value` 当作数据集注释：

```text
(
  A[group=甲;color=#EF4444;heatmap=0.92;symbol=★]:0.12,
  B[group=甲;color=#EF4444;heatmap=0.86;symbol=★]:0.18
)C[group=甲]:0.35,
D[group=乙;stripe=phylo_stripe]:0.22;
```

常用键：`color`、`border`、`text_color`、`shape`、`heatmap`、`stripe`、`symbol`、`group`、`note`。
其他键也能保留，但需要在 `annotation_rules` 中显式映射。

---

## 5. JSON 配置要点

### 5.1 布局 `layout_config`

```json
"layout": "radial",
"layout_config": {
  "layout": "radial",
  "angle_start": -90,
  "angle_end": 270,
  "radius_step": 82,
  "branch_scale": 42,
  "inner_radius": 96,
  "label_margin": 170,
  "font_size": 13,
  "curvature": 0.35
}
```

- `branch_scale`：有分支长度时，每 1.0 支长对应多少像素。节点半径从父节点累加（第一层再加 `inner_radius`），所以 `:0.12` 只影响该节点与父节点的间距；支长很小时可调大此值。
- `radius_step`：没有分支长度时，每层之间的像素距离。
- `fan` 模式建议 `angle_start=-65, angle_end=65`。

### 5.2 注释规则 `annotation_rules`

```json
{
  "when": {"annotation_key": "heatmap", "annotation_min": 0.5},
  "style": {"heatmap_from": "heatmap", "stroke_width": 2.4}
}
```

`when` 支持：

| 条件 | 含义 |
| --- | --- |
| `depth` / `min_depth` / `max_depth` | 节点深度，根为 0。 |
| `id` / `title` | 精确匹配。 |
| `title_contains` / `title_regex` / `note_regex` | 文本匹配。 |
| `is_leaf` | 是否为叶节点。 |
| `branch_min` / `branch_max` | 分支长度范围。 |
| `annotation` | 注释键值精确匹配，如 `{"group":"甲"}`。 |
| `annotation_key` + `annotation_min/max/contains` | 注释数值或文本范围。 |

`style` 除常规样式外，新增四个“从注释取值”字段：

| 字段 | 含义 |
| --- | --- |
| `heatmap_from` | 读取注释数值并映射为 0~1 热力色。 |
| `color_from` | 读取注释值作为填充色。 |
| `border_from` | 读取注释值作为边框色。 |
| `symbol_from` | 读取注释值作为节点旁符号。 |

### 5.3 图例与导出

```json
"legend": {
  "show": true,
  "title": "注释图例",
  "position": "bottom-left",
  "items": [{"label": "甲组", "color": "#EF4444", "symbol": "★"}]
},
"export": {"dpi": 300, "page": "A4", "orientation": "landscape", "margin_mm": 10}
```

---

## 6. 常见报错排查

| 现象 | 原因与处理 |
| --- | --- |
| **节点匹配失败 / 颜色没套上** | 注释规则用了标题匹配，但标题重复。改成 `when: {"id": "tree-3"}`，或在工作台诊断里查看重名列表。 |
| **字体错乱 / 中文变方框** | 在 `style.font_family` 中填写系统已安装字体，如 `Microsoft YaHei`、`SimHei`、`PingFang SC`；PDF 会嵌入当前系统字体。 |
| **上传解析错误** | 检查括号是否闭合、叶节点之间是否有逗号、分支长度是否为数字、注释是否以 `]` 结束。工作台诊断会列出具体警告。 |
| **树显示为矩形而不是环形** | `layout_config.layout` 被改成了 `rect`；在工作台切回 `radial` 或 `fan` 并应用。 |
| **PDF 导出失败** | 确认 SVG 能正常预览；PDF 导出需要 Qt 图形环境，命令行可用 `QT_QPA_PLATFORM=offscreen`。 |
| **插件没出现在菜单** | 插件 JSON 未通过校验（打开插件管理窗口查看错误），或 `api_version` 高于宿主版本。 |

---

## 7. API v2 变更（供插件作者参考）

- 本插件使用 API v2；宿主当前 `API_VERSION=3`，仍继续接受 v2 插件。
- 新增 `type: "phylo"`：同时注册格式插件、主题插件与进化树布局配置。
- 新增读取器 `read.kind: "newick" / "nwk"`。
- `NodeStyle` 新增 `stripe`、`heatmap`、`symbol`、`branch_color`、`branch_width`、标签偏移/锚点/旋转字段。
- `ThemePlugin` 新增 `legend_items()` 与 `export_settings()` 钩子。
- 布局结果通过 `extra["render"] = "phylo"` 标记，并携带 `extra`（布局参数、圆心）与 `legend`（图例条目）；渲染器据此使用点节点 + 外置标签的进化树画法。
- 进化树的布局、SVG 渲染与工作台都在插件层实现（`plugins/phylo.py`、`plugins/phylo_render.py`、`plugins/phylo_gui.py`）；核心思维导图模块只通过插件管理器调用，未启用插件时不会加载这些模块。
- 注册表新增只写格式 `pdf`，命令行可用 `-t svg,pdf`。

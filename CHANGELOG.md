# 更新记录

## 0.1.0

首个公开源码版本。

### 思维导图

- 读取/导出 OPML、XMind、FreeMind/Freeplane、MindManager、MindMapper、Markdown、SVG。
- SVG 矢量预览，支持滚轮缩放、拖拽平移、适应窗口。
- 新建空白导图、多文件选项卡、无未保存标记的标签提示。
- 双击节点或大纲重命名；增删子节点、同级节点、上下移动。
- 节点填充/边框/文字颜色、手动拖动位置。
- 逐节点字体、字号、文字颜色；内置 Source Han Sans CN Heavy（思源黑体）。
- `Ctrl` 多选主题；右键主题/空白画布的格式与背景菜单。
- 保存回原格式；导出 SVG、PDF、PNG。

### 节点编辑（示例插件 `examples/plugins/node_editor.json`）

- 矩形、圆角矩形、椭圆、菱形、三角形、六边形、多边形、多角星、钢笔曲线。
- 尺寸、圆角、边长、朝向、边数、星角、内外半径、旋转、钢笔比例。
- 节点背景、整图背景、渐变（跨度/位置/角度）。
- 连线颜色、磅数、短横线/点线/点划线、密度。
- 右键“新增子级主题”可自定义名称、字体与形状。

### 插件与工程

- JSON 声明式插件 API v1/v2/v3：格式、主题、进化树、节点编辑。
- 内置 Newick 与 iTOL 风格进化树引擎（示例在 `examples/`）。
- 命令行批量转换、`--font` 字体选项。
- 回归测试覆盖格式、编辑、SVG 往返、字体、插件与 GUI。
- 内置字体许可说明见 `mindmap_studio/assets/fonts/LICENSE-SourceHanSans.txt`。

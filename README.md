# MindMapStudio

多格式思维导图互转、SVG 矢量预览与图形颜色编辑工具。以 **Python 源码**形式发布，提供图形界面和命令行两种用法。

## 功能

- 读取：`opml`、`xmind`（新版 `content.json` 与旧版 `content.xml`）、`mm`（FreeMind/Freeplane）、`mmap`、`xmmap`、`mmat`、`xmmat`（MindManager 家族）、`twdx`（MindMapper）、`md`/`markdown`、`svg`；启用进化树插件后还支持 `nwk`/`newick`/`tre`。
- 导出：`svg`、`pdf`（矢量）、`png`（仅图形界面菜单）、`xmind`、`opml`、`mm`、`mmap`、`xmmap`、`mmat`、`xmmat`、`twdx`、`md`。
- **新建空白导图**：`Ctrl+N` 新建空白树状图，默认保存为 OPML；首次 `Ctrl+S` 直接弹出 `.opml` 保存对话框。
- **多文件选项卡**：每个打开的文件独立标签页，画布、大纲、选择、撤销栈互不干扰；可关闭/切换/重复打开聚焦原标签（`Ctrl+W` 关闭当前标签）。
- **字体选择**：独立“文本字体”工具栏读取本机字体库；内置 `Source Han Sans CN Heavy`（思源黑体），随软件分发并作为默认字体；文档字体写入 SVG 元数据，换电脑缺失时自动回退到内置字体。
- **逐主题文字格式**：重命名对话框可同时设置字体/字号/颜色；右键主题可打开“文字格式”；主题字体默认思源黑体。
- 以 SVG 矢量图预览，支持滚轮无级缩放、拖拽平移、适应窗口。
- **编辑导图内容**：新增子节点、新增同级主题、重命名、删除、上移/下移；双击画布节点可重命名，左侧大纲双击可就地编辑主题文字。
- **多选与右键菜单**：按住 `Ctrl` 点击画布/大纲多选主题；右键主题提供“新增子级主题 / 文字格式 / 图形格式 / 图形颜色”，右键空白画布提供新建、打开、保存、导出、适应窗口与“背景颜色设置”。
  - 未启用节点编辑插件时，“新增子级主题”直接创建名为“主题”的子节点；
  - 启用节点编辑插件后，会打开窗口自定义主题名、字体、字号、颜色与形状。
- 点击任意主题（画布或左侧大纲）修改**填充色**和**边框色**，也能一键恢复默认配色；颜色会写入导出的 SVG 及其他支持样式的格式。
- `Ctrl+S` 将修改**保存回原文件格式**（SVG、OPML、XMind、Markdown 等），不会强制改成 SVG。
- 从任意支持格式一键导出 SVG 思维导图图片。
- 命令行批量转换、跨格式互转。
- **插件接口**：JSON 声明式插件，可增加读取格式、主题美化、进化树布局/注释/图例/导出；详见 [PLUGINS.md](PLUGINS.md)。
- **进化树插件**（API v2）：原生 Newick 解析，环形/扇形/矩形布局，分支长度、颜色条纹/热力图/符号标注、图例、出版级 SVG/PDF 导出与错误诊断；插件文件在 `examples/phylo/`。布局、渲染与工作台都在插件层实现，核心思维导图模块不依赖进化树代码；未启用插件时软件行为与普通思维导图工具完全一致。
- **iTOL 风格进化树**（API v3）：矩形/环形/扇形/放射布局，iTOL 数据集（色条/热图/条形/符号/文本/二值）、进化枝高亮、分支样式规则、支持率、比例尺与图例；树旁 `*.annotations.txt` 自动加载。插件文件在 `examples/phylo_itol/`。
- **节点编辑插件**（API v3）：Canvas 上拖动任意主题，父子连线实时跟随；逐节点编辑矩形/圆角矩形/菱形/三角形/多边形/多角星/钢笔闭合曲线及全部尺寸参数；设置节点/整图背景色与渐变、连线颜色/磅数/虚线；位置与形状随 SVG 保存。
- **推荐示例插件**：`examples/plugins/node_editor.json` 提供完整的节点形状/背景/连线编辑能力；aurora、CSV、Newick、iTOL 等插件也在 `examples/` 中，按需安装。仓库不包含安装包、构建产物或本地插件。

## 快速开始

需要 Python 3.10 或更高版本。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python main.py
# 可选：安装为命令 mindmap-studio / mindmap-studio-gui
pip install -e .
```

命令行用法：

```bash
python main.py                          # 图形界面
python main.py -i 输入.xmind -t svg,md  # 导出 SVG 与 Markdown
python main.py --list-formats           # 查看支持格式
python main.py -i 输入.opml --outdir out -t svg,pdf --font "Source Han Sans CN"
```

命令行常用参数：

```text
-i, --input    输入文件（可重复）
-o, --output   输出文件（可重复）
-t, --to       目标格式逗号列表，如 svg,opml,xmind,mm,md
--outdir       多格式导出目录
--fill         节点填充色，如 --fill "市场调研=#FFE0E0"
--border       节点边框色，如 --border "市场调研=#C00000"
--font         整图字体族，如 --font "Source Han Sans CN"
```

图形界面快捷键：

```text
Ctrl+N 新建空白导图    Ctrl+O 打开文件        Ctrl+S 保存回原格式      Ctrl+Shift+S 导出
Tab    添加子节点      Enter  添加同级主题     Delete 删除主题
F2     重命名主题      Ctrl+↑/↓ 上移/下移      Ctrl+Z/Y 撤销/重做
Ctrl+Shift+F 节点形状（启用节点编辑插件后）
滚轮缩放 / 拖拽平移
```

界面支持把导图文件拖入窗口快速导入；把插件 JSON 拖入插件窗口即可自动安装并加载。

## 格式说明

| 扩展名 | 来源 | 读取方式 | 写出方式 |
| --- | --- | --- | --- |
| `.opml` | 大纲处理器 | XML outline 树 | XML outline 树 |
| `.xmind` | XMind | ZIP 内 `content.json` / `content.xml` | ZIP 内 `content.json` + 元数据 |
| `.mm` | FreeMind / Freeplane | XML `node` 树 | XML `node` 树 |
| `.mmap` | MindManager | ZIP 内 `Document.xml`；旧版二进制尽力恢复文本 | ZIP 内 `Document.xml` |
| `.xmmap` | MindManager XML | 同 MindManager XML 树 | 明文 XML |
| `.mmat` / `.xmmat` | MindManager 模板 | 同上 | 模板结构（ZIP / 明文 XML） |
| `.twdx` | MindMapper | 通用 XML 主题树识别 | XML `Topic` 树 |
| `.md` / `.markdown` | Markdown | 标题 + 缩进列表 | 标题 + 缩进列表 |
| `.svg` | 本工具 | 读取内嵌元数据，同步外部改动的颜色 | 纯矢量 SVG |
| `.nwk` / `.newick` / `.tre` | 进化树插件 | Newick/NHX 括号树 | 通过插件配置导出 SVG/PDF |

说明：

1. 现代 `.mmap` 是 ZIP + `Document.xml`，可完整恢复主题树；早期二进制 `.mmap` 没有公开规范，只能抽取其中可读文本，不能保证完整还原。
2. `.twdx` 的官方 schema 未公开，采用通用主题树识别；复杂图形（关系线、任务、图片）不保留，仅保留主题文本与层级。
3. 跨格式转换以**主题树**为核心，各软件特有元素（标记、公式、附件、备注样式等）不在保留范围内。
4. 写出的 `.mmap` 为 MindManager 的 XML/ZIP 结构；若目标软件版本只接受旧二进制格式，请改用 `.xmmap`。
5. SVG 内嵌 `metadata` 保存原始主题树，因此改色后的 SVG 可重新打开并继续转换。
6. Newick 格式与进化树工作台由可选插件提供：经典插件见 `examples/phylo/`，iTOL 风格插件见 `examples/phylo_itol/`（二者择一启用）。

## 目录结构

```text
MindMapStudio/
├── main.py                  # 程序入口
├── requirements.txt         # 运行依赖
├── pyproject.toml           # 项目元数据与可选安装
├── CHANGELOG.md             # 更新记录
├── .github/workflows/       # CI
├── mindmap_studio/
│   ├── model.py             # 统一数据模型
│   ├── shapes.py            # 节点形状几何（矩形/多边形/星形/钢笔等）
│   ├── layout.py            # 自动布局、节点偏移与连线路径
│   ├── svg_render.py        # SVG 生成、PDF 导出与回读
│   ├── registry.py          # 格式注册与分派
│   ├── cli.py               # 命令行
│   ├── gui.py               # PySide6 界面
│   ├── editor_gui.py        # 节点形状/背景/连线编辑对话框
│   ├── text_gui.py          # 主题文字格式对话框
│   ├── fonts.py             # 内置字体注册与本机字体发现
│   ├── assets/fonts/        # 内置思源黑体与 OFL 说明
│   ├── formats/             # 各格式读写器
│   └── plugins/             # 插件系统（核心不依赖具体插件）
│       ├── api.py           # API v1/v2/v3 契约
│       ├── json_plugins.py  # JSON 插件解析引擎
│       ├── manager.py       # 插件发现、安装与分发
│       ├── phylo.py         # 进化树：Newick 解析与环形/扇形布局（经典）
│       ├── phylo_render.py  # 进化树：SVG 渲染（插件层）
│       ├── phylo_itol.py    # 进化树：iTOL 风格布局/数据集/渲染
│       └── phylo_gui.py     # 进化树：工作台对话框（插件层）
├── plugins/                 # 本地插件目录（.gitkeep 占位，内容不提交）
├── examples/
│   ├── plugins/             # 通用示例插件（CSV、极光主题、节点编辑）
│   ├── phylo/               # Newick 进化树插件与示例（经典）
│   ├── phylo_itol/          # iTOL 风格进化树插件、示例树与数据集
│   └── sample_outline.csv   # CSV 插件示例输入
├── tests/
│   ├── make_samples.py      # 生成各格式样例
│   ├── samples/             # 样例文件
│   └── test_*.py            # 回归测试
├── PLUGINS.md               # 插件开发说明
├── CONTRIBUTING.md          # 贡献指南
└── LICENSE                  # MIT 许可证
```

## 插件

插件使用 **JSON** 编写，无需编程。把 `.json` 文件放进项目根目录的 `plugins/`（或设置环境变量 `MINDMAP_STUDIO_PLUGINS` 指向其他目录）即可自动加载；也可以把插件 JSON **拖入软件窗口**，或在 **插件 → 插件管理…** 中点击“安装插件…”。插件窗口支持查看错误、启用/禁用与重新加载；功能入口按插件动态生成。

- `type: "format"`：新增读取/导出格式。
- `type: "theme"`：调整背景、节点形状与配色、文字和连线。
- `type: "phylo"`（API v2/v3）：Newick 进化树工作台，支持布局、注释、图例与 PDF 导出；`"engine": "itol"` 启用 iTOL 风格引擎（数据集、高亮、分支规则、比例尺）。启用后“插件”菜单出现对应工作台项，禁用或移除后自动消失。
- `type: "editor"`（API v3）：开启画布节点拖动、逐节点形状编辑与直角/贝塞尔连线切换；“编辑”菜单相应入口随插件启用状态显示或隐藏。

示例见 `examples/plugins/`、`examples/phylo/` 与 `examples/phylo_itol/`，完整说明见 [PLUGINS.md](PLUGINS.md)。

## 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖格式读取、交叉转换、SVG 颜色往返、编辑逻辑、CLI、插件接口与插件功能入口的动态增减。

## 社区贡献

欢迎提交 Issue 和 PR，参与方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

- 项目源代码：[MIT License](LICENSE)。
- 内置字体 `Source Han Sans CN Heavy`：SIL Open Font License 1.1，
  许可见 `mindmap_studio/assets/fonts/LICENSE-SourceHanSans.txt`；
  字体文件可再分发，但需保留该许可说明。

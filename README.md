# AllTheMindMap

多格式思维导图互转、SVG 矢量预览、字体与配色编辑工具。基于 Python + PySide6，提供图形界面和命令行两种用法。

> **AI 生成声明**
>
> 本仓库的源代码主要由 AI 编码助手生成或大幅修改，人工负责任务设计、代码审查、集成与测试。AI 生成内容可能存在错误或遗漏，请在使用前自行验证；本项目按 MIT 许可证“按原样”提供，不附带任何明示或暗示的保证。详见 [AI-NOTICE.md](AI-NOTICE.md)。

## 功能

- 读取：`opml`、`xmind`（新版 `content.json` 与旧版 `content.xml`）、`mm`（FreeMind/Freeplane）、`mmap`、`xmmap`、`mmat`、`xmmat`（MindManager 家族）、`twdx`（MindMapper）、`md`/`markdown`、`svg`，以及实验性 `mmas`、`emmx`、`emmo`、`mindnode`、`gmind`、`pos`、`km`。
- 导出：`svg`、`pdf`（矢量）、`png`（仅图形界面菜单）、`xmind`、`opml`、`mm`、`mmap`、`xmmap`、`mmat`、`xmmat`、`twdx`、`md`。
- **新建空白导图**：`Ctrl+N` 新建空白树状图，默认保存为 OPML；首次 `Ctrl+S` 直接弹出 `.opml` 保存对话框。
- **多文件选项卡**：每个打开的文件独立标签页，画布、大纲、选择、撤销栈互不干扰；可关闭/切换/重复打开聚焦原标签（`Ctrl+W` 关闭当前标签）。
- **从文件启动**：支持 `AllTheMindMap.exe "文件.opml"`，或在 Windows“打开方式”中选择本程序后直接打开图形界面并加载文件；设置默认应用仍需用户在 Windows 中手动确认。
- **字体**：独立“文本字体”工具栏读取本机字体库；内置 `Source Han Sans CN Heavy`（思源黑体），随软件分发并作为默认字体；文档字体写入 SVG 元数据，换电脑缺失时自动回退到内置字体。
- **逐主题文字格式**：重命名对话框可同时设置字体/字号/颜色；右键主题可打开“文字格式”；主题字体默认思源黑体。
- 以 SVG 矢量图预览，支持滚轮无级缩放、拖拽平移、适应窗口。
- **编辑导图内容**：新增子节点、新增同级主题、重命名、删除、上移/下移；双击画布节点可重命名，左侧大纲双击可就地编辑主题文字。
- **多选与右键菜单**：按住 `Ctrl` 点击画布/大纲多选主题；右键主题提供“新增子级主题 / 文字格式 / 重命名 / 删除”，右键空白画布提供新建、打开、保存、导出、适应窗口与“背景颜色设置”。
- 点击任意主题（画布或左侧大纲）修改**填充色**和**边框色**，也能一键恢复默认配色；颜色会写入导出的 SVG 及其他支持样式的格式。
- `Ctrl+S` 将修改**保存回原文件格式**（SVG、OPML、XMind、Markdown 等），不会强制改成 SVG。
- 从任意支持格式一键导出 SVG 思维导图图片。
- 命令行批量转换、跨格式互转。
- **JS 插件（方案 C）**：`.atmmp` 插件包在 QJSEngine 中运行，开放文件、HTTP、UI、设置等完整宿主 API，可注册命令、贡献格式/主题等能力。
- **多语言界面**：内置语言包插件支持中文、英语、法语、俄语、西班牙语（不含阿拉伯语）；语言在「编辑 → 首选项 → 语言」设置，默认跟随系统，不支持的系统语言回退英语。

## 快速开始

需要 Python 3.10 或更高版本。

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python main.py
# 可选：安装为命令 allthemindmap / allthemindmap-gui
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
滚轮缩放 / 拖拽平移
```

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
| `.mmas` / `.emmx` / `.emmo` | MindMaster / 亿图 | ZIP/JSON/XML 多路识别（实验性） | 不支持 |
| `.mindnode` | MindNode | ZIP/plist/JSON 多路识别（实验性） | 不支持 |
| `.gmind` | GitMind | JSON 主题树识别（实验性） | 不支持 |
| `.pos` / `.km` | POS / KityMinder | JSON/XML/缩进文本识别（实验性） | 不支持 |
| `.md` / `.markdown` | Markdown | 标题 + 缩进列表 | 标题 + 缩进列表 |
| `.svg` | 本工具 | 读取内嵌元数据，同步外部改动的颜色 | 纯矢量 SVG |

说明：

1. 现代 `.mmap` 是 ZIP + `Document.xml`，可完整恢复主题树；早期二进制 `.mmap` 没有公开规范，只能抽取其中可读文本，不能保证完整还原。
2. `.twdx` 的官方 schema 未公开，采用通用主题树识别；复杂图形（关系线、任务、图片）不保留，仅保留主题文本与层级。
3. 跨格式转换以**主题树**为核心，各软件特有元素（标记、公式、附件、备注样式等）不在保留范围内。
4. 写出的 `.mmap` 为 MindManager 的 XML/ZIP 结构；若目标软件版本只接受旧二进制格式，请改用 `.xmmap`。
5. SVG 内嵌 `metadata` 保存原始主题树，因此改色后的 SVG 可重新打开并继续转换。

## 目录结构

```text
AllTheMindMap/
├── main.py                  # 程序入口
├── requirements.txt         # 运行依赖
├── pyproject.toml           # 项目元数据与可选安装
├── CHANGELOG.md             # 更新记录
├── AI-NOTICE.md             # AI 生成声明
├── .github/workflows/       # CI
├── allthemindmap/
│   ├── model.py             # 统一数据模型
│   ├── shapes.py            # 节点形状几何（矩形/多边形/星形/钢笔等）
│   ├── layout.py            # 自动布局、节点偏移与连线路径
│   ├── svg_render.py        # SVG 生成、PDF 导出与回读
│   ├── registry.py          # 格式注册与分派
│   ├── cli.py               # 命令行
│   ├── gui.py               # PySide6 界面
│   ├── text_gui.py          # 主题文字格式对话框
│   ├── fonts.py             # 内置字体注册与本机字体发现
│   ├── assets/fonts/        # 内置思源黑体与 OFL 说明
│   └── formats/             # 各格式读写器
├── tests/
│   ├── make_samples.py      # 生成各格式样例
│   ├── samples/             # 样例文件
│   └── test_*.py            # 回归测试
├── CONTRIBUTING.md          # 贡献指南
└── LICENSE                  # MIT 许可证
```

## 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖格式读取、交叉转换、SVG 颜色与字体往返、编辑逻辑、GUI 交互与 CLI。

## 社区贡献

欢迎提交 Issue 和 PR，参与方式见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

- 项目源代码：[MIT License](LICENSE)。
- 内置字体 `Source Han Sans CN Heavy`：SIL Open Font License 1.1，
  许可见 `allthemindmap/assets/fonts/LICENSE-SourceHanSans.txt`；
  字体文件可再分发，但需保留该许可说明。

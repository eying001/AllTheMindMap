# 更新记录

## 0.5.1

- Shift+拖拽斜角控制点保持等比缩放。
- 节点文字支持框内水平/垂直对齐和 px 偏移。
- 启动时不再创建空白选项卡，直接显示未打开文件页。

## 0.5.0

- 新增实验性导入：mmas、emmx、emmo、mindnode、gmind、pos、km。
- 节点形状编辑器支持 PNG/SVG 图片形状；图片形状不可改颜色，可任意拉伸缩放。

## 0.4.4

- XMind 导出保存布局类型、主题最终样式、节点形状/尺寸/偏移/字体等数据。
- Win11 工具栏精简：移除导出、重命名、删除、上移、下移按钮，保留快捷键。
- 右键菜单统一为「添加子节点」。

## 0.4.3

- 修复节点缩放控制点过于灵敏、图形不跟随鼠标的问题；改为锚定对边并用偏移补偿自动布局。

## 0.4.2

- 插件管理新增「插件详情」页面，读取插件包内 README.md；无 Markdown 时显示「插件功能未知」。
- 示例插件补充内置 README.md 功能说明。

## 0.4.1

- 左侧主题大纲支持拖拽节点及其子树到其他节点下。
- 画布新增选择/手形模式；选择模式支持背景框选、拖动节点、8 个控制点缩放变形。
- 新增「连线文字」插件：节点无底色，文字直接压在连接线上。
- iTOL 分组与分支：选中节点建组、组分支颜色、组底色/透明度/覆盖范围。
- 非进化树文件打开 iTOL 工作台时全部选项锁定。

## 0.4.0

- 方案 C：新增 QJSEngine JavaScript 插件运行时，插件统一打包为 `.atmmp`（ZIP + manifest.json + main.js）。
- 开放完整宿主 API：文件系统、HTTP、UI 对话框、QSettings、应用信息；不再使用权限白名单。
- 旧 `.json` 插件格式完全移除，不再加载。
- 插件管理、安装、卸载、启用/禁用只处理 `.atmmp`。
- 新增「首选项 → 语言」，支持中文、英语、法语、俄语、西班牙语（不含阿拉伯语）。
- 语言默认跟随系统；不支持的系统语言回退英语。
- 新增 `.atmmp` 示例：Hello、主题、语言包、节点编辑、图片、CSV、AI、iTOL。
- 安装包内置 `node_editor.atmmp`、`image_support.atmmp`、`language_pack.atmmp`。

## 0.3.3

- 修复 OPML 的“打开方式”仍显示旧 MindMapStudio 名称的问题。
- 清理旧版 MindMapStudio 的 Applications 注册与打开方式缓存。
- 注册 AllTheMindMap 为 OPML 的打开方式候选。
- 安装包仍只内置 node_editor.json 与 image_support.json。

## 0.3.2

- 首选项补充常规、外观、导出三组实用设置。
- 常规：新建导图默认格式、关闭标签前确认未保存修改。
- 外观：新导图默认背景色、默认连线方式、默认字体。
- 导出：快速导出默认格式。
- AI API 页仅在安装并启用 AI 插件后出现；未安装 AI 插件时完全不显示。
- 安装包仍只内置 node_editor.json 与 image_support.json。

## 0.3.1

- 「编辑」菜单新增「首选项…」。
- 首选项新增 AI API 页面：视觉模型预设、API URL、模型 ID、Key；文字模型 URL、模型 ID、Key。
- 插件新增的功能从「插件」菜单移到「编辑」菜单。
- AI 工作流命令点击时先检查对应 API Key：为空先打开首选项 AI 页，配置后才选择文件。

## 0.3.0

- 应用与项目更名为 AllTheMindMap。
- Python 包、命令行入口、GUI/CLI 可执行文件、安装目录与卸载项同步更名。
- 插件环境变量改为 ALLTHEMINDMAP_PLUGINS，旧 MINDMAP_STUDIO_PLUGINS 继续兼容。
- 安装包仍只内置 node_editor.json 与 image_support.json。

## 0.2.2

- 插件管理新增“打开插件文件夹”。
- 插件管理新增“卸载选中插件”：删除主插件目录中的插件文件，并立即移除其格式/主题/工作流能力。
- 示例或外部目录插件不允许由插件管理删除，避免误删源码。
- 安装包仍只内置 node_editor.json 与 image_support.json。

## 0.2.1

- 安装包只内置修改后的 node_editor.json 与 image_support.json 两个插件。
- 移除安装包内 AI、CSV、极光主题等示例插件（源码 examples 仍保留新版）。
- 旧版插件文件不再打包。

## 0.2.0

- 插件系统升级到 schema 4：一个 JSON 可贡献格式、主题、节点编辑、图片、进化树等能力，不再需要新增顶层 type。
- 新增通用工作流命令：fs.collect、ai.vision、ai.chat、http.request、template.render、doc.from_tree。
- examples/plugins 全部迁移到 schema 4：AI、CSV、图片、节点编辑、极光主题；iTOL 示例压缩包同步迁移。
- AI 插件改为纯声明式工作流，四个菜单命令由 JSON 定义。
- 旧版 type 插件继续兼容。

## 0.1.3

- 新增 AI 思维导图助手插件：视觉模型与文字模型双 API 配置。
- 图片分析生成 OPML/XMind；文件汇总、文件夹关系图、文件夹综述导图。
- 内置中文提示词、JSON 主题树解析、PDF/DOCX/PPTX/XLSX/思维导图文件文本提取。
- 文字模型 URL/Key/模型完全自定义；视觉模型提供 4 个预设并允许替换模型 ID。

## 0.1.2

- 新增图片节点：支持 JPG/JPEG、PNG、GIF、SVG、WebP，可在主题内预览并调整显示尺寸。
- SVG/PDF/PNG/JPG 导出会绘制图片；XMind 导出写入 resources/ 并保留图片。
- OPML、FreeMind、MindManager、MindMapper、Markdown 等不支持内嵌图片的格式只导出文字。
- 新增 `type: "image"` 图片插件。

## 0.1.1

- 支持以文件路径启动图形界面：`AllTheMindMap.exe "文件.opml"` 会直接打开并加载文件；CLI 选项参数仍进入命令行模式。
- Windows“打开方式”选择本程序后可正常打开文件（默认应用仍需用户手动设置）。
- 修复 CLI 在非 UTF-8 控制台输出中文时可能失败的问题。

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

### 工程

- 命令行批量转换、`--font` 字体选项。
- 回归测试覆盖格式、编辑、SVG 往返、字体与 GUI。
- 内置字体许可说明见 `allthemindmap/assets/fonts/LICENSE-SourceHanSans.txt`。

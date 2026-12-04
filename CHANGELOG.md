# 更新记录

## 0.1.1

- 支持以文件路径启动图形界面：`MindMapStudio.exe "文件.opml"` 会直接打开并加载文件；CLI 选项参数仍进入命令行模式。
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
- 内置字体许可说明见 `mindmap_studio/assets/fonts/LICENSE-SourceHanSans.txt`。

# 参与开发

欢迎提交格式支持、Bug 修复、美化主题和文档改进。

## 开发环境

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## 提交前检查

```bash
python -m compileall -q allthemindmap main.py tests
python -m unittest discover -s tests -v
```

测试覆盖格式读取、交叉转换、SVG 颜色往返、编辑逻辑、CLI 与插件接口。新增格式或插件时，请在 `tests/samples/` 或 `examples/` 提供可复现的最小样例，并补充对应测试。

## 代码约定

- 统一数据模型是 `MapDocument` / `MindNode`；格式解析只负责转换成这棵树，不要把格式专有结构带进渲染层。
- 新增格式请放在 `allthemindmap/formats/`，并在 `allthemindmap/registry.py` 注册；可独立发布的格式更推荐做成 `.atmmp` 插件，见 [PLUGINS.md](PLUGINS.md)。
- 插件统一打包为 `.atmmp`（ZIP：`manifest.json` + `main.js`），放在 `examples/plugins/` 或本地 `plugins/`；不要直接修改主程序内部注册表。
- 渲染相关改动请同时检查 GUI 预览、SVG 文件与 PNG 导出结果一致。

## 提交 PR

1. 一个 PR 只做一件事；说明问题背景、改动点和验证方式。
2. 保持命令行可用，不要引入必须联网才能完成的初始化。
3. 插件请附加载截图与示例文件；文档改动同步更新 `README.md` 或 `PLUGINS.md`。

本项目使用 MIT 许可证，提交即表示同意你的贡献以 MIT 许可发布。

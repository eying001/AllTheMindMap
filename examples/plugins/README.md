# .atmmp 插件示例

AllTheMindMap 0.4 起只加载 `.atmmp` 插件包；旧 `.json` 插件已移除。

`.atmmp` 是 ZIP，至少包含：

```text
manifest.json
main.js
```

`main.js`：

```js
function activate(api) {
  api.registerCommand("hello", "Hello…", function () {
    api.log("hello");
  });
}

function deactivate() {}
```

完整 API、包格式、语言包说明见仓库根目录的 [PLUGINS.md](../../PLUGINS.md)。

示例包：

- `js-示例-hello.atmmp`：最小可执行命令
- `js-主题示例.atmmp`：通过 `api.contribute` 贡献主题
- `多语言包-language-pack.atmmp`：中文、英语、法语、俄语、西班牙语
- `节点布局与形状编辑器.atmmp`
- `图片嵌入.atmmp`
- `美学主题模板包.atmmp`：9 套主题模板（含极光深色），在「编辑」二级菜单切换
- `CSV 大纲格式.atmmp`
- `AI 思维导图助手.atmmp`
- `iTOL风格进化树.atmmp`（Newick / iTOL 风格进化树）

> `.atmmp` 插件拥有当前用户权限，可访问文件、网络和 UI，只安装可信来源。

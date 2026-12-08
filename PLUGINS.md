# AllTheMindMap 插件开发说明（.atmmp / QJSEngine）

AllTheMindMap 0.4 起只支持 **`.atmmp` 插件包**。旧的 `.json` 插件格式已完全移除，不再加载。

## 1. 安装方式

把 `.atmmp` 文件拖入「插件 → 插件管理…」，或点击「安装插件…」选择它。

插件管理支持：

- 安装 / 覆盖
- 启用 / 禁用
- 卸载（只允许删除主插件目录中的包）
- 打开插件文件夹
- 查看加载错误

## 2. 包结构

`.atmmp` 是一个 ZIP 包，至少包含：

```text
manifest.json
main.js
```

可选：

```text
README.md
assets/*
locales/*
```

示例：

```json
{
  "schema": 1,
  "format": "atmmp",
  "id": "org.example.hello",
  "name": "Hello 插件",
  "version": "1.0.0",
  "description": "最小插件",
  "api": 1,
  "main": "main.js",
  "permissions": []
}
```

`main.js` 必须提供：

```js
function activate(api) {
  api.registerCommand("hello", "Hello…", function () {
    api.log("hello");
  });
}

function deactivate() {}
```

## 3. 完整 API

JS 在 Qt `QJSEngine` 中运行。插件可以读写用户有权限的文件、发起 HTTP 请求、打开对话框、修改设置；不再使用权限白名单限制。

| API | 说明 |
| --- | --- |
| `api.fs.readText(path)` / `writeText` | 读写文本文件 |
| `api.fs.readBase64` / `writeBase64` | 读写二进制 |
| `api.fs.exists` / `listDir` / `mkdir` / `remove` / `copy` / `move` | 文件系统操作 |
| `api.http.request(method, url, headers, body)` | HTTP 请求，返回 `{ok,status,body}` |
| `api.http.get(url)` | GET 简写 |
| `api.ui.message/confirm/input` | 消息、确认、输入对话框 |
| `api.ui.openFile/saveFile/selectFolder` | 文件/文件夹选择 |
| `api.ui.openUrl` | 打开 URL |
| `api.settings.get/set/remove` | 插件 QSettings |
| `api.app.version/appDir/locale/systemLocale` | 应用信息 |
| `api.plugins.list/reload/setEnabled/install` | 插件管理 |
| `api.window` | 当前主窗口 QObject（可访问 Qt 控件） |
| `api.registerCommand(id, title, fn)` | 注册可执行命令（编辑菜单） |
| `api.registerLocale(code, label)` | 注册语言 |
| `api.registerTranslations(code, dict)` | 注册“中文原文 → 译文” |
| `api.contribute(data)` | 贡献 formats/themes/phylo/editor/image/ai/commands |
| `api.locale()` / `api.setLocale(code)` | 当前语言/切换语言 |
| `api.log` / `api.showMessage` | 日志/消息 |
| `api.pluginDir()` / `api.readText(path)` | 插件包内资源 |

## 4. 语言包

语言包本身也是 `.atmmp`：

```js
function activate(api) {
  api.registerLocale("en-US", "English");
  api.registerTranslations("en-US", { "文件": "File" });
}
```

内置语言包支持中文、英语、法语、俄语、西班牙语，不含阿拉伯语。
默认跟随系统；系统语言不在支持范围时使用英语。语言在「编辑 → 首选项 → 语言」中设置。

## 5. 示例

`examples/plugins/` 中所有示例都是 `.atmmp`：

- `js-示例-hello.atmmp`
- `js-主题示例.atmmp`
- `多语言包-language-pack.atmmp`
- `节点布局与形状编辑器.atmmp`
- `图片嵌入.atmmp`
- `美学主题模板包.atmmp`：9 套主题模板（含极光深色），在「编辑」二级菜单切换
- `CSV 大纲格式.atmmp`
- `AI 思维导图助手.atmmp`

## 6. 安全说明

方案 C 按要求开放了完整宿主能力，因此 `.atmmp` 插件等同于本机可执行扩展：

- 只安装可信来源的包；
- 插件可以访问网络和文件；
- 插件崩溃由宿主隔离，但插件代码拥有当前用户权限。

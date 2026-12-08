"""方案 C：基于 QJSEngine 的 JS 插件运行时。

插件以 ``.atmmp`` ZIP 发布（manifest.json + main.js）；main.js 提供
``activate(api)``。按用户要求开放完整宿主 API（文件、HTTP、UI、设置）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, Slot
from PySide6.QtQml import QJSEngine, QJSValue

from .api import API_VERSION, JSPlugin
from .js_api import JSAppAPI, JSFsAPI, JSHttpAPI, JSPluginsAPI, JSSettingsAPI, JSUIAPI
from ..i18n import translation_manager


class JSPluginError(Exception):
    pass


class JSPluginBridge(QObject):
    """暴露给 JS 的宿主 API；每个插件一个 bridge。"""

    def __init__(self, plugin: JSPlugin, manager) -> None:
        super().__init__()
        self.plugin = plugin
        self.manager = manager
        self.callbacks: dict[str, QJSValue] = {}
        self.fs_api = JSFsAPI(self)
        self.http_api = JSHttpAPI(self)
        self.ui_api = JSUIAPI(self)
        self.settings_api = JSSettingsAPI(self)
        self.app_api = JSAppAPI(self)
        self.plugins_api = JSPluginsAPI(self, self)

    @Property(QObject, constant=True)
    def fs(self):
        return self.fs_api

    @Property(QObject, constant=True)
    def http(self):
        return self.http_api

    @Property(QObject, constant=True)
    def ui(self):
        return self.ui_api

    @Property(QObject, constant=True)
    def settings(self):
        return self.settings_api

    @Property(QObject, constant=True)
    def app(self):
        return self.app_api

    @Property(QObject, constant=True)
    def plugins(self):
        return self.plugins_api

    @Property(QObject, constant=True)
    def window(self):
        from PySide6.QtWidgets import QApplication

        return QApplication.activeWindow()

    @Slot(str, str, QJSValue)
    def registerCommand(self, command_id: str, title: str, callback: QJSValue) -> None:
        cid = str(command_id).strip()
        if not cid or not callback.isCallable():
            raise JSPluginError("registerCommand 需要 commandId、title 和回调函数")
        self.callbacks[cid] = callback
        self.plugin.commands[cid] = {"title": str(title or cid), "js": True}

    @Slot("QVariantMap", result=bool)
    def contribute(self, data: dict) -> bool:
        """允许 JS 插件声明式贡献格式/主题/图片/编辑器/AI/命令。"""
        if not isinstance(data, dict):
            return False
        contributions = data.get("contributions")
        if isinstance(contributions, dict):
            self.plugin.contributions.update(contributions)
            nested_commands = contributions.get("commands")
            if isinstance(nested_commands, dict):
                self.plugin.commands.update(nested_commands)
            nested_menus = contributions.get("menus")
            if isinstance(nested_menus, list):
                self.plugin.menus.extend(nested_menus)
        elif any(key in data for key in ("formats", "themes", "theme", "phylo", "editor", "image", "ai")):
            self.plugin.contributions.update(data)
        commands = data.get("commands")
        if isinstance(commands, dict):
            self.plugin.commands.update(commands)
        menus = data.get("menus")
        if isinstance(menus, list):
            self.plugin.menus.extend(menus)
        return True

    @Slot(str, str)
    def registerLocale(self, code: str, label: str) -> None:
        translation_manager.register_locale(code, label, self.plugin.name)

    @Slot(str, "QVariantMap")
    def registerTranslations(self, code: str, strings: dict) -> None:
        translation_manager.register_translations(code, strings, self.plugin.name)

    @Slot(result=str)
    def locale(self) -> str:
        return translation_manager.locale

    @Slot(str)
    def setLocale(self, code: str) -> None:
        translation_manager.set_locale(code)
        translation_manager.retranslate_all()

    @Slot(str, str)
    def showMessage(self, title: str, text: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(self.manager.owner_widget(), str(title), str(text))

    @Slot(str)
    def log(self, text: str) -> None:
        print(f"[JS:{self.plugin.name}] {text}")

    @Slot(str, result=bool)
    def applyLayout(self, layout_id: str) -> bool:
        from PySide6.QtWidgets import QApplication
        from ..layout_types import LAYOUTS

        if layout_id not in LAYOUTS:
            return False
        window = QApplication.activeWindow()
        doc = getattr(window, "doc", None)
        if doc is None:
            return False
        doc.meta["layout_type"] = layout_id
        if hasattr(window, "modified"):
            window.modified = True
        if hasattr(window, "refresh_scene"):
            window.refresh_scene(fit=True)
        return True

    @Slot(result=str)
    def pluginDir(self) -> str:
        return str(Path(self.plugin.source).parent)

    @Slot(str, result=str)
    def readText(self, relative: str) -> str:
        """只允许读取插件自身目录内的文本资源。"""
        base = Path(self.plugin.runtime_dir or Path(self.plugin.source).parent).resolve()
        target = (base / relative).resolve()
        try:
            target.relative_to(base)
        except ValueError as exc:
            raise JSPluginError("插件只能读取自身目录内的资源") from exc
        if not target.is_file() or target.stat().st_size > 2 * 1024 * 1024:
            raise JSPluginError("资源不存在或超过 2MB")
        return target.read_text(encoding="utf-8")

    def run(self, command_id: str) -> None:
        callback = self.callbacks.get(command_id)
        if callback is None:
            raise JSPluginError(f"JS 命令不存在：{command_id}")
        result = callback.call()
        if result.isError():
            raise JSPluginError(result.toString())

    def deactivate(self) -> None:
        self.callbacks.clear()
        translation_manager.unregister_plugin(self.plugin.name)
        if self.plugin.runtime_dir:
            import shutil

            shutil.rmtree(self.plugin.runtime_dir, ignore_errors=True)
            self.plugin.runtime_dir = ""


def _load_script(source: str, label: str, source_path: Path, manager,
                 manifest: dict | None = None, runtime_dir: str = "") -> JSPlugin:
    engine = QJSEngine()
    engine.installExtensions(QJSEngine.Extension.ConsoleExtension)
    result = engine.evaluate(source, label)
    if result.isError():
        raise JSPluginError(f"{label}: {result.toString()}")

    if manifest is None:
        manifest_value = engine.globalObject().property("manifest")
        manifest = manifest_value.toVariant() if manifest_value.isObject() else None
    if not isinstance(manifest, dict):
        raise JSPluginError(f"{label}: 缺少 manifest.json 或 global manifest 对象")
    name = str(manifest.get("name") or "").strip()
    plugin_id = str(manifest.get("id") or name).strip()
    if not name:
        raise JSPluginError(f"{label}: manifest.name 不能为空")
    api_version = int(manifest.get("api", 1) or 1)
    if api_version > API_VERSION:
        raise JSPluginError(f"{name}: API {api_version} 高于宿主 {API_VERSION}")

    plugin = JSPlugin(
        name=name,
        version=str(manifest.get("version") or "0.0.0"),
        description=str(manifest.get("description") or "JavaScript 插件"),
        source=str(source_path),
        api_version=api_version,
        priority=int(manifest.get("priority", 100) or 100),
        js_id=plugin_id,
        manifest=dict(manifest),
        runtime_dir=runtime_dir,
        schema=int(manifest.get("schema", 5) or 5),
    )
    bridge = JSPluginBridge(plugin, manager)
    plugin.engine = engine
    plugin.bridge = bridge
    engine.globalObject().setProperty("api", engine.newQObject(bridge))

    activate = engine.globalObject().property("activate")
    if not activate.isCallable():
        raise JSPluginError(f"{name}: 缺少 function activate(api)")
    activated = activate.call([engine.newQObject(bridge)])
    if activated.isError():
        raise JSPluginError(f"{name}: activate 失败：{activated.toString()}")
    return plugin


def load_js_plugin(path: str | Path, manager) -> JSPlugin:
    path = Path(path).resolve()
    return _load_script(path.read_text(encoding="utf-8"), str(path), path, manager)


def load_atmmp_plugin(path: str | Path, manager) -> JSPlugin:
    """加载 .atmmp（ZIP：manifest.json + main.js + 资源）。"""
    import json
    import tempfile
    import zipfile

    path = Path(path).resolve()
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise JSPluginError(f"{path.name}: 不是有效的 .atmmp ZIP 包") from exc
    with archive:
        names = archive.namelist()
        if "manifest.json" not in names:
            raise JSPluginError(f"{path.name}: 缺少 manifest.json")
        manifest = json.loads(archive.read("manifest.json").decode("utf-8-sig"))
        if not isinstance(manifest, dict):
            raise JSPluginError(f"{path.name}: manifest.json 必须是对象")
        main_name = str(manifest.get("main") or "main.js")
        if main_name not in names:
            raise JSPluginError(f"{path.name}: 缺少 {main_name}")
        runtime = Path(tempfile.mkdtemp(prefix="atmmp-"))
        for info in archive.infolist():
            name = info.filename
            if not name or name.endswith("/"):
                continue
            target = (runtime / name).resolve()
            try:
                target.relative_to(runtime)
            except ValueError as exc:
                raise JSPluginError(f"{path.name}: 包内路径非法：{name}") from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))
        source = (runtime / main_name).read_text(encoding="utf-8")
    try:
        return _load_script(source, f"{path.name}:{main_name}", path, manager,
                            manifest=manifest, runtime_dir=str(runtime))
    except Exception:
        import shutil

        shutil.rmtree(runtime, ignore_errors=True)
        raise

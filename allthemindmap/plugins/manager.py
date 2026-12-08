"""插件发现、加载、安装与分发。

插件以 ``.atmmp`` 包（ZIP + manifest.json + main.js）发布；任何单个插件
出错都不会让主程序崩溃，错误统一记入 ``errors``，可在 GUI 的“插件管理”
窗口查看。
"""
from __future__ import annotations

import os
import shutil
import sys

from PySide6.QtCore import QCoreApplication
from dataclasses import fields
from pathlib import Path
from typing import Any

from ..model import MapDocument
from .api import (
    API_VERSION,
    AIPlugin,
    PLUGIN_PATH_ENV,
    EdgeStyle,
    EditorPlugin,
    FormatPlugin,
    ImagePlugin,
    JSPlugin,
    Plugin,
    PhyloPlugin,
    ThemePlugin,
    WorkflowPlugin,
)
from .json_plugins import JsonPluginError, plugin_filename


def app_dir() -> Path:
    """返回程序根目录。

    开发时是项目根目录（插件默认目录 ``<项目根目录>/plugins``）；
    被 PyInstaller 等工具打包后是 exe 所在目录，避免写入临时解包目录。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


class PluginManager:
    """插件注册表，同时提供加载、安装与运行期分发接口。"""

    def __init__(self) -> None:
        self.formats: dict[str, FormatPlugin] = {}
        self.themes: list[ThemePlugin] = []
        self.phylo: list[PhyloPlugin] = []
        self.editors: list[EditorPlugin] = []
        self.images: list[ImagePlugin] = []
        self.ais: list[AIPlugin] = []
        self.workflows: list[WorkflowPlugin] = []
        self.plugins: list[Plugin] = []
        self.errors: list[str] = []
        self.loaded = False
        self.js_deferred = False

    # ---------------------------- 发现与加载 ----------------------------

    def plugin_dirs(self) -> list[Path]:
        dirs: list[Path] = [app_dir() / "plugins"]
        # 兼容旧环境变量，避免已有脚本失效
        extra = (os.environ.get(PLUGIN_PATH_ENV)
                 or os.environ.get("MINDMAP_STUDIO_PLUGINS", ""))
        for part in extra.split(os.pathsep):
            if part.strip():
                dirs.append(Path(part.strip()).expanduser())
        unique: list[Path] = []
        for item in dirs:
            item = item.resolve()
            if item not in unique:
                unique.append(item)
        return unique

    def load_all(self, force: bool = False) -> None:
        """加载全部 .atmmp 插件；重复调用默认无副作用。"""
        if self.loaded and not force:
            return
        self.loaded = True
        if QCoreApplication.instance() is not None:
            self.js_deferred = False
        if force:
            self._dispose_js_plugins()
            self.formats.clear()
            self.themes.clear()
            self.phylo.clear()
            self.editors.clear()
            self.images.clear()
            self.ais.clear()
            self.workflows.clear()
            self.plugins.clear()
            self.errors.clear()
        for directory in self.plugin_dirs():
            self.load_directory(directory)

    def _dispose_js_plugins(self) -> None:
        for plugin in self.plugins:
            if isinstance(plugin, JSPlugin) and plugin.bridge is not None:
                try:
                    plugin.bridge.deactivate()
                except Exception:  # noqa: BLE001
                    pass

    def load_directory(self, directory: str | Path) -> None:
        path = Path(directory).expanduser()
        if not path.is_dir():
            return
        entries = list(path.glob("*.atmmp"))
        for entry in sorted(entries, key=lambda p: p.name):
            if entry.name.startswith("."):
                continue
            self.load_file(entry)

    def load_file(self, path: str | Path) -> Plugin | None:
        path = Path(path)
        try:
            if path.suffix.lower() == ".atmmp":
                if QCoreApplication.instance() is None:
                    # GUI 启动前没有 QCoreApplication，不能构造 QJSEngine；
                    # MainWindow 创建后会强制重新扫描。
                    self.js_deferred = True
                    return None
                from .js_plugins import load_atmmp_plugin

                plugin = load_atmmp_plugin(path, self)
            else:
                raise JsonPluginError("插件必须是 .atmmp 包")
        except Exception as exc:  # noqa: BLE001 - 单个插件失败不影响宿主
            self._error(f"{path.name}: {type(exc).__name__}: {exc}")
            return None
        self._register(plugin)
        return plugin

    def _register(self, plugin: Plugin) -> None:
        if plugin.api_version > API_VERSION:
            self._error(
                f"插件 {plugin.name}: API 版本 {plugin.api_version} 高于宿主 {API_VERSION}，不兼容"
            )
            return
        if any(existing.name == plugin.name for existing in self.plugins):
            self._error(f"插件 {plugin.name}: 与已有插件重名，已跳过")
            return
        self.plugins.append(plugin)
        if isinstance(plugin, FormatPlugin):
            self.register_format(plugin)
        if isinstance(plugin, ThemePlugin):
            self.register_theme(plugin)
        if isinstance(plugin, PhyloPlugin):
            self.register_phylo(plugin)
        if isinstance(plugin, EditorPlugin):
            self.register_editor(plugin)
        if isinstance(plugin, ImagePlugin):
            self.register_image(plugin)
        if isinstance(plugin, AIPlugin):
            self.register_ai(plugin)
        if isinstance(plugin, WorkflowPlugin):
            self.register_workflow(plugin)

    # ---------------------------- 安装 ----------------------------

    def target_path(self, plugin_name: str, suffix: str = ".atmmp") -> Path:
        return app_dir() / "plugins" / plugin_filename(plugin_name, suffix)

    def install(self, source: str | Path, overwrite: bool = False) -> tuple[Path, Plugin]:
        """校验、复制并立即加载一个外部 .atmmp 插件包。

        返回 ``(安装路径, 插件对象)``；目标已存在且 ``overwrite=False`` 时抛错。
        """
        source_path = Path(source).resolve()
        suffix = source_path.suffix.lower()
        if suffix != ".atmmp":
            raise JsonPluginError("插件文件必须是 .atmmp 包")
        from .js_plugins import load_atmmp_plugin

        preview = load_atmmp_plugin(source_path, self)
        target = self.target_path(preview.name, suffix)
        if target.exists() and not overwrite:
            raise JsonPluginError(f"插件已存在: {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target)
        # 替换同名旧插件后立即生效，无需重启或重新扫描全部目录
        for old in [p for p in self.plugins if p.name == preview.name]:
            if isinstance(old, JSPlugin) and old.bridge is not None:
                old.bridge.deactivate()
            self.plugins.remove(old)
            if isinstance(old, FormatPlugin):
                for ext, registered in list(self.formats.items()):
                    if registered is old:
                        self.formats.pop(ext, None)
            elif isinstance(old, ThemePlugin) and old in self.themes:
                self.themes.remove(old)
            if isinstance(old, PhyloPlugin) and old in self.phylo:
                self.phylo.remove(old)
            if isinstance(old, EditorPlugin) and old in self.editors:
                self.editors.remove(old)
            if isinstance(old, ImagePlugin) and old in self.images:
                self.images.remove(old)
            if isinstance(old, AIPlugin) and old in self.ais:
                self.ais.remove(old)
            if isinstance(old, WorkflowPlugin) and old in self.workflows:
                self.workflows.remove(old)
        plugin = load_atmmp_plugin(target, self)
        plugin.source = str(target)
        self._register(plugin)
        return target, plugin

    def uninstall(self, name: str) -> Path:
        """卸载一个已安装到插件目录的插件，删除文件并移除运行期能力。

        只允许删除主插件目录（``app_dir()/plugins``）下的文件；``examples``
        或 ``ALLTHEMINDMAP_PLUGINS`` 外部目录中的插件必须手动删除。
        """
        plugin = self.find(name)
        if plugin is None:
            raise ValueError(f"未找到插件：{name}")
        source = Path(plugin.source).resolve()
        managed = (app_dir() / "plugins").resolve()
        try:
            source.relative_to(managed)
        except ValueError as exc:
            raise ValueError(
                f"该插件来自示例或外部目录，不能由插件管理删除：{source}"
            ) from exc
        targets = [plugin]
        if isinstance(plugin, WorkflowPlugin):
            targets.extend(plugin.children)
        if isinstance(plugin, JSPlugin) and plugin.bridge is not None:
            plugin.bridge.deactivate()
        if source.exists():
            if source.is_dir():
                shutil.rmtree(source)
            else:
                source.unlink()
        for target in targets:
            if target in self.plugins:
                self.plugins.remove(target)
            if isinstance(target, FormatPlugin):
                for ext, registered in list(self.formats.items()):
                    if registered is target:
                        self.formats.pop(ext, None)
            if isinstance(target, ThemePlugin) and target in self.themes:
                self.themes.remove(target)
            if isinstance(target, PhyloPlugin) and target in self.phylo:
                self.phylo.remove(target)
            if isinstance(target, EditorPlugin) and target in self.editors:
                self.editors.remove(target)
            if isinstance(target, ImagePlugin) and target in self.images:
                self.images.remove(target)
            if isinstance(target, AIPlugin) and target in self.ais:
                self.ais.remove(target)
        if isinstance(plugin, WorkflowPlugin) and plugin in self.workflows:
            self.workflows.remove(plugin)
        return source

    # ---------------------------- 注册接口 ----------------------------

    def register_format(self, plugin: FormatPlugin) -> None:
        if plugin not in self.plugins:
            self.plugins.append(plugin)
        extensions = tuple(str(ext).lower().lstrip(".") for ext in plugin.extensions)
        plugin.extensions = extensions
        if not (extensions or plugin.sniff):
            self._error(f"格式插件 {plugin.name}: 未声明 extensions 或 sniff")
            return
        if not (plugin.reader or plugin.writer):
            self._error(f"格式插件 {plugin.name}: read/write 至少需要一个")
            return
        for ext in extensions:
            existing = self.formats.get(ext)
            if existing is not None and existing is not plugin:
                self._error(f"格式插件 {plugin.name}: 扩展名 .{ext} 已被 {existing.name} 占用")
                continue
            self.formats[ext] = plugin

    def register_theme(self, plugin: ThemePlugin) -> None:
        if plugin not in self.plugins:
            self.plugins.append(plugin)
        if plugin not in self.themes:
            self.themes.append(plugin)

    def register_phylo(self, plugin: PhyloPlugin) -> None:
        if plugin not in self.phylo:
            self.phylo.append(plugin)

    def register_editor(self, plugin: EditorPlugin) -> None:
        if plugin not in self.editors:
            self.editors.append(plugin)

    def register_image(self, plugin: ImagePlugin) -> None:
        if plugin not in self.images:
            self.images.append(plugin)

    def register_ai(self, plugin: AIPlugin) -> None:
        if plugin not in self.ais:
            self.ais.append(plugin)

    def register_workflow(self, plugin: WorkflowPlugin) -> None:
        """注册 schema 4 插件，并把其 contributions 展开成宿主能力。"""
        if plugin not in self.workflows:
            self.workflows.append(plugin)
        from .json_plugins import build_json_plugin

        base = {
            "api_version": plugin.api_version,
            "version": plugin.version,
            "enabled": plugin.enabled,
        }
        contributions = plugin.contributions or {}

        formats = contributions.get("formats") or []
        if isinstance(formats, dict):
            formats = [formats]
        for index, item in enumerate(formats):
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or item.get("extensions") or f"格式{index + 1}")
            data = {
                **base,
                **item,
                "type": "format",
                "name": f"{plugin.name} · {label}",
            }
            try:
                child = build_json_plugin(data, source=plugin.source)
                child.source = plugin.source
                self._register(child)
                # 子插件是宿主内部能力，不出现在「插件管理」列表中
                if child in self.plugins:
                    self.plugins.remove(child)
                plugin.children.append(child)
            except Exception as exc:  # noqa: BLE001
                self._error(f"工作流 {plugin.name} 的格式贡献失败: {type(exc).__name__}: {exc}")

        themes = contributions.get("themes") or contributions.get("theme")
        if isinstance(themes, dict):
            themes = [themes]
        for index, item in enumerate(themes or []):
            if not isinstance(item, dict):
                continue
            data = {
                **base,
                **item,
                "type": "theme",
                "name": f"{plugin.name} · {item.get('label') or f'主题{index + 1}'}",
            }
            try:
                child = build_json_plugin(data, source=plugin.source)
                child.source = plugin.source
                self._register(child)
                # 子插件是宿主内部能力，不出现在「插件管理」列表中
                if child in self.plugins:
                    self.plugins.remove(child)
                plugin.children.append(child)
            except Exception as exc:  # noqa: BLE001
                self._error(f"工作流 {plugin.name} 的主题贡献失败: {type(exc).__name__}: {exc}")

        for kind in ("phylo", "editor", "image"):
            item = contributions.get(kind)
            if not isinstance(item, dict):
                continue
            data = {
                **base,
                **item,
                "type": kind,
                "name": f"{plugin.name} · {item.get('label') or kind}",
            }
            if kind == "phylo":
                data.setdefault("workbench_label", f"{plugin.name} 工作台")
            try:
                child = build_json_plugin(data, source=plugin.source)
                child.source = plugin.source
                self._register(child)
                # 子插件是宿主内部能力，不出现在「插件管理」列表中
                if child in self.plugins:
                    self.plugins.remove(child)
                plugin.children.append(child)
            except Exception as exc:  # noqa: BLE001
                self._error(f"工作流 {plugin.name} 的 {kind} 贡献失败: {type(exc).__name__}: {exc}")

        # AI 贡献保留在 WorkflowPlugin 中，由通用工作流执行器读取；
        # 旧版 type: "ai" 插件仍然兼容。

    def active_workflows(self) -> list[WorkflowPlugin]:
        return sorted((p for p in self.workflows if p.enabled), key=lambda p: p.priority)

    def workflow_entries(self) -> list[tuple[WorkflowPlugin, str, dict]]:
        """返回 (插件, 命令 ID, 命令配置) 供 GUI 生成菜单。"""
        entries: list[tuple[WorkflowPlugin, str, dict]] = []
        for plugin in self.active_workflows():
            commands = plugin.commands if isinstance(plugin.commands, dict) else {}
            menus = plugin.menus if isinstance(plugin.menus, list) else []
            selected: list[str] = []
            for menu in menus:
                if not isinstance(menu, dict):
                    continue
                command_id = str(menu.get("command") or "")
                if command_id and command_id not in selected:
                    selected.append(command_id)
            if not selected:
                selected = list(commands)
            for command_id in selected:
                command = commands.get(command_id)
                if isinstance(command, dict):
                    entries.append((plugin, command_id, command))
        return entries

    def open_workflow(self, plugin: WorkflowPlugin, command_id: str, owner: Any,
                      initial_files: list[str] | None = None,
                      initial_folder: str = "") -> None:
        if isinstance(plugin, JSPlugin):
            if plugin.bridge is None:
                raise RuntimeError(f"JS 插件未激活：{plugin.name}")
            if command_id in plugin.bridge.callbacks:
                plugin.bridge.run(command_id)
                return
        from ..workflow_gui import WorkflowRunner

        WorkflowRunner(owner, plugin, command_id,
                       initial_files=initial_files,
                       initial_folder=initial_folder).exec()

    # ---------------------------- 节点编辑能力 ----------------------------

    def active_editors(self) -> list[EditorPlugin]:
        return sorted((p for p in self.editors if p.enabled), key=lambda p: p.priority)

    def editor_node_drag(self) -> bool:
        return any(plugin.node_drag for plugin in self.active_editors())

    def editor_shape_editing(self) -> bool:
        return any(plugin.shape_editor for plugin in self.active_editors())

    def editor_shapes(self) -> list[str]:
        from .. import shapes

        chosen: list[str] = []
        for plugin in self.active_editors():
            for name in plugin.shapes or ():
                if name in shapes.SHAPES and name not in chosen:
                    chosen.append(name)
        return chosen or list(shapes.SHAPES)

    def active_images(self) -> list[ImagePlugin]:
        return sorted((p for p in self.images if p.enabled), key=lambda p: p.priority)

    def image_enabled(self) -> bool:
        return bool(self.active_images())

    def image_label(self) -> str:
        plugins = self.active_images()
        return plugins[0].label if plugins else "插入图片…"

    def image_extensions(self) -> list[str]:
        extensions: list[str] = []
        for plugin in self.active_images():
            for ext in plugin.extensions:
                ext = str(ext).lower().lstrip(".")
                if ext and ext not in extensions:
                    extensions.append(ext)
        return extensions or ["jpg", "jpeg", "png", "gif", "svg", "webp"]

    def image_limits(self) -> tuple[float, float]:
        plugins = self.active_images()
        if not plugins:
            return (240.0, 200.0)
        return (float(plugins[0].max_width or 240.0),
                float(plugins[0].max_height or 200.0))

    def active_ai(self) -> list[AIPlugin]:
        return sorted((p for p in self.ais if p.enabled), key=lambda p: p.priority)

    def ai_enabled(self) -> bool:
        return bool(self.active_ai())

    def ai_config(self) -> dict:
        """汇总当前 AI 插件/工作流的 API 预设与提示词，供首选项使用。"""
        merged: dict = {"vision_providers": [], "text_defaults": {}, "prompts": {}}
        for plugin in self.active_workflows():
            ai = (plugin.contributions or {}).get("ai")
            if not isinstance(ai, dict):
                continue
            if ai.get("vision_providers"):
                merged["vision_providers"] = list(ai["vision_providers"])
            if ai.get("text_defaults"):
                merged["text_defaults"] = dict(ai["text_defaults"])
            if ai.get("prompts"):
                merged["prompts"] = dict(ai["prompts"])
        for plugin in self.active_ai():
            if plugin.vision_providers and not merged["vision_providers"]:
                merged["vision_providers"] = [dict(item) for item in plugin.vision_providers]
            if plugin.text_defaults and not merged["text_defaults"]:
                merged["text_defaults"] = dict(plugin.text_defaults)
            if plugin.prompts and not merged["prompts"]:
                merged["prompts"] = dict(plugin.prompts)
        return merged

    def default_edge_routing(self) -> str:
        routing = "bezier"
        for plugin in self.active_editors():
            value = str(plugin.edge_routing or "").lower()
            if value in ("bezier", "orthogonal"):
                routing = value
        return routing

    # ---------------------------- 进化树扩展点 ----------------------------

    def active_phylo(self) -> list[PhyloPlugin]:
        return [p for p in self.phylo if p.enabled]

    def phylo_config(self) -> dict:
        """合并所有启用进化树插件的配置（布局 + iTOL 风格数据集/标签/高亮等）。"""
        merged: dict = {}
        for plugin in self.active_phylo():
            merged.update(plugin.layout_config)
            merged.setdefault("layout", plugin.layout)
            if plugin.engine:
                merged["engine"] = plugin.engine
            if plugin.datasets:
                merged.setdefault("datasets", [])
                merged["datasets"] = [*merged["datasets"], *plugin.datasets]
            if plugin.labels:
                merged.setdefault("labels", {})
                merged["labels"] = {**merged["labels"], **plugin.labels}
            if plugin.branch:
                merged.setdefault("branch", {})
                merged["branch"] = {**merged["branch"], **plugin.branch}
            if plugin.branch_rules:
                merged.setdefault("branch_rules", [])
                merged["branch_rules"] = [*merged["branch_rules"], *plugin.branch_rules]
            if plugin.groups:
                merged.setdefault("groups", [])
                merged["groups"] = [*merged["groups"], *plugin.groups]
            if plugin.highlights:
                merged.setdefault("highlights", [])
                merged["highlights"] = [*merged["highlights"], *plugin.highlights]
            if plugin.scale_bar:
                merged.setdefault("scale_bar", {})
                merged["scale_bar"] = {**merged["scale_bar"], **plugin.scale_bar}
            if plugin.dataset_file:
                merged["dataset_file"] = plugin.dataset_file
            if plugin.legend:
                merged.setdefault("legend", {})
                merged["legend"] = {**merged["legend"], **plugin.legend}
            for key in ("background", "defs", "edge"):
                value = getattr(plugin, key, None)
                if value:
                    merged[key] = value
        return merged

    def legend_items(self, doc: MapDocument, result: Any) -> list[dict]:
        items: list[dict] = []
        for theme in self._active_themes():
            try:
                found = theme.legend_items(doc, result)
            except Exception as exc:  # noqa: BLE001
                self._error(f"主题 {theme.name} legend_items(): {type(exc).__name__}: {exc}")
                continue
            for item in found or []:
                if item not in items:
                    items.append(item)
        return items

    def legend_config(self) -> dict:
        merged: dict = {}
        for plugin in self.active_phylo():
            merged.update(plugin.legend or {})
        return merged

    def export_settings(self) -> dict:
        merged: dict = {}
        for theme in self._active_themes():
            try:
                merged.update(theme.export_settings() or {})
            except Exception as exc:  # noqa: BLE001
                self._error(f"主题 {theme.name} export_settings(): {type(exc).__name__}: {exc}")
        return merged

    def warn(self, message: str) -> None:
        self._error(message)

    def _error(self, message: str) -> None:
        if message not in self.errors:
            self.errors.append(message)

    # ---------------------------- 插件布局 / 渲染 / 工作台 ----------------------------

    def plugin_layout(self, doc: MapDocument) -> Any | None:
        """返回插件提供的布局结果；没有插件或普通导图返回 ``None``。"""
        if not (doc.meta.get("phylo") and self.active_phylo()):
            return None
        try:
            config = self.phylo_config()
            if str(config.get("engine") or "").lower() == "itol":
                from .phylo_itol import itol_layout

                return itol_layout(doc, config)
            from .phylo import phylo_layout

            return phylo_layout(doc.root, config)
        except Exception as exc:  # noqa: BLE001 - 插件布局失败不应阻断打开
            self._error(f"进化树布局失败: {type(exc).__name__}: {exc}")
            return None

    def plugin_render(self, doc: MapDocument, result: Any) -> str | None:
        """返回插件渲染的 SVG；``None`` 表示使用内置思维导图渲染。"""
        if not self.active_phylo() or result.extra.get("render") != "phylo":
            return None
        try:
            if result.extra.get("engine") == "itol":
                from .phylo_itol import render_itol_svg

                return render_itol_svg(doc, result, self)
            from .phylo_render import render_phylo_svg

            return render_phylo_svg(doc, result, self)
        except Exception as exc:  # noqa: BLE001 - 插件渲染失败时回退到内置渲染
            self._error(f"进化树渲染失败: {type(exc).__name__}: {exc}")
            return None

    def workbench_plugins(self) -> list[Any]:
        """返回提供「工作台」入口的已启用插件。"""
        items: list[Any] = [
            plugin for plugin in self.active_phylo() if plugin.workbench_label
        ]
        items.extend(
            plugin for plugin in self.active_ai() if plugin.workbench_label
        )
        return items

    def open_workbench(self, plugin: Any, owner: Any) -> None:
        """打开插件自带的工作台对话框。"""
        if isinstance(plugin, AIPlugin):
            from .ai_gui import AIWorkbenchDialog

            AIWorkbenchDialog(owner, plugin).exec()
            return
        from .phylo_gui import PhyloDialog

        PhyloDialog(owner, plugin).exec()

    # ---------------------------- 运行期分发 ----------------------------

    def _active_themes(self) -> list[ThemePlugin]:
        return sorted((t for t in self.themes if t.enabled), key=lambda t: t.priority)

    def apply_themes(self, doc: MapDocument, result: Any) -> None:
        for theme in self._active_themes():
            try:
                theme.decorate(doc, result)
            except Exception as exc:  # noqa: BLE001
                self._error(f"主题 {theme.name} decorate(): {type(exc).__name__}: {exc}")

    def edge_style(self, edge: Any, result: Any) -> EdgeStyle:
        merged = EdgeStyle()
        for theme in self._active_themes():
            try:
                override = theme.edge_style(edge, result)
            except Exception as exc:  # noqa: BLE001
                self._error(f"主题 {theme.name} edge_style(): {type(exc).__name__}: {exc}")
                continue
            if override is None:
                continue
            for field in fields(EdgeStyle):
                value = getattr(override, field.name)
                if value is not None and value != "":
                    setattr(merged, field.name, value)
        return merged

    def svg_defs(self) -> str:
        chunks: list[str] = []
        for theme in self._active_themes():
            try:
                text = theme.svg_defs()
            except Exception as exc:  # noqa: BLE001
                self._error(f"主题 {theme.name} svg_defs(): {type(exc).__name__}: {exc}")
                continue
            if text:
                chunks.append(text)
        return "\n".join(chunks)

    # ---------------------------- 管理辅助 ----------------------------

    def _reactivate_js(self, plugin: JSPlugin) -> None:
        from .js_plugins import load_atmmp_plugin

        fresh = load_atmmp_plugin(plugin.source, self)
        fresh.bridge.plugin = plugin
        plugin.engine = fresh.engine
        plugin.bridge = fresh.bridge
        plugin.commands = fresh.commands
        plugin.contributions = fresh.contributions
        plugin.menus = fresh.menus

    def set_enabled(self, name: str, enabled: bool) -> bool:
        found = False
        for plugin in self.plugins:
            if plugin.name == name:
                plugin.enabled = enabled
                found = True
                if isinstance(plugin, JSPlugin) and plugin.bridge is not None:
                    if not enabled:
                        plugin.bridge.deactivate()
                    elif enabled:
                        # 重新 activate 会重建命令和语言注册
                        self._reactivate_js(plugin)
                if isinstance(plugin, WorkflowPlugin):
                    for child in plugin.children:
                        child.enabled = enabled
        if not found:
            # 兼容按内部能力名直接启停（测试/高级用法）；管理界面只显示工作流父项
            for plugin in self.plugins:
                if not isinstance(plugin, WorkflowPlugin):
                    continue
                for child in plugin.children:
                    if child.name == name:
                        child.enabled = enabled
                        found = True
        return found

    def find(self, name: str) -> Plugin | None:
        return next((p for p in self.plugins if p.name == name), None)

    def owner_widget(self):
        """JS API 的对话框父窗口由调用方提供；默认无父窗口。"""
        return None

    def snapshot(self) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for plugin in self.plugins:
            if isinstance(plugin, JSPlugin):
                kind = "JS 沙箱"
                detail = (
                    f"{len(plugin.commands or {})} 个命令 · "
                    f"{len(plugin.manifest.get('permissions', []) or [])} 项权限"
                )
            elif isinstance(plugin, WorkflowPlugin):
                kind = "工作流"
                detail = (
                    f"schema {plugin.schema} · "
                    f"{len(plugin.commands or {})} 个命令 · "
                    f"{len(plugin.contributions or {})} 项能力"
                )
            elif isinstance(plugin, AIPlugin):
                kind = "AI"
                detail = (
                    f"{len(plugin.vision_providers)} 个视觉预设 · "
                    f"{len(plugin.prompts)} 条提示词"
                )
            elif isinstance(plugin, PhyloPlugin):
                kind = "进化树"
                detail = f"{plugin.layout} 布局 · {len(plugin.annotation_rules)} 条注释规则"
            elif isinstance(plugin, FormatPlugin):
                kind = "格式"
                detail = ", ".join(f".{ext}" for ext in plugin.extensions) or "按内容识别"
            elif isinstance(plugin, ThemePlugin):
                kind = "美化"
                detail = f"优先级 {plugin.priority}"
            elif isinstance(plugin, EditorPlugin):
                kind = "节点编辑"
                detail = ("拖拽" if plugin.node_drag else "") + \
                         (" · 形状" if plugin.shape_editor else "") + \
                         f" · {plugin.edge_routing}"
                detail = detail.strip(" ·")
            else:
                kind = "通用"
                detail = ""
            rows.append({
                "name": plugin.name,
                "kind": kind,
                "version": plugin.version,
                "description": plugin.description,
                "detail": detail,
                "source": plugin.source,
                "enabled": "true" if plugin.enabled else "false",
            })
        return rows


#: 全局单例。
plugin_manager = PluginManager()

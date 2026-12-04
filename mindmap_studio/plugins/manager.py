"""JSON 插件发现、加载、安装与分发。

插件以 ``.json`` 文件形式发布；任何单个插件出错都不会让主程序崩溃，
错误统一记入 ``errors``，可在 GUI 的“插件管理”窗口查看。
"""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import fields
from pathlib import Path
from typing import Any

from ..model import MapDocument
from .api import (
    API_VERSION,
    PLUGIN_PATH_ENV,
    EdgeStyle,
    EditorPlugin,
    FormatPlugin,
    Plugin,
    PhyloPlugin,
    ThemePlugin,
)
from .json_plugins import JsonPluginError, load_json_plugin, plugin_filename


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
        self.plugins: list[Plugin] = []
        self.errors: list[str] = []
        self.loaded = False

    # ---------------------------- 发现与加载 ----------------------------

    def plugin_dirs(self) -> list[Path]:
        dirs: list[Path] = [app_dir() / "plugins"]
        extra = os.environ.get(PLUGIN_PATH_ENV, "")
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
        """加载全部 JSON 插件；重复调用默认无副作用。"""
        if self.loaded and not force:
            return
        self.loaded = True
        if force:
            self.formats.clear()
            self.themes.clear()
            self.phylo.clear()
            self.editors.clear()
            self.plugins.clear()
            self.errors.clear()
        for directory in self.plugin_dirs():
            self.load_directory(directory)

    def load_directory(self, directory: str | Path) -> None:
        path = Path(directory).expanduser()
        if not path.is_dir():
            return
        for entry in sorted(path.glob("*.json"), key=lambda p: p.name):
            if entry.name.startswith("."):
                continue
            self.load_file(entry)

    def load_file(self, path: str | Path) -> Plugin | None:
        try:
            plugin = load_json_plugin(path)
        except Exception as exc:  # noqa: BLE001 - 单个插件失败不影响宿主
            self._error(f"{Path(path).name}: {type(exc).__name__}: {exc}")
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

    # ---------------------------- 安装 ----------------------------

    def target_path(self, plugin_name: str) -> Path:
        return app_dir() / "plugins" / plugin_filename(plugin_name)

    def install(self, source: str | Path, overwrite: bool = False) -> tuple[Path, Plugin]:
        """校验、复制并立即加载一个外部 JSON 插件。

        返回 ``(安装路径, 插件对象)``；目标已存在且 ``overwrite=False`` 时抛错。
        """
        source_path = Path(source).resolve()
        if source_path.suffix.lower() != ".json":
            raise JsonPluginError("插件文件必须是 .json 格式")
        plugin = load_json_plugin(source_path)
        target = self.target_path(plugin.name)
        if target.exists() and not overwrite:
            raise JsonPluginError(f"插件已存在: {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target)
        # 替换同名旧插件后立即生效，无需重启或重新扫描全部目录
        for old in [p for p in self.plugins if p.name == plugin.name]:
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
        plugin.source = str(target)
        self._register(plugin)
        return target, plugin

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

    def workbench_plugins(self) -> list[PhyloPlugin]:
        """返回提供「工作台」入口的已启用插件。"""
        return [plugin for plugin in self.active_phylo() if plugin.workbench_label]

    def open_workbench(self, plugin: PhyloPlugin, owner: Any) -> None:
        """打开插件自带的工作台对话框。"""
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

    def set_enabled(self, name: str, enabled: bool) -> bool:
        found = False
        for plugin in self.plugins:
            if plugin.name == name:
                plugin.enabled = enabled
                found = True
        return found

    def find(self, name: str) -> Plugin | None:
        return next((p for p in self.plugins if p.name == name), None)

    def snapshot(self) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for plugin in self.plugins:
            if isinstance(plugin, PhyloPlugin):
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

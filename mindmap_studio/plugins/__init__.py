"""MindMapStudio 插件子系统。

插件作者只需编写 JSON 文件；本包中的 Python 类型与函数是宿主内部实现。
"""
from .api import API_VERSION, PLUGIN_PATH_ENV, EditorPlugin, Plugin, PluginAPI
from .json_plugins import (
    JsonPluginError,
    JsonTheme,
    build_json_plugin,
    load_json_plugin,
    plugin_filename,
)
from .manager import PluginManager, app_dir, plugin_manager

__all__ = [
    "API_VERSION",
    "EditorPlugin",
    "PLUGIN_PATH_ENV",
    "JsonPluginError",
    "JsonTheme",
    "Plugin",
    "PluginAPI",
    "PluginManager",
    "app_dir",
    "build_json_plugin",
    "load_json_plugin",
    "plugin_filename",
    "plugin_manager",
]

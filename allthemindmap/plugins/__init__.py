"""AllTheMindMap 插件子系统。

插件作者只需编写 JSON 文件；本包中的 Python 类型与函数是宿主内部实现。
"""
from .api import API_VERSION, AIPlugin, JSPlugin, PLUGIN_PATH_ENV, EditorPlugin, ImagePlugin, Plugin, PluginAPI, WorkflowPlugin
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
    "AIPlugin",
    "EditorPlugin",
    "ImagePlugin",
    "JSPlugin",
    "PLUGIN_PATH_ENV",
    "JsonPluginError",
    "JsonTheme",
    "Plugin",
    "PluginAPI",
    "WorkflowPlugin",
    "PluginManager",
    "app_dir",
    "build_json_plugin",
    "load_json_plugin",
    "plugin_filename",
    "plugin_manager",
]

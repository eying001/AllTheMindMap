"""插件管理：打开插件目录、卸载已安装插件。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from allthemindmap.gui import PluginDialog
from allthemindmap.plugins.manager import PluginManager, app_dir


class PluginUninstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_uninstall_installed_workflow_removes_capabilities(self) -> None:
        manager = PluginManager()
        plugin_dir = app_dir() / "plugins"
        plugin_dir.mkdir(parents=True, exist_ok=True)
        import zipfile

        path = plugin_dir / "test_uninstall_editor.atmmp"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("manifest.json", json.dumps({
                "schema": 1, "format": "atmmp", "id": "test.uninstall",
                "name": "测试卸载编辑器", "version": "1.0.0",
                "description": "test", "api": 2, "main": "main.js",
            }, ensure_ascii=False))
            zf.writestr("main.js", (
                "function activate(api) {\n"
                "  api.contribute({editor: {node_drag: true}});\n"
                "}\nfunction deactivate() {}\n"
            ))
        try:
            manager.load_file(path)
            self.assertTrue(manager.editor_shape_editing())
            manager.uninstall("测试卸载编辑器")
            self.assertFalse(path.exists())
            self.assertFalse(manager.editor_shape_editing())
        finally:
            if path.exists():
                path.unlink()

    def test_external_plugin_cannot_be_uninstalled(self) -> None:
        manager = PluginManager()
        manager.load_directory(Path(__file__).resolve().parents[1] / "examples" / "plugins")
        external = next(
            p for p in manager.plugins
            if "examples" in str(p.source).replace("\\", "/")
        )
        with self.assertRaises(ValueError):
            manager.uninstall(external.name)

    def test_dialog_has_open_and_uninstall_buttons(self) -> None:
        dialog = PluginDialog()
        texts = [button.text() for button in dialog.findChildren(QPushButton)]
        self.assertIn("打开插件文件夹", texts)
        self.assertIn("卸载选中插件", texts)
        self.assertFalse(dialog.uninstall_button.isEnabled())
        if dialog.table.rowCount():
            dialog.table.selectRow(0)
            self.assertTrue(dialog.uninstall_button.isEnabled())
        dialog.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

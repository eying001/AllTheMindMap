"""schema 4 通用插件：能力贡献、工作流命令与示例插件迁移。"""
from __future__ import annotations

import json
import unittest
import zipfile
from pathlib import Path

from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from allthemindmap.plugins.manager import PluginManager

ROOT = Path(__file__).resolve().parents[1]


class WorkflowPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.manager = PluginManager()
        self.manager.load_directory(ROOT / "examples" / "plugins")

    def test_all_examples_are_atmmp_packages(self) -> None:
        packages = sorted((ROOT / "examples" / "plugins").glob("*.atmmp"))
        self.assertGreaterEqual(len(packages), 3)
        for path in packages:
            with zipfile.ZipFile(path) as zf:
                names = zf.namelist()
                with self.subTest(path=path.name):
                    self.assertIn("manifest.json", names)
                    self.assertIn("main.js", names)
                    manifest = json.loads(zf.read("manifest.json"))
                    self.assertEqual(manifest.get("format"), "atmmp")
                    self.assertTrue(manifest.get("name"))

    def test_contributions_are_expanded(self) -> None:
        self.assertIn("csv", self.manager.formats)
        self.assertTrue(self.manager.editor_shape_editing())
        self.assertTrue(self.manager.image_enabled())
        self.assertTrue(self.manager.themes)
        self.assertTrue(self.manager.active_workflows())

    def test_ai_workflow_asks_for_api_before_file_picker(self) -> None:
        from allthemindmap.workflow_gui import WorkflowRunner

        plugin = next(p for p in self.manager.active_workflows()
                      if p.name.startswith("AI 思维导图助手"))
        with patch.object(WorkflowRunner, "_load_ai",
                          return_value=({}, "", "", "", "")), \
             patch("allthemindmap.preferences_gui.PreferencesDialog.exec",
                   return_value=0), \
             patch("allthemindmap.workflow_gui.QFileDialog.getOpenFileNames") as picker:
            runner = WorkflowRunner(None, plugin, "image_to_map")
        picker.assert_not_called()
        self.assertIn("未配置", runner.status.text())
        runner.close()

    def test_ai_workflow_commands(self) -> None:
        entries = self.manager.workflow_entries()
        commands = {
            command_id for plugin, command_id, _ in entries
            if plugin.name.startswith("AI 思维导图助手")
        }
        self.assertEqual(
            commands,
            {"image_to_map", "files_to_map", "folder_relations", "folder_review"},
        )
        ai = next(p for p in self.manager.active_workflows()
                  if p.name.startswith("AI 思维导图助手"))
        self.assertEqual(len(ai.contributions["ai"]["vision_providers"]), 4)
        self.assertTrue(ai.contributions["ai"]["prompts"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

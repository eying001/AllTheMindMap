"""schema 4 通用插件：能力贡献、工作流命令与示例插件迁移。"""
from __future__ import annotations

import json
import unittest
import zipfile
from pathlib import Path

from unittest.mock import patch

from allthemindmap.plugins.manager import PluginManager

ROOT = Path(__file__).resolve().parents[1]


class WorkflowPluginTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = PluginManager()
        self.manager.load_directory(ROOT / "examples" / "plugins")

    def test_all_example_json_are_schema4(self) -> None:
        for path in sorted((ROOT / "examples" / "plugins").glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            with self.subTest(path=path.name):
                self.assertEqual(data.get("schema"), 4)
                self.assertNotIn("type", data)
                self.assertIsInstance(data.get("contributes"), dict)

    def test_itol_package_json_is_schema4(self) -> None:
        path = ROOT / "examples" / "plugins" / "itol_style_plugin.zip"
        with zipfile.ZipFile(path) as zf:
            data = json.loads(zf.read("itol_style_plugin/itol_style.json"))
        self.assertEqual(data.get("schema"), 4)
        self.assertIn("phylo", data.get("contributes", {}))

    def test_contributions_are_expanded(self) -> None:
        self.assertIn("csv", self.manager.formats)
        self.assertTrue(self.manager.editor_shape_editing())
        self.assertTrue(self.manager.image_enabled())
        self.assertTrue(self.manager.themes)
        # iTOL 只在 zip 中，不在自动加载目录；单独验证其 v4 清单即可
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
        commands = {command_id for _, command_id, _ in entries}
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

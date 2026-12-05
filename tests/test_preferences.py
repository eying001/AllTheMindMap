"""首选项与 AI API 设置页测试。"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from allthemindmap.preferences_gui import PreferencesDialog

ROOT = Path(__file__).resolve().parents[1]


class PreferencesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_ai_page_is_available(self) -> None:
        from allthemindmap.plugins import plugin_manager

        with patch.object(plugin_manager, "plugin_dirs",
                          return_value=[ROOT / "examples" / "plugins"]):
            plugin_manager.load_all(force=True)
            dialog = PreferencesDialog(None, initial_page="ai")
            titles = [dialog.nav.item(i).text() for i in range(dialog.nav.count())]
            self.assertIn("AI API", titles)
            self.assertTrue(hasattr(dialog.ai_page, "text_key"))
            self.assertTrue(hasattr(dialog.ai_page, "vision_key"))
            dialog.close()
        plugin_manager.load_all(force=True)

    def test_ai_page_hidden_without_ai_plugin(self) -> None:
        from allthemindmap.plugins import plugin_manager

        with patch.object(plugin_manager, "plugin_dirs", return_value=[]):
            plugin_manager.load_all(force=True)
            dialog = PreferencesDialog(None, initial_page="ai")
            titles = [dialog.nav.item(i).text() for i in range(dialog.nav.count())]
            self.assertNotIn("AI API", titles)
            self.assertEqual(dialog.stack.currentIndex(), 0)
            dialog.close()
        plugin_manager.load_all(force=True)

    def test_edit_menu_has_preferences(self) -> None:
        from allthemindmap.gui import MainWindow

        window = MainWindow()
        texts = [action.text() for action in window.edit_menu.actions()]
        self.assertIn("首选项…", texts)
        window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

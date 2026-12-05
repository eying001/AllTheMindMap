"""首选项与 AI API 设置页测试。"""
from __future__ import annotations

import unittest

from PySide6.QtWidgets import QApplication

from allthemindmap.preferences_gui import PreferencesDialog


class PreferencesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_ai_page_is_available(self) -> None:
        dialog = PreferencesDialog(None, initial_page="ai")
        titles = [dialog.nav.item(i).text() for i in range(dialog.nav.count())]
        self.assertIn("AI API", titles)
        self.assertTrue(hasattr(dialog.ai_page, "text_key"))
        self.assertTrue(hasattr(dialog.ai_page, "vision_key"))
        dialog.close()

    def test_edit_menu_has_preferences(self) -> None:
        from allthemindmap.gui import MainWindow

        window = MainWindow()
        texts = [action.text() for action in window.edit_menu.actions()]
        self.assertIn("首选项…", texts)
        window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""插件功能入口随插件加载状态动态增减的回归测试。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from allthemindmap.gui import MainWindow, PluginDialog  # noqa: E402
from allthemindmap.plugins import phylo_gui  # noqa: E402
from allthemindmap.plugins import plugin_manager  # noqa: E402

PHYLO_DIR = ROOT / "examples" / "phylo"


class PluginMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        settings = QSettings("AllTheMindMap", "AllTheMindMap")
        settings.setValue("plugins/disabled", [])
        settings.sync()
        self._empty = Path(tempfile.mkdtemp(prefix="mm-plugin-menu-empty-"))

    def tearDown(self) -> None:
        with patch.object(plugin_manager, "plugin_dirs", return_value=[self._empty]):
            plugin_manager.load_all(force=True)
        settings = QSettings("AllTheMindMap", "AllTheMindMap")
        settings.setValue("plugins/disabled", [])
        settings.sync()

    def _menu_texts(self, window: MainWindow) -> list[str]:
        return [action.text() for action in window.edit_menu.actions()]

    def test_no_plugin_hides_phylo_entry(self) -> None:
        with patch.object(plugin_manager, "plugin_dirs", return_value=[self._empty]):
            plugin_manager.load_all(force=True)
            window = MainWindow()
            texts = self._menu_texts(window)
            plugin_texts = [action.text() for action in window.plugin_menu.actions()]
            self.assertEqual(plugin_manager.active_phylo(), [])
            self.assertFalse(any("进化树工作台" in text for text in texts))
            self.assertTrue(any("插件管理" in text for text in plugin_texts))
            self.assertTrue(any("重新加载插件" in text for text in plugin_texts))
            window.close()

    def test_loaded_plugin_adds_and_disabling_removes_entry(self) -> None:
        with patch.object(plugin_manager, "plugin_dirs", return_value=[PHYLO_DIR]):
            plugin_manager.load_all(force=True)
            window = MainWindow()
            plugins = plugin_manager.active_phylo()
            self.assertEqual(len(plugins), 1)
            texts = self._menu_texts(window)
            expected = f"{plugins[0].name} · 进化树工作台…"
            self.assertEqual(texts.count(expected), 1)

            plugin_manager.set_enabled(plugins[0].name, False)
            window.sync_plugin_actions()
            self.assertFalse(any("进化树工作台" in t for t in self._menu_texts(window)))

            plugin_manager.set_enabled(plugins[0].name, True)
            window.sync_plugin_actions()
            self.assertEqual(self._menu_texts(window).count(expected), 1)
            window.close()

    def test_each_phylo_plugin_gets_own_entry(self) -> None:
        with patch.object(plugin_manager, "plugin_dirs", return_value=[self._empty]):
            plugin_manager.load_all(force=True)
            window = MainWindow()
        dummies = [
            SimpleNamespace(name="甲进化树", workbench_label="进化树工作台"),
            SimpleNamespace(name="乙进化树", workbench_label="进化树工作台"),
        ]
        with patch.object(plugin_manager, "active_phylo", return_value=dummies):
            window.sync_plugin_actions()
            texts = self._menu_texts(window)
            self.assertIn("甲进化树 · 进化树工作台…", texts)
            self.assertIn("乙进化树 · 进化树工作台…", texts)
        window.close()

    def test_menu_entry_opens_matching_workbench(self) -> None:
        with patch.object(plugin_manager, "plugin_dirs", return_value=[PHYLO_DIR]):
            plugin_manager.load_all(force=True)
            window = MainWindow()
            plugin = plugin_manager.active_phylo()[0]
            entry = next(
                action for action in window.edit_menu.actions()
                if action.text() == f"{plugin.name} · 进化树工作台…"
            )
            with patch.object(phylo_gui.PhyloDialog, "exec", return_value=0) as executed:
                with patch.object(phylo_gui.PhyloDialog, "__init__", return_value=None):
                    entry.trigger()
            self.assertEqual(executed.call_count, 1)
            window.close()

    def test_dropping_plugin_package_adds_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "installed" / "phylo.atmmp"
            with patch.object(plugin_manager, "plugin_dirs", return_value=[self._empty]):
                plugin_manager.load_all(force=True)
                window = MainWindow()
                self.assertFalse(any("进化树工作台" in t for t in self._menu_texts(window)))
                with patch.object(plugin_manager, "target_path", return_value=target):
                    with patch.object(PluginDialog, "exec", return_value=0):
                        window.install_plugin_file(str(PHYLO_DIR / "phylo_newick.atmmp"))
                self.assertTrue(target.exists())
                names = [p.name for p in plugin_manager.active_phylo()]
                self.assertTrue(names)
                self.assertIn(f"{names[0]} · 进化树工作台…", self._menu_texts(window))
                window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

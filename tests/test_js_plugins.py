"""方案 C：QJSEngine 沙箱插件与语言包测试。"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from allthemindmap.i18n import translation_manager
from allthemindmap.plugins.js_plugins import load_js_plugin
from allthemindmap.plugins.manager import PluginManager

ROOT = Path(__file__).resolve().parents[1]


class JSPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self) -> None:
        translation_manager.set_locale("zh-CN")

    def test_hello_js_registers_command(self) -> None:
        manager = PluginManager()
        from allthemindmap.plugins.js_plugins import load_atmmp_plugin

        plugin = load_atmmp_plugin(
            ROOT / "examples" / "plugins" / "js-示例-hello.atmmp", manager
        )
        self.assertEqual(plugin.commands["say-hello"]["title"], "JS Hello…")
        plugin.bridge.run("say-hello")

    def test_language_pack_has_five_un_languages_without_arabic(self) -> None:
        manager = PluginManager()
        manager.load_directory(ROOT / "examples" / "plugins")
        codes = {code for code, _ in translation_manager.available()}
        self.assertTrue({"zh-CN", "en-US", "fr-FR", "ru-RU", "es-ES"} <= codes)
        self.assertFalse(any(code == "ar" or code.startswith("ar-") for code in codes))
        translation_manager.set_locale("fr-FR")
        self.assertEqual(translation_manager.translate("文件"), "Fichier")

    def test_full_api_modules_are_exposed(self) -> None:
        from allthemindmap.plugins.js_plugins import load_atmmp_plugin

        manager = PluginManager()
        plugin = load_atmmp_plugin(
            ROOT / "examples" / "plugins" / "多语言包-language-pack.atmmp", manager
        )
        self.assertTrue(
            plugin.engine.evaluate("api.fs.exists('E:/')").toBool()
        )
        self.assertEqual(
            plugin.engine.evaluate("api.app.version()").toString(), "0.4.4"
        )
        self.assertTrue(plugin.engine.evaluate("typeof api.http.request").toString() == "function")
        self.assertTrue(plugin.engine.evaluate("typeof api.ui.message").toString() == "function")
        self.assertTrue(plugin.engine.evaluate("typeof api.plugins.list").toString() == "function")

    def test_language_preference_defaults_and_fallback(self) -> None:
        manager = PluginManager()
        manager.load_directory(ROOT / "examples" / "plugins")
        self.assertEqual(translation_manager.resolve_locale("de-DE"), "en-US")
        self.assertIn(translation_manager.resolve_locale("system"),
                      {code for code, _ in translation_manager.available()})

    def test_layout_engine_has_all_layouts(self) -> None:
        from allthemindmap.layout_types import LAYOUTS, layout_document
        from allthemindmap.model import MapDocument, MindNode

        root = MindNode(title="中心")
        child = MindNode(title="分支")
        child.children.append(MindNode(title="子项"))
        root.children.append(child)
        doc = MapDocument(root=root, title="布局")
        for kind in LAYOUTS:
            doc.meta["layout_type"] = kind
            result = layout_document(doc)
            self.assertGreaterEqual(len(result.nodes), 3)
            self.assertTrue(result.width > 0 and result.height > 0)

    def test_aesthetic_template_pack_switches_exclusive_theme(self) -> None:
        manager = PluginManager()
        manager.load_file(
            ROOT / "examples" / "plugins" / "美学主题模板包.atmmp"
        )
        plugin = manager.plugins[0]
        self.assertEqual(len(manager.themes), 10)
        self.assertEqual(sum(theme.enabled for theme in manager.themes), 1)
        plugin.bridge.run("theme-霓虹夜色")
        enabled = [theme.name for theme in manager.themes if theme.enabled]
        self.assertEqual(enabled, ["美学主题模板包 · 霓虹夜色"])

    def test_js_theme_contribution(self) -> None:
        manager = PluginManager()
        manager.load_directory(ROOT / "examples" / "plugins")
        names = [theme.name for theme in manager.themes]
        self.assertTrue(any("海盐薄荷" in name for name in names))

    def test_js_plugin_install_and_uninstall(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp, \
             patch("allthemindmap.plugins.manager.app_dir", return_value=Path(tmp)):
            manager = PluginManager()
            target, plugin = manager.install(
                ROOT / "examples" / "plugins" / "js-示例-hello.atmmp"
            )
            self.assertTrue(target.exists())
            self.assertIn("say-hello", plugin.commands)
            manager.uninstall(plugin.name)
            self.assertFalse(target.exists())

    def test_main_window_language_switch(self) -> None:
        from allthemindmap.gui import MainWindow
        from allthemindmap.plugins import plugin_manager
        from allthemindmap.preferences_gui import PreferencesDialog

        with patch.object(plugin_manager, "plugin_dirs",
                          return_value=[ROOT / "examples" / "plugins"]):
            plugin_manager.load_all(force=True)
            window = MainWindow()
            dialog = PreferencesDialog(window, initial_page="language")
            self.assertIsNotNone(dialog.language_page)
            dialog.language_page.combo.setCurrentIndex(
                dialog.language_page.combo.findData("en-US")
            )
            dialog._accept()
            translation_manager.retranslate_widget(window)
            edit_labels = [action.text() for action in window.edit_menu.actions()]
            self.assertIn("Undo", edit_labels)
            dialog.close()
            window.close()
        plugin_manager.load_all(force=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

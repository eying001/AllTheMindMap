"""GUI 画布交互回归：双击节点重命名不再抛异常。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from allthemindmap import editing, fonts, gui as gui_module  # noqa: E402
from allthemindmap.editor_gui import ShapeDialog  # noqa: E402
from allthemindmap.gui import MainWindow  # noqa: E402
from allthemindmap.plugins import PluginManager  # noqa: E402
from allthemindmap.plugins.phylo_gui import PhyloDialog  # noqa: E402


class CanvasInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_double_click_renames_node_without_attribute_error(self) -> None:
        """双击画布节点应进入重命名流程（此前会因 MindMapView.layout_result 抛 AttributeError）。"""
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        self.assertIsNotNone(window.layout_result)
        node = window.layout_result.nodes[-1]
        x, y, w, h = node.rect
        pos = window.view.mapFromScene(QPointF(x + w / 2, y + h / 2))
        called: list[object] = []
        with patch.object(window, "rename_node", side_effect=called.append):
            QTest.mouseDClick(window.view.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            QTest.qWait(20)
        self.assertEqual(len(called), 1)
        window.close()

    def test_drag_moves_node_and_edges_follow(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        before = window.layout_result.by_id[node.id].x
        scene = QPointF(window.layout_result.by_id[node.id].x,
                        window.layout_result.by_id[node.id].y)
        start = window.view.mapFromScene(scene)
        with patch.object(gui_module.plugin_manager, "editor_node_drag", return_value=True):
            QTest.mousePress(window.view.viewport(), Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, start)
            QTest.mouseMove(window.view.viewport(), start + QPoint(60, 25), 5)
            QTest.mouseRelease(window.view.viewport(), Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier, start + QPoint(60, 25))
        self.assertIsNotNone(node.offset_x)
        moved = window.layout_result.by_id[node.id]
        self.assertGreater(moved.x, before)
        edge = next(e for e in window.layout_result.edges if e.child_id == node.id)
        self.assertTrue(edge.path.startswith("M "))

        window.undo()
        restored = window.doc.find(node.id)
        self.assertIsNotNone(restored)
        self.assertIsNone(restored.offset_x)
        window.modified = False
        window.close()

    def test_shape_dialog_writes_shape_params(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        dialog = ShapeDialog(window, node)
        dialog.shape_combo.setCurrentIndex(dialog.shape_combo.findData("star"))
        dialog.title_edit.setText("星形主题")
        dialog.font_combo.setCurrentIndex(0)
        dialog.font_size.setValue(21)
        dialog.width_spin.setValue(150)
        dialog.height_spin.setValue(120)
        dialog.star_spin.setValue(7)
        dialog.apply()
        self.assertEqual(node.title, "星形主题")
        self.assertEqual(node.font_size, 21)
        self.assertEqual(node.shape, "star")
        self.assertEqual(node.shape_params["star_points"], 7)
        self.assertEqual(node.shape_params["width"], 150.0)

        dialog.fill_color = "#123456"
        dialog.gradient_check.setChecked(True)
        dialog.gradient_color = "#ABCDEF"
        dialog.gradient_span.setValue(60)
        dialog.gradient_position.setValue(40)
        dialog.gradient_angle.setValue(135)
        dialog.edge_color = "#334455"
        dialog.edge_width.setValue(2.25)
        dialog.edge_dash.setCurrentIndex(dialog.edge_dash.findData("dashdot"))
        dialog.edge_density.setValue(1.25)
        dialog.apply()
        self.assertEqual(node.fill, "#123456")
        self.assertTrue(node.shape_params["gradient"])
        self.assertEqual(node.shape_params["gradient_color"], "#ABCDEF")
        self.assertEqual(node.shape_params["gradient_span"], 60.0)
        self.assertEqual(node.shape_params["gradient_position"], 40.0)
        self.assertEqual(node.shape_params["gradient_angle"], 135.0)
        edge = window.doc.meta["edge_style"]
        self.assertEqual(edge["color"], "#334455")
        self.assertEqual(edge["width_pt"], 2.25)
        self.assertEqual(edge["dash"], "dashdot")
        self.assertEqual(edge["density"], 1.25)

        dialog.canvas_color = "#0B1220"
        dialog.canvas_gradient_check.setChecked(True)
        dialog.canvas_gradient_color = "#445566"
        dialog.canvas_span.setValue(80)
        dialog.canvas_position.setValue(45)
        dialog.canvas_angle.setValue(90)
        dialog.apply()
        canvas = window.doc.meta["canvas_background"]
        self.assertEqual(canvas["color"], "#0B1220")
        self.assertTrue(canvas["gradient"])
        self.assertEqual(canvas["gradient_color"], "#445566")
        self.assertEqual(canvas["gradient_span"], 80.0)
        self.assertEqual(canvas["gradient_angle"], 90.0)

    def test_rename_dialog_can_set_node_font(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        payload = {
            "title": "重命名后的主题",
            "font_family": "Arial",
            "font_size": 24,
            "text_color": "#FF0000",
        }
        with patch("allthemindmap.text_gui.TextFormatDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = gui_module.QDialog.DialogCode.Accepted
            dialog_cls.return_value.values.return_value = payload
            window.rename_node(node)
        self.assertEqual(node.title, "重命名后的主题")
        self.assertEqual(node.font_family, "Arial")
        self.assertEqual(node.font_size, 24)
        self.assertEqual(node.text_color, "#FF0000")
        window.modified = False
        window.close()

    def test_node_and_background_context_menus(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        with patch.object(gui_module.plugin_manager, "editor_shape_editing",
                          return_value=True):
            menu = window.build_node_context_menu(node)
        text = [action.text() for action in menu.actions()]
        self.assertIn("添加子节点", text)
        self.assertIn("文字格式…", text)
        self.assertIn("图形格式…", text)
        self.assertIn("图形颜色", text)
        tree_menu = [action.text() for action in window.build_tree_context_menu(node).actions()]
        self.assertIn("添加子节点", tree_menu)
        background = [action.text() for action in window.build_background_context_menu().actions()]
        self.assertIn("背景颜色设置…", background)
        self.assertIn("打开…", background)
        window.modified = False
        window.close()

    def test_add_child_topic_defaults_to_theme_name(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        before = len(node.children)
        window.select_node(node)
        window.add_child_topic()
        self.assertEqual(len(node.children), before + 1)
        self.assertEqual(node.children[-1].title, "主题")
        window.modified = False
        window.close()

    def test_new_child_dialog_cancel_removes_node(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        before = len(node.children)
        window.select_node(node)
        with patch.object(gui_module.plugin_manager, "editor_shape_editing",
                          return_value=True), \
             patch("allthemindmap.editor_gui.ShapeDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = gui_module.QDialog.DialogCode.Rejected
            window.add_child_topic_dialog()
        self.assertEqual(len(node.children), before)
        window.modified = False
        window.close()

    def test_ctrl_multi_select_nodes(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        nodes = list(window.doc.root.walk())
        window.select_node(nodes[0])
        window.select_node(nodes[1], additive=True)
        self.assertEqual(len(window.selected_ids), 2)
        self.assertEqual(len(window._current_tab().highlights), 2)
        self.assertEqual(len(window.selected_nodes()), 2)
        window.select_node(nodes[1], additive=True)
        self.assertEqual(window.selected_ids, {nodes[0].id})
        window.clear_selection()
        self.assertEqual(window.selected_ids, set())
        self.assertEqual(window._current_tab().highlights, [])
        window.modified = False
        window.close()

    def test_font_selector_updates_document(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        combo = window.font_combo
        self.assertGreaterEqual(combo.count(), 1)
        self.assertEqual(window.doc.meta.get("font_family"), fonts.bundled_family())
        families = [combo.itemData(i) for i in range(combo.count())
                    if combo.itemData(i) not in ("", "__builtin__")]
        if not families:
            combo.addItem("测试字体", "TestFont")
            families = ["TestFont"]
        combo.setCurrentIndex(combo.findData(families[0]))
        self.assertEqual(window.doc.meta.get("font_family"), families[0])
        combo.setCurrentIndex(combo.findData(""))
        self.assertNotIn("font_family", window.doc.meta)
        window.modified = False
        window.close()

    def test_new_document_defaults_to_opml(self) -> None:
        window = MainWindow()
        self.assertEqual(window.tabs.count(), 0)
        self.assertFalse(window.empty_hint.isHidden())
        window.new_document()
        self.assertEqual(window.tabs.count(), 1)
        self.assertIsNotNone(window.doc)
        self.assertEqual(window.doc.root.title, "中心主题")
        self.assertEqual(window._current_tab().default_format, "opml")
        self.assertEqual(window.tabs.tabText(0), "* 未命名")
        self.assertNotIn("*", window.windowTitle())

        editing.add_child(window.doc, window.doc.root, "子主题")
        window.modified = True
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "新建导图.opml"
            with patch.object(gui_module.QFileDialog, "getSaveFileName",
                              return_value=(str(target), "")):
                window.action_save()
            self.assertTrue(target.exists())
            self.assertEqual(window.current_path, str(target))
            self.assertFalse(window.modified)
            self.assertIn("<opml", target.read_text(encoding="utf-8"))

        # 已有一个已保存文档时，再新建应创建新选项卡
        window.new_document()
        self.assertEqual(window.tabs.count(), 2)
        window.modified = False
        window.close()

    def test_multiple_files_open_in_separate_tabs(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        first = window._current_tab()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.md"))
        second = window._current_tab()
        self.assertIsNot(first, second)
        self.assertEqual(window.tabs.count(), 2)
        self.assertEqual(window.doc, second.doc)
        self.assertEqual(window.tabs.tabText(0), "sample.opml")
        self.assertEqual(window.tabs.tabText(1), "sample.md")

        window.tabs.setCurrentIndex(0)
        self.assertIs(window.doc, first.doc)
        self.assertIs(window.view, first.view)
        self.assertIs(window.tree, first.tree)
        window._push_undo()
        editing.add_child(window.doc, window.doc.root, "新标签页测试")
        window.modified = True
        self.assertTrue(window.tabs.tabText(0).startswith("*"))
        self.assertNotIn("*", window.windowTitle())

        window.tabs.setCurrentIndex(1)
        self.assertTrue(first.modified)
        window.tabs.setCurrentIndex(0)
        self.assertTrue(window.modified)
        window.undo()
        first.modified = False
        window._update_tab_title(first)

        # 重复打开同一文件应聚焦原标签，而不是新建
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        self.assertEqual(window.tabs.count(), 2)
        self.assertIs(window._current_tab(), first)

        self.assertTrue(window.close_tab(1))
        self.assertEqual(window.tabs.count(), 1)
        self.assertTrue(window.close_tab(0))
        self.assertEqual(window.tabs.count(), 0)
        self.assertIsNone(window.doc)
        window.new_document()
        self.assertEqual(window.tabs.count(), 1)
        window.modified = False
        window.close()

    def test_plugin_dialogs_are_resizable_and_scrollable(self) -> None:
        manager = PluginManager()
        manager.load_directory(str(ROOT / "examples" / "phylo_itol"))
        plugin = manager.phylo[0]
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        dialog = PhyloDialog(window, plugin)
        self.assertFalse(dialog.tree_mode)
        self.assertFalse(dialog.scroll.isEnabled())
        self.assertFalse(dialog.disable_buttons[0].isEnabled())
        self.assertLessEqual(dialog.height(), 620)
        self.assertLessEqual(dialog.minimumWidth(), 420)
        self.assertLessEqual(dialog.minimumHeight(), 320)
        dialog.resize(420, 320)
        dialog.show()
        QTest.qWait(30)
        self.assertGreater(dialog.scroll.verticalScrollBar().maximum(), 0)
        self.assertEqual(dialog.scroll.horizontalScrollBarPolicy(),
                         Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.assertTrue(dialog.action_bar.isVisible())
        self.assertTrue(dialog.mode_warning.isVisible())
        self.assertTrue(dialog.close_button.isEnabled())

        shape = ShapeDialog(window, window.doc.root.children[0])
        shape.resize(420, 320)
        shape.show()
        QTest.qWait(30)
        self.assertGreater(shape.scroll.verticalScrollBar().maximum(), 0)
        self.assertTrue(shape.buttons.isVisible())
        self.assertLessEqual(shape.minimumWidth(), 420)
        shape.close()
        dialog.close()
        window.modified = False
        window.close()

    def test_shift_enter_inserts_newline_token(self) -> None:
        from allthemindmap.text_gui import NewlineTextEdit

        edit = NewlineTextEdit()
        QTest.keyClick(edit, Qt.Key.Key_Return)
        self.assertEqual(edit.text(), "")
        QTest.keyClick(edit, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(edit.text(), "\\n")

    def test_edge_routing_toggle(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        window.set_edge_routing("orthogonal")
        self.assertEqual(window.doc.meta.get("edge_routing"), "orthogonal")
        self.assertIn(" L ", window.layout_result.edges[0].path)
        window.set_edge_routing("bezier")
        self.assertIn(" C ", window.layout_result.edges[0].path)
        window.modified = False
        window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

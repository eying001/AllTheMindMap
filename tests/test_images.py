"""图片节点：识别、布局、SVG/位图导出、XMind 资源包与文本降级。"""
from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from allthemindmap import images, svg_render
from allthemindmap.model import MapDocument, MindNode
from allthemindmap.gui import MainWindow
from allthemindmap.plugins import plugin_manager
from allthemindmap.plugins.manager import PluginManager
from allthemindmap.registry import read_document, write_document

ROOT = Path(__file__).resolve().parents[1]


def _png(path: Path, width: int = 80, height: int = 60) -> Path:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#E4572E"))
    if not image.save(str(path), "PNG"):
        raise RuntimeError("could not create test PNG")
    return path


class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = _png(self.root / "source.png")
        self.image = images.read_image_file(self.source)
        self.node = MindNode(title="图片主题", image=self.image)
        self.doc = MapDocument(root=MindNode(title="根主题", children=[self.node]),
                               title="图片测试")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_read_png_dimensions(self) -> None:
        self.assertEqual(self.image["mime"], "image/png")
        self.assertEqual((self.image["width"], self.image["height"]), (80, 60))
        self.assertTrue(self.image["data"])

    def test_layout_reserves_space_for_image(self) -> None:
        result = svg_render.render_svg(self.doc)[1]
        laid = result.by_id[self.node.id]
        self.assertAlmostEqual(laid.image_w, 80.0)
        self.assertAlmostEqual(laid.image_h, 60.0)
        self.assertGreater(laid.h, laid.text_h + 60)

    def test_svg_contains_data_uri_image(self) -> None:
        svg, _ = svg_render.render_svg(self.doc)
        self.assertIn("<image", svg)
        self.assertIn("data:image/png;base64,", svg)
        self.assertIn('class="mm-image"', svg)

    def test_svg_metadata_roundtrip_keeps_image(self) -> None:
        svg, _ = svg_render.render_svg(self.doc)
        path = self.root / "map.svg"
        path.write_text(svg, encoding="utf-8")
        back = read_document(str(path))
        child = back.root.children[0]
        self.assertEqual(child.image.get("mime"), "image/png")
        self.assertEqual(child.image.get("width"), 80)

    def test_xmind_embeds_resource_and_reads_back(self) -> None:
        path = self.root / "map.xmind"
        write_document(self.doc, str(path), "xmind")
        with zipfile.ZipFile(path) as zf:
            resources = [n for n in zf.namelist() if n.startswith("resources/")]
            self.assertTrue(resources)
            self.assertIn(b"image", zf.read("content.json"))
        back = read_document(str(path))
        self.assertEqual(back.root.children[0].image.get("mime"), "image/png")
        self.assertEqual(images.to_bytes(back.root.children[0].image), self.source.read_bytes())

    def test_text_only_formats_drop_image(self) -> None:
        for fmt in ("opml", "mm"):
            path = self.root / f"map.{fmt}"
            write_document(self.doc, str(path), fmt)
            back = read_document(str(path))
            self.assertFalse(back.root.children[0].image, fmt)

    def test_png_and_jpeg_export(self) -> None:
        png = self.root / "out.png"
        jpg = self.root / "out.jpg"
        write_document(self.doc, str(png), "png")
        write_document(self.doc, str(jpg), "jpg")
        self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(jpg.read_bytes()[:2], b"\xff\xd8")
        self.assertGreater(png.stat().st_size, 1000)
        self.assertGreater(jpg.stat().st_size, 1000)

    def test_gui_insert_and_remove_image(self) -> None:
        window = MainWindow()
        window.open_file(str(ROOT / "tests" / "samples" / "sample.opml"))
        node = window.doc.root.children[0]
        window.selected_id = node.id
        window.selected_ids = {node.id}
        with patch.object(plugin_manager, "image_enabled", return_value=True), \
             patch.object(plugin_manager, "image_label", return_value="插入图片…"):
            menu = window.build_node_context_menu(node)
            self.assertIn("插入图片…", [a.text() for a in menu.actions()])
        with patch.object(plugin_manager, "image_enabled", return_value=True), \
             patch.object(plugin_manager, "image_extensions",
                          return_value=["png", "svg"]), \
             patch.object(plugin_manager, "image_label", return_value="插入图片…"), \
             patch.object(plugin_manager, "image_limits", return_value=(240.0, 200.0)), \
             patch("allthemindmap.gui.QFileDialog.getOpenFileName",
                   return_value=(str(self.source), "")), \
             patch("allthemindmap.image_gui.ImageDialog") as dialog_cls:
            dialog_cls.return_value.exec.return_value = 1  # Accepted
            dialog_cls.return_value.values.return_value = {
                **self.image, "display_width": 60, "display_height": 45,
            }
            window.insert_image(node)
        self.assertEqual(node.image.get("mime"), "image/png")
        self.assertEqual(node.image.get("display_width"), 60)
        window.modified = False
        window.close()

    def test_pdf_export_contains_image(self) -> None:
        svg, _ = svg_render.render_svg(self.doc)
        path = self.root / "out.pdf"
        svg_render.export_pdf(svg, str(path))
        self.assertEqual(path.read_bytes()[:4], b"%PDF")
        self.assertGreater(path.stat().st_size, 1000)

    def test_image_plugin_capability(self) -> None:
        manager = PluginManager()
        manager.load_directory(ROOT / "examples" / "plugins")
        self.assertTrue(manager.image_enabled())
        self.assertIn("svg", manager.image_extensions())
        self.assertEqual(len(manager.active_images()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

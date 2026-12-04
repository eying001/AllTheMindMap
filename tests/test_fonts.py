"""内置字体与文档字体选择回归测试。"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication  # noqa: E402
from mindmap_studio import fonts  # noqa: E402
from mindmap_studio.model import MapDocument, MindNode  # noqa: E402
from mindmap_studio.svg_render import render_svg  # noqa: E402


class FontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_bundled_font_exists_and_is_default(self) -> None:
        self.assertTrue(fonts.font_path().is_file())
        self.assertIn("Source Han Sans CN", fonts.css_family())
        doc = MapDocument(root=MindNode(title="字体"))
        svg, _ = render_svg(doc)
        self.assertIn("Source Han Sans CN", svg)

    def test_document_font_overrides_default(self) -> None:
        families = fonts.available_families()
        custom = next((name for name in families
                       if name != fonts.bundled_family()), "")
        if not custom:
            self.skipTest("当前环境没有第二款可用字体")
        doc = MapDocument(root=MindNode(title="字体"))
        doc.meta["font_family"] = custom
        svg, _ = render_svg(doc)
        self.assertIn(fonts.css_family(custom), svg)
        self.assertNotIn("Source Han Sans CN", svg)

    def test_missing_document_font_falls_back_to_bundled(self) -> None:
        doc = MapDocument(root=MindNode(title="字体"))
        doc.meta["font_family"] = "Definitely Missing Font XYZ"
        svg, _ = render_svg(doc)
        self.assertIn("Source Han Sans CN", svg)

    def test_per_node_font_and_size(self) -> None:
        family = next((name for name in fonts.available_families()
                       if name != fonts.bundled_family()), "Arial")
        node = MindNode(title="节点字体", font_family=family, font_size=28)
        doc = MapDocument(root=node)
        svg, result = render_svg(doc)
        self.assertIn(f'font-family="{fonts.css_family(family)}"', svg)
        self.assertIn('font-size="28"', svg)
        self.assertEqual(result.nodes[0].font_size, 28)

    def test_font_family_roundtrips_in_svg(self) -> None:
        import tempfile

        from mindmap_studio.registry import read_document

        doc = MapDocument(root=MindNode(title="字体"))
        doc.meta["font_family"] = "Arial"
        svg, _ = render_svg(doc)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "font.svg"
            target.write_text(svg, encoding="utf-8")
            back = read_document(str(target))
        self.assertEqual(back.meta.get("font_family"), "Arial")


if __name__ == "__main__":
    unittest.main(verbosity=2)

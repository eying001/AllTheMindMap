"""iTOL 风格进化树插件（API v3）回归测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from allthemindmap import registry, svg_render  # noqa: E402
from allthemindmap.plugins import PluginManager  # noqa: E402
from allthemindmap.plugins.api import API_VERSION  # noqa: E402
from allthemindmap.plugins.phylo import parse_newick  # noqa: E402
from allthemindmap.plugins.phylo_itol import (  # noqa: E402
    load_datasets, parse_itol_datasets,
)

PLUGIN_DIR = ROOT / "examples" / "phylo_itol"
TREE = PLUGIN_DIR / "example_tree.nwk"


class ItolPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.manager = PluginManager()
        self.manager.load_directory(PLUGIN_DIR)
        self.assertEqual(self.manager.errors, [])
        self.assertEqual(len(self.manager.phylo), 1)
        self.plugin = self.manager.phylo[0]
        self.assertEqual(self.plugin.api_version, 3)
        self.assertEqual(self.plugin.engine, "itol")

    def _render(self, layout: str = "rectangular"):
        self.plugin.layout_config["layout"] = layout
        self.plugin.layout = layout
        with patch.object(registry, "plugin_manager", self.manager):
            doc = registry.read_document(str(TREE))
        with patch.object(svg_render, "plugin_manager", self.manager):
            svg, result = svg_render.render_svg(doc)
        ET.fromstring(svg)
        return doc, svg, result

    def test_plugin_loads_as_api3(self) -> None:
        self.assertEqual(API_VERSION, 3)
        self.assertEqual(self.manager.phylo_config().get("engine"), "itol")
        snapshot = self.manager.snapshot()[0]
        self.assertIn(snapshot["kind"], {"工作流", "JS 沙箱"})

    def test_dataset_file_parses_all_types(self) -> None:
        text = (PLUGIN_DIR / "example_tree.annotations.txt").read_text(encoding="utf-8-sig")
        datasets = parse_itol_datasets(text)
        self.assertEqual([d["type"] for d in datasets],
                         ["colorstrip", "heatmap", "simplebar", "symbols", "text", "binary"])
        self.assertEqual(len(datasets[0]["values"]), 7)
        self.assertEqual(datasets[1]["fields"], ["Root", "Stem", "Leaf"])
        doc = parse_newick(str(TREE))
        loaded = load_datasets(doc, self.manager.phylo_config())
        self.assertEqual(len(loaded), 6)

    def test_rectangular_layout_and_branch_styles(self) -> None:
        doc, svg, result = self._render("rectangular")
        self.assertEqual(result.extra.get("engine"), "itol")
        self.assertEqual(result.extra.get("layout"), "rectangular")
        self.assertEqual(len([n for n in result.nodes if n.meta.get("is_leaf")]), 5)
        leaves = [n for n in result.nodes if n.meta.get("is_leaf")]
        self.assertEqual([n.meta["leaf_index"] for n in leaves], [0, 1, 2, 3, 4])
        edge = next(e for e in result.edges if e.child_id == doc.find("A").id)
        self.assertIn(" L ", edge.path)
        self.assertEqual((edge.style.color or "").upper(), "#DC2626")
        self.assertIn('<circle', svg)
        self.assertIn('id="mm-dataset-0"', svg)
        self.assertIn('id="mm-legend"', svg)
        self.assertIn('id="mm-scalebar"', svg)

    def test_circular_layout_renders_arcs_and_rings(self) -> None:
        _, svg, result = self._render("circular")
        self.assertEqual(result.extra.get("layout"), "circular")
        self.assertTrue(any(" A " in edge.path for edge in result.edges))
        self.assertIn("mm-dataset-5", svg)
        self.assertGreater(result.width, 500)
        self.assertGreater(result.height, 500)

    def test_cladogram_mode_uses_equal_depths(self) -> None:
        self.plugin.layout_config["branch_mode"] = "cladogram"
        _, _, result = self._render("rectangular")
        leaves = {n.node.title: n for n in result.nodes if n.meta.get("is_leaf")}
        self.assertAlmostEqual(leaves["A"].x, leaves["B"].x, places=2)
        self.assertAlmostEqual(leaves["A"].x, leaves["D"].x, places=2)
        self.assertNotAlmostEqual(leaves["A"].x, leaves["G"].x, places=1)

    def test_highlights_and_labels_in_svg(self) -> None:
        _, svg, _ = self._render("rectangular")
        self.assertIn("FEE2E2", svg)   # C 进化枝高亮
        self.assertIn("E0F2FE", svg)   # F 进化枝高亮
        self.assertIn(">A<", svg)
        self.assertIn("substitutions/site", svg)

    def test_datasets_survive_svg_roundtrip(self) -> None:
        _, svg, _ = self._render("rectangular")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "tree.svg"
            target.write_text(svg, encoding="utf-8")
            with patch.object(registry, "plugin_manager", self.manager):
                back = registry.read_document(str(target))
            with patch.object(svg_render, "plugin_manager", self.manager):
                again, _ = svg_render.render_svg(back)
        self.assertEqual(again.count('id="mm-dataset'), 6)
        self.assertEqual(len(back.meta.get("phylo_datasets") or []), 6)

    def test_nhx_annotations_and_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nhx.nwk"
            path.write_text("((A[&&NHX:S=human:B=0.98]:0.1,B:0.2)X[&&NHX:B=0.91]:0.3,C:0.4)Root;",
                            encoding="utf-8")
            doc = parse_newick(str(path))
        self.assertEqual(doc.find("A").annotations.get("support"), "0.98")
        self.assertEqual(doc.find("A").annotations.get("s"), "human")
        self.assertEqual(doc.find("X").annotations.get("support"), "0.91")


if __name__ == "__main__":
    unittest.main(verbosity=2)

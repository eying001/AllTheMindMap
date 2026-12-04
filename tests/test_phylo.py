"""进化树插件（API v2）回归：Newick 解析、布局、注释、图例与 PDF 导出。"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mindmap_studio import registry, svg_render  # noqa: E402
from mindmap_studio.model import MapDocument, MindNode  # noqa: E402
from mindmap_studio.plugins import PluginManager  # noqa: E402
from mindmap_studio.plugins.api import API_VERSION  # noqa: E402
from mindmap_studio.plugins.json_plugins import build_json_plugin  # noqa: E402
from mindmap_studio.plugins.phylo import (  # noqa: E402
    diagnose, heat_color, parse_newick, phylo_layout,
)

PHYLO_DIR = ROOT / "examples" / "phylo"


class PhyloTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = PluginManager()
        self.manager.load_directory(PHYLO_DIR)
        self.assertEqual(self.manager.errors, [])
        self.assertEqual(len(self.manager.phylo), 1)
        self.plugin = self.manager.phylo[0]

    def test_plugin_is_format_theme_and_phylo(self) -> None:
        self.assertIn("nwk", self.manager.formats)
        self.assertIn(self.plugin, self.manager.themes)
        self.assertEqual(self.plugin.api_version, 2)

    def test_newick_parse_and_annotations(self) -> None:
        doc = parse_newick(str(PHYLO_DIR / "example_tree.nwk"))
        self.assertEqual(doc.node_count, 8)
        self.assertEqual(doc.root.title, "Root")
        labels = [n.title for n in doc.root.walk()]
        self.assertIn("A", labels)
        self.assertIn("G", labels)
        leaf_a = doc.find("A")
        self.assertIsNotNone(leaf_a)
        self.assertEqual(leaf_a.branch_length, 0.12)  # type: ignore[union-attr]
        self.assertEqual(leaf_a.annotations["group"], "甲")  # type: ignore[union-attr]
        self.assertEqual(leaf_a.annotations["symbol"], "★")  # type: ignore[union-attr]
        self.assertTrue(doc.meta["phylo"])

    def test_registry_reads_nwk(self) -> None:
        with patch.object(registry, "plugin_manager", self.manager):
            self.assertIn("nwk", registry.READABLE)
            doc = registry.read_document(str(PHYLO_DIR / "example_tree.nwk"))
            self.assertEqual(doc.source_format, "nwk")
            self.assertEqual(doc.node_count, 8)

    def test_radial_svg_annotations_and_legend(self) -> None:
        with patch.object(svg_render, "plugin_manager", self.manager):
            doc = parse_newick(str(PHYLO_DIR / "example_tree.nwk"))
            svg, result = svg_render.render_svg(doc)
            self.assertEqual(result.extra.get("render"), "phylo")
            self.assertEqual(len(result.nodes), 8)
            self.assertEqual(len(result.edges), 7)
            self.assertIn("mm-legend", svg)
            self.assertIn("phylo_stripe", svg)
            self.assertIn("★", svg)
            self.assertIn("#C53030", svg)  # 热力图高值颜色

    def test_branch_length_is_cumulative_radius(self) -> None:
        """支长是「到父节点」的长度，子节点必须比父节点离圆心更远。"""
        doc = parse_newick(str(PHYLO_DIR / "example_tree.nwk"))
        result = phylo_layout(doc.root, self.manager.phylo_config())
        center_x, center_y = result.extra["center"]
        radii = {
            item.node.id: math.hypot(item.x - center_x, item.y - center_y)
            for item in result.nodes
        }
        for parent in doc.root.walk():
            for child in parent.children:
                with self.subTest(child=child.title):
                    self.assertGreater(radii[child.id], radii[parent.id])

    def test_fan_layout_and_pdf(self) -> None:
        with patch.object(svg_render, "plugin_manager", self.manager):
            doc = parse_newick(str(PHYLO_DIR / "example_tree.nwk"))
            self.plugin.layout_config["layout"] = "fan"
            self.plugin.layout_config["angle_start"] = -65
            self.plugin.layout_config["angle_end"] = 65
            svg, result = svg_render.render_svg(doc)
            self.assertEqual(result.extra["layout"], "fan")
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "tree.pdf"
                svg_render.export_pdf(svg, str(target), self.plugin.export)
                self.assertTrue(target.exists())
                self.assertGreater(target.stat().st_size, 1000)
            self.plugin.layout_config["layout"] = "radial"

    def test_diagnostics(self) -> None:
        doc = MapDocument(root=MindNode(title="根", children=[
            MindNode(title="重复"), MindNode(title="重复"),
        ]))
        messages = diagnose(doc)
        self.assertTrue(any("节点匹配失败风险" in m for m in messages))
        good = parse_newick(str(PHYLO_DIR / "example_tree.nwk"))
        self.assertTrue(any("未发现问题" in m for m in diagnose(good)))

    def test_api_v1_compatibility_and_heat_color(self) -> None:
        old = build_json_plugin({
            "api_version": 1, "type": "theme", "name": "旧主题",
            "rules": [{"when": {"depth": 0}, "style": {"fill": "#123456"}}],
        })
        self.assertEqual(old.api_version, 1)
        self.assertEqual(heat_color(0), "#2B6CB0")
        self.assertEqual(heat_color(1), "#C53030")
        self.assertEqual(json.loads(json.dumps({"api_version": API_VERSION}))["api_version"], API_VERSION)


if __name__ == "__main__":
    unittest.main(verbosity=2)

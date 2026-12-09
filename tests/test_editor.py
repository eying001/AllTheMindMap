"""节点形状、手动位置与连线方式回归测试。"""
from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from allthemindmap import shapes  # noqa: E402
from allthemindmap.model import MapDocument, MindNode  # noqa: E402
from allthemindmap.plugins.api import NodeStyle  # noqa: E402
from allthemindmap.registry import read_document  # noqa: E402
from allthemindmap.svg_render import render_svg  # noqa: E402


class ShapeGeometryTests(unittest.TestCase):
    def test_every_shape_produces_valid_svg(self) -> None:
        params = {
            "rect": {"width": 120, "height": 60},
            "round": {"width": 120, "height": 60, "radius": 18},
            "ellipse": {"width": 120, "height": 60},
            "diamond": {"width": 120, "height": 90},
            "triangle": {"width": 120, "height": 100, "direction": "up"},
            "hexagon": {"width": 120, "height": 100},
            "polygon": {"width": 120, "height": 100, "sides": 7},
            "star": {"width": 120, "height": 100, "star_points": 6, "inner_ratio": 0.45},
            "pen": {
                "width": 140, "height": 100, "smooth": True,
                "pen_points": [(0.5, 0.02), (0.95, 0.35), (0.8, 0.95), (0.2, 0.9), (0.05, 0.4)],
            },
            "none": {"width": 120, "height": 60},
            "line": {"width": 120, "height": 60},
            "image": {"width": 120, "height": 60},
        }
        for name in shapes.SHAPES:
            with self.subTest(shape=name):
                node = MindNode(title="测试", shape=name, shape_params=params[name])
                w, h = shapes.node_box(node, NodeStyle(), 100, 40)
                body = shapes.markup(name, shapes.resolve(node, NodeStyle()),
                                     10, 10, w, h, "#E8F1FF", "#2F5597")
                ET.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg">{body}</svg>')
                self.assertGreater(w, 0)
                self.assertGreater(h, 0)

    def test_explicit_size_and_diamond_side(self) -> None:
        node = MindNode(title="x", shape="rect", shape_params={"width": 240, "height": 90})
        self.assertEqual(shapes.node_box(node, None, 100, 40), (240.0, 90.0))
        diamond = MindNode(title="d", shape="diamond", shape_params={"side": 100})
        w, h = shapes.node_box(diamond, None, 100, 40)
        self.assertAlmostEqual(w, 100 * 2 ** 0.5, places=3)
        self.assertAlmostEqual(h, w, places=3)

    def test_star_and_polygon_vertex_counts(self) -> None:
        star = shapes.vertices("star", {"star_points": 7, "inner_ratio": 0.5}, 120, 120)
        self.assertEqual(len(star), 14)
        polygon = shapes.vertices("polygon", {"sides": 8}, 120, 120)
        self.assertEqual(len(polygon), 8)
        self.assertNotIn("C", shapes.path_d("star", {"star_points": 5, "inner_ratio": 0.5}, 120, 120))

    def test_pen_path_is_closed_and_smooth(self) -> None:
        points = [(0.5, 0.02), (0.95, 0.35), (0.8, 0.95), (0.2, 0.9), (0.05, 0.4)]
        smooth = shapes.pen_path(points, 160, 100, smooth=True)
        self.assertTrue(smooth.startswith("M "))
        self.assertIn(" C ", smooth)
        self.assertTrue(smooth.endswith("Z"))
        straight = shapes.pen_path(points, 160, 100, smooth=False)
        self.assertNotIn(" C ", straight)
        self.assertTrue(straight.endswith("Z"))

    def test_pen_aspect_keeps_drawing_proportions(self) -> None:
        square = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        fitted = shapes.pen_fit_points(square, 100, 200, 2.0)
        xs = [x for x, _ in fitted]
        ys = [y for _, y in fitted]
        self.assertAlmostEqual(max(xs) - min(xs), 100.0, places=2)
        self.assertAlmostEqual(max(ys) - min(ys), 50.0, places=2)
        self.assertAlmostEqual(min(ys), 75.0, places=2)

    def test_gradient_and_edge_style_in_svg(self) -> None:
        root = MindNode(title="根", shape_params={
            "gradient": True, "gradient_color": "#FFCC00",
            "gradient_span": 60, "gradient_position": 40, "gradient_angle": 135,
        })
        root.children.append(MindNode(title="子", fill="#FF0000"))
        doc = MapDocument(root=root)
        doc.meta["edge_style"] = {
            "color": "#334455", "width_pt": 2.25,
            "dash": "dot", "density": 1.5,
        }
        svg, _ = render_svg(doc)
        self.assertIn("linearGradient", svg)
        self.assertIn("url(#mm-grad-", svg)
        self.assertIn("#FFCC00", svg)
        self.assertIn('stroke="#334455"', svg)
        self.assertIn('stroke-width="3.00"', svg)
        self.assertIn('stroke-dasharray="1.50 4.50"', svg)

    def test_canvas_background_color_and_gradient(self) -> None:
        root = MindNode(title="根")
        root.children.append(MindNode(title="子"))
        doc = MapDocument(root=root)
        doc.meta["canvas_background"] = {"color": "#112233"}
        svg, _ = render_svg(doc)
        self.assertIn('fill="#112233"', svg)

        doc.meta["canvas_background"] = {
            "color": "#112233", "gradient": True,
            "gradient_color": "#FFCC00", "gradient_span": 80,
            "gradient_position": 50, "gradient_angle": 90,
        }
        gradient_svg, _ = render_svg(doc)
        self.assertIn('id="mm-grad-canvas"', gradient_svg)
        self.assertIn('fill="url(#mm-grad-canvas)"', gradient_svg)
        self.assertIn("#FFCC00", gradient_svg)

    def test_theme_style_parameters_are_merged(self) -> None:
        style = NodeStyle(shape="star", width=200, height=180, star_points=8,
                          inner_ratio=0.35, rotation=15)
        node = MindNode(title="x", shape_params={"star_points": 6})
        spec = shapes.resolve(node, style)
        self.assertEqual(spec["shape"], "star")
        self.assertEqual(spec["star_points"], 6)   # 节点设置优先
        self.assertEqual(spec["width"], 200)
        self.assertEqual(shapes.node_box(node, style, 100, 40), (200.0, 180.0))


class EditorLayoutTests(unittest.TestCase):
    def _doc(self) -> MapDocument:
        root = MindNode(title="根")
        child = MindNode(title="子节点", shape="star",
                         shape_params={"width": 150, "height": 120, "star_points": 6})
        root.children.append(child)
        return MapDocument(root=root, title="测试")

    def test_offset_moves_node_and_edges_follow(self) -> None:
        doc = self._doc()
        child = doc.root.children[0]
        svg, before = render_svg(doc)
        original_x = before.by_id[child.id].x
        child.offset_x = 80.0
        child.offset_y = -30.0
        doc.meta["edge_routing"] = "orthogonal"
        svg2, after = render_svg(doc)
        self.assertAlmostEqual(after.by_id[child.id].x, original_x + 80.0, delta=0.5)
        self.assertGreater(after.width, before.width)
        edge = next(e for e in after.edges if e.child_id == child.id)
        self.assertIn(" L ", edge.path)
        self.assertNotIn(" C ", edge.path)
        self.assertIn('data-child', svg2)

    def test_bezier_is_default_and_can_be_switched(self) -> None:
        doc = self._doc()
        svg, result = render_svg(doc)
        self.assertIn(" C ", result.edges[0].path)
        doc.meta["edge_routing"] = "orthogonal"
        _, result2 = render_svg(doc)
        self.assertIn(" L ", result2.edges[0].path)
        doc.meta["edge_routing"] = "bezier"
        _, result3 = render_svg(doc)
        self.assertIn(" C ", result3.edges[0].path)

    def test_svg_roundtrip_keeps_editor_data(self) -> None:
        doc = self._doc()
        child = doc.root.children[0]
        child.offset_x, child.offset_y = 42.0, -18.0
        child.shape = "pen"
        child.fill = "#123456"
        child.font_family = "Arial"
        child.font_size = 22
        child.text_color = "#FF0000"
        child.shape_params = {
            "width": 160, "height": 110, "smooth": True,
            "pen_points": [(0.5, 0.05), (0.9, 0.3), (0.75, 0.9), (0.15, 0.85)],
            "pen_aspect": 1.8, "gradient": True,
            "gradient_color": "#FFCC00", "gradient_span": 60,
            "gradient_position": 40, "gradient_angle": 135,
        }
        doc.meta["edge_routing"] = "orthogonal"
        doc.meta["edge_style"] = {
            "color": "#334455", "width_pt": 2.25, "dash": "dashdot",
            "density": 1.25,
        }
        doc.meta["canvas_background"] = {
            "color": "#0B1220", "gradient": True,
            "gradient_color": "#445566", "gradient_span": 80,
            "gradient_position": 45, "gradient_angle": 90,
        }
        svg, _ = render_svg(doc)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "editor.svg"
            target.write_text(svg, encoding="utf-8")
            back = read_document(str(target))
        restored = back.find(child.id)
        self.assertEqual(restored.offset_x, 42.0)
        self.assertEqual(restored.shape, "pen")
        self.assertEqual(len(restored.shape_params["pen_points"]), 4)
        self.assertEqual(restored.shape_params["pen_aspect"], 1.8)
        self.assertTrue(restored.shape_params["gradient"])
        self.assertEqual(restored.fill, "#123456")
        self.assertEqual(restored.font_family, "Arial")
        self.assertEqual(restored.font_size, 22)
        self.assertEqual(restored.text_color, "#FF0000")
        self.assertEqual(back.meta.get("edge_routing"), "orthogonal")
        self.assertEqual(back.meta["edge_style"]["dash"], "dashdot")
        self.assertEqual(back.meta["edge_style"]["width_pt"], 2.25)
        self.assertTrue(back.meta["canvas_background"]["gradient"])
        self.assertEqual(back.meta["canvas_background"]["gradient_color"], "#445566")
        again_svg, again = render_svg(back)
        self.assertIn(" L ", again.edges[0].path)
        self.assertIn("linearGradient", again_svg)
        self.assertIn('stroke-width="3.00"', again_svg)


if __name__ == "__main__":
    unittest.main(verbosity=2)

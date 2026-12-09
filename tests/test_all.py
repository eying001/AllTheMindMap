"""回归测试：样例生成、全格式读取、交叉转换、颜色往返、CLI。"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from allthemindmap import editing  # noqa: E402
from allthemindmap.layout import layout, wrap_text  # noqa: E402
from allthemindmap.registry import READABLE, WRITABLE, read_document, write_document  # noqa: E402
from allthemindmap.svg_render import render_svg  # noqa: E402
from tests.make_samples import OUT, sample_doc  # noqa: E402

EXPECTED_NODES = sample_doc().node_count


class ConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        OUT.mkdir(parents=True, exist_ok=True)
        write_document(sample_doc(), str(OUT / "sample.opml"), "opml")
        result = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "make_samples.py")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if result.returncode:
            raise RuntimeError(
                "make_samples.py failed\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )

    def test_read_every_format(self) -> None:
        for fmt in READABLE:
            path = OUT / f"sample.{fmt}"
            if not path.exists():
                continue
            with self.subTest(fmt=fmt):
                doc = read_document(str(path))
                self.assertEqual(doc.node_count, EXPECTED_NODES)
                self.assertEqual(doc.root.title, "产品发布计划")

    def test_legacy_xmind(self) -> None:
        doc = read_document(str(OUT / "sample_legacy.xmind"))
        self.assertEqual(doc.node_count, 3)

    def test_cross_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for src in READABLE:
                source = OUT / f"sample.{src}"
                if not source.exists():
                    continue
                doc = read_document(str(source))
                for dst in WRITABLE:
                    if dst not in READABLE:  # PDF 等只写格式不参与回读
                        continue
                    with self.subTest(src=src, dst=dst):
                        target = Path(tmp) / f"{src}_to_{dst}.{dst}"
                        write_document(doc, str(target), dst)
                        restored = read_document(str(target), dst)
                        self.assertEqual(restored.node_count, EXPECTED_NODES)

    def test_xmind_preserves_layout_and_node_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = sample_doc()
            doc.meta["layout_type"] = "fishbone"
            node = doc.root.children[0]
            node.shape = "line"
            node.shape_params = {"width": 180, "height": 44}
            node.offset_x = 18
            target = Path(tmp) / "preserve.xmind"
            write_document(doc, str(target), "xmind")
            restored = read_document(str(target), "xmind")
            self.assertEqual(restored.meta.get("layout_type"), "fishbone")
            again = restored.find(node.id)
            self.assertIsNotNone(again)
            self.assertEqual(again.shape, "line")
            self.assertEqual(again.shape_params.get("width"), 180)
            self.assertEqual(again.offset_x, 18)

    def test_experimental_mindmap_formats(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as tmp:
            payload = {"root": {"title": "中心", "children": [
                {"title": "分支一"}, {"title": "分支二", "children": [{"title": "叶子"}]}
            ]}}
            for ext in ("mmas", "emmx", "emmo", "mindnode", "gmind", "pos", "km"):
                target = Path(tmp) / f"sample.{ext}"
                target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                doc = read_document(str(target))
                self.assertEqual(doc.root.title, "中心")
                self.assertEqual(len(doc.root.children), 2)

    def test_opml_without_ids_and_long_text(self) -> None:
        """OPML 没有 id 属性时也必须保证每个主题唯一、全部绘制。"""
        doc = read_document(str(OUT / "sample.opml"))
        ids = [n.id for n in doc.root.walk()]
        self.assertEqual(len(ids), len(set(ids)))
        result = layout(doc.root)
        self.assertEqual(len(result.nodes), doc.node_count)
        text = "解析激活/失活门控、光适应、颜色调谐与离子选择性" * 3
        lines = wrap_text(text, max_units=16, max_lines=6)
        self.assertEqual(lines, [text])  # 没有显式换行时保持单行，不再自动折行
        self.assertTrue(lines[0].startswith(text[:20]))

    def test_explicit_newline_tokens(self) -> None:
        from allthemindmap.text_utils import expand_title_lines

        self.assertEqual(expand_title_lines("第一行\\n第二行"), ["第一行", "第二行"])
        self.assertEqual(expand_title_lines("显示 $\\n 字面量"), ["显示 \\n 字面量"])
        self.assertEqual(expand_title_lines("$x 保持原样"), ["$x 保持原样"])
        self.assertEqual(expand_title_lines("单行"), ["单行"])

    def test_editing_logic(self) -> None:
        doc = sample_doc()
        root = doc.root
        child = editing.add_child(doc, root, "新增分支")
        self.assertEqual(child.title, "新增分支")
        self.assertIs(editing.parent_of(doc, child), root)
        sibling = editing.add_sibling(doc, child, "同级分支")
        self.assertIsNotNone(sibling)
        self.assertEqual(root.children.index(sibling), root.children.index(child) + 1)
        editing.rename_node(doc, child, "改名成功")
        self.assertEqual(child.title, "改名成功")
        editing.set_note(doc, child, "备注内容")
        self.assertEqual(child.note, "备注内容")
        before = [c.title for c in root.children]
        self.assertTrue(editing.move_sibling(doc, child, -1))
        self.assertNotEqual([c.title for c in root.children], before)
        self.assertTrue(editing.delete_node(doc, child))
        self.assertFalse(editing.delete_node(doc, root))
        self.assertIsNone(editing.add_sibling(doc, root))

    def test_svg_color_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = read_document(str(OUT / "sample.xmind"))
            node = doc.root.children[0]
            node.fill, node.border = "#FF0000", "#00FF00"
            svg, _ = render_svg(doc)
            target = Path(tmp) / "colored.svg"
            target.write_text(svg, encoding="utf-8")
            restored = read_document(str(target))
            again = restored.find(node.id)
            self.assertIsNotNone(again)
            self.assertEqual(again.fill, "#FF0000")
            self.assertEqual(again.border, "#00FF00")

    def test_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(ROOT / "main.py"), "-i", str(OUT / "sample.opml"),
                 "-t", "svg,md", "--outdir", tmp],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            self.assertEqual(result.returncode, 0, (result.stdout or "") + (result.stderr or ""))
            self.assertTrue((Path(tmp) / "sample.svg").exists())
            self.assertTrue((Path(tmp) / "sample.md").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)

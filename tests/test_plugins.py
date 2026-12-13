"""JSON 插件回归：示例加载、格式读写、主题渲染、安装与错误隔离。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from allthemindmap import registry, svg_render  # noqa: E402
from allthemindmap.model import MapDocument, MindNode  # noqa: E402
from allthemindmap.plugins import PluginManager  # noqa: E402
from allthemindmap.plugins.api import API_VERSION  # noqa: E402
from allthemindmap.svg_render import render_svg  # noqa: E402

EXAMPLES = ROOT / "examples" / "plugins"


def sample_doc() -> MapDocument:
    root = MindNode(title="中心主题")
    root.children.append(MindNode(title="分支一"))
    root.children.append(MindNode(title="分支二"))
    return MapDocument(root=root, title="中心主题")


def make_atmmp(path: Path, name: str, contributes: dict, *,
               api: int = 3, version: str = "1.0.0") -> Path:
    manifest = {
        "schema": 1, "format": "atmmp", "id": "test." + name,
        "name": name, "version": version, "description": "test",
        "api": api, "main": "main.js",
    }
    main = (
        "function activate(api) {\n"
        "  api.contribute(" + json.dumps({"contributions": contributes}, ensure_ascii=False) + ");\n"
        "}\nfunction deactivate() {}\n"
    )
    import zipfile
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        zf.writestr("main.js", main)
    return path


class PluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.manager = PluginManager()
        self.manager.load_directory(EXAMPLES)

    def test_example_plugins_loaded(self) -> None:
        self.assertEqual(self.manager.errors, [])
        names = [p.name for p in self.manager.plugins]
        self.assertIn("CSV 大纲格式", names)
        self.assertIn("美学主题模板包", names)
        self.assertIn("csv", self.manager.formats)
        self.assertGreaterEqual(len(self.manager.themes), 1)
        aurora = next(t for t in self.manager.themes if "极光" in t.name)
        self.assertEqual(aurora.api_version, 3)

    def test_csv_format_roundtrip(self) -> None:
        spec = self.manager.formats["csv"]
        source = ROOT / "examples" / "sample_outline.csv"
        doc = spec.reader(str(source))  # type: ignore[misc]
        self.assertEqual(doc.node_count, 10)
        self.assertEqual(doc.root.title, "产品发布计划")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "roundtrip.csv"
            spec.writer(doc, str(target))  # type: ignore[misc]
            back = spec.reader(str(target))  # type: ignore[misc]
            self.assertEqual(back.node_count, doc.node_count)
            self.assertEqual([n.title for n in back.root.walk()],
                             [n.title for n in doc.root.walk()])

    def test_csv_auto_encoding_delimiter_and_header(self) -> None:
        spec = self.manager.formats["csv"]
        self.assertEqual(spec.api_version, 3)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            gbk = folder / "gbk.csv"
            gbk.write_bytes("depth;title\n0;根\n1;子\n".encode("gbk"))
            doc = spec.reader(str(gbk))  # type: ignore[misc]
            self.assertEqual(doc.node_count, 2)
            self.assertEqual([n.title for n in doc.root.walk()], ["根", "子"])

            headerless = folder / "headerless.csv"
            headerless.write_text("0,根\n1,子\n", encoding="utf-8")
            doc2 = spec.reader(str(headerless))  # type: ignore[misc]
            self.assertEqual(doc2.node_count, 2)

            sep_line = folder / "sep.csv"
            sep_line.write_text("sep=;\n层级;主题\n0;根\n1;子\n", encoding="utf-8")
            doc3 = spec.reader(str(sep_line))  # type: ignore[misc]
            self.assertEqual(doc3.node_count, 2)

    def test_csv_quoted_fields_and_sniff(self) -> None:
        spec = self.manager.formats["csv"]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "quoted.csv"
            source.write_text(
                'depth,title\n0,"根, 含逗号"\n1,"多行\n标题"\n', encoding="utf-8"
            )
            data = source.read_bytes()
            self.assertTrue(spec.sniff(str(source), data))  # type: ignore[misc]
            doc = spec.reader(str(source))  # type: ignore[misc]
            self.assertEqual(doc.node_count, 2)
            self.assertEqual(doc.root.title, "根, 含逗号")
            self.assertEqual(doc.root.children[0].title, "多行\n标题")

            other = Path(tmp) / "other.csv"
            other.write_text("name,value\nfoo,bar\n", encoding="utf-8")
            self.assertFalse(spec.sniff(str(other), other.read_bytes()))  # type: ignore[misc]

    def test_registry_exposes_plugin_format(self) -> None:
        with patch.object(registry, "plugin_manager", self.manager):
            self.assertIn("csv", registry.READABLE)
            self.assertIn("csv", registry.WRITABLE)
            self.assertIn("*.csv", registry.file_filter())
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "input.csv"
                source.write_text("depth,title\n0,根\n1,子\n", encoding="utf-8")
                doc = registry.read_document(str(source))
                self.assertEqual(doc.node_count, 2)
                self.assertEqual(doc.source_format, "csv")
                target = Path(tmp) / "output.opml"
                registry.write_document(doc, str(target), "opml")
                self.assertTrue(target.exists())

    def test_theme_changes_svg(self) -> None:
        with patch.object(svg_render, "plugin_manager", self.manager):
            self.manager.set_enabled("JS 主题示例", False)
            self.manager.set_enabled("美学主题模板包 · 连线文字", False)
            self.manager.set_enabled("美学主题模板包 · 极光深色", True)
            svg, result = render_svg(sample_doc())
            self.assertIn("#0F172A", svg)
            self.assertIn("mm-aurora-root", svg)
            self.assertIn("<ellipse", svg)
            self.assertIn('stroke-dasharray="4 3"', svg)
            self.assertEqual(result.background, "#0F172A")

            for theme in list(self.manager.themes):
                self.manager.set_enabled(theme.name, False)
            plain, result2 = render_svg(sample_doc())
            self.assertNotIn("mm-aurora-root", plain)
            self.assertEqual(result2.background, "#ffffff")

    def test_install_atmmp_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp_dir = Path(tmp)
            source = make_atmmp(
                temp_dir / "download.atmmp", "TSV 测试格式",
                {"formats": [{
                    "extensions": ["tsv"], "label": "TSV",
                    "read": {"kind": "csv", "delimiter": "\t", "header": False,
                             "depth_column": 0, "title_column": 1},
                }]},
            )
            target = temp_dir / "plugins" / "tsv.atmmp"
            manager = PluginManager()
            with patch.object(manager, "target_path", return_value=target):
                installed, plugin = manager.install(source)
            self.assertEqual(installed, target)
            self.assertTrue(target.exists())
            self.assertIn("tsv", manager.formats)
            self.assertEqual(plugin.name, "TSV 测试格式")
            with patch.object(manager, "target_path", return_value=target):
                with self.assertRaises(Exception):
                    manager.install(source)
                _, plugin2 = manager.install(source, overwrite=True)
            self.assertEqual(plugin2.name, "TSV 测试格式")

    def test_bad_atmmp_plugin_is_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "broken.atmmp"
            broken.write_bytes(b"not a zip")
            manager = PluginManager()
            manager.load_directory(tmp)
            self.assertEqual(manager.plugins, [])
            self.assertTrue(manager.errors)

    def test_api_version_is_checked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin = make_atmmp(
                Path(tmp) / "future.atmmp", "未来主题",
                {"themes": {"label": "未来"}}, api=API_VERSION + 1,
            )
            manager = PluginManager()
            manager.load_directory(tmp)
            self.assertEqual(manager.plugins, [])
            self.assertTrue(any("API" in error for error in manager.errors))

    def test_editor_plugin_capabilities(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            make_atmmp(
                Path(tmp) / "editor.atmmp", "节点编辑测试",
                {"editor": {
                    "node_drag": True, "shape_editor": True,
                    "edge_routing": "orthogonal",
                    "shapes": ["rect", "star", "pen"],
                }}, api=2,
            )
            manager = PluginManager()
            manager.load_directory(tmp)
            self.assertEqual(manager.errors, [])
            self.assertEqual(len(manager.active_editors()), 1)
            self.assertTrue(manager.editor_node_drag())
            self.assertTrue(manager.editor_shape_editing())
            self.assertEqual(manager.default_edge_routing(), "orthogonal")
            self.assertEqual(manager.editor_shapes(), ["rect", "star", "pen"])
            self.assertEqual(manager.snapshot()[0]["kind"], "JS 沙箱")

    def test_core_does_not_load_phylo_without_plugin(self) -> None:
        """未启用以进化树插件时，核心插件引擎不导入进化树实现模块。"""
        env = dict(os.environ)
        env.pop("ALLTHEMINDMAP_PLUGINS", None)
        script = (
            "import sys, allthemindmap.plugins.json_plugins;"
            "print(sorted(name for name in sys.modules "
            "if name.startswith('allthemindmap.plugins.phylo')))"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(ROOT), env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""AI 插件：JSON 树解析、API 请求构造、文件提取与工作台配置。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from allthemindmap import ai_client, images
from allthemindmap.ai_settings_gui import AISettingsDialog
from allthemindmap.plugins.manager import PluginManager

ROOT = Path(__file__).resolve().parents[1]


class AIClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_parse_tree_handles_code_fence_and_notes(self) -> None:
        text = "```json\n" + json.dumps({
            "title": "根", "children": [
                {"title": "分支", "note": "说明", "children": [{"title": "子"}]}
            ],
        }, ensure_ascii=False) + "\n```"
        root = ai_client.parse_tree(text)
        self.assertEqual(root.title, "根")
        self.assertEqual(root.children[0].note, "说明")
        self.assertEqual(root.children[0].children[0].title, "子")

    def test_parse_tree_accepts_list(self) -> None:
        root = ai_client.parse_tree('[{"title": "A"}, {"title": "B"}]')
        self.assertEqual([child.title for child in root.children], ["A", "B"])

    def test_call_text_builds_openai_request(self) -> None:
        captured = {}

        def fake(url, payload, key, timeout=120):
            captured.update(url=url, payload=payload, key=key)
            return {"choices": [{"message": {"content": "结果"}}]}

        with patch("allthemindmap.ai_client._request_json", side_effect=fake):
            result = ai_client.call_text(
                "https://api.example.com/v1", "model-x", "secret", "提示词"
            )
        self.assertEqual(result, "结果")
        self.assertEqual(captured["url"], "https://api.example.com/v1/chat/completions")
        self.assertEqual(captured["payload"]["model"], "model-x")
        self.assertEqual(captured["key"], "secret")

    def test_gemini_vision_embeds_image(self) -> None:
        picture = {
            "mime": "image/png",
            "data": "aGVsbG8=",
            "width": 10,
            "height": 10,
        }
        captured = {}

        def fake(url, payload, key, timeout=120):
            captured.update(url=url, payload=payload, key=key)
            return {"candidates": [{"content": {"parts": [{"text": "视觉结果"}]}}]}

        with patch("allthemindmap.ai_client._request_json", side_effect=fake):
            result = ai_client.call_vision(
                {"kind": "gemini", "url": "https://gemini.example/v1beta",
                 "model": "gemini-test"},
                "secret", "分析", [picture],
            )
        self.assertEqual(result, "视觉结果")
        self.assertIn("gemini-test:generateContent", captured["url"])
        self.assertIn("key=secret", captured["url"])
        parts = captured["payload"]["contents"][0]["parts"]
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/png")

    def test_prepare_svg_to_png(self) -> None:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="60" height="40">'
            '<rect width="60" height="40" fill="#2255aa"/></svg>'
        )
        image = images.from_bytes(svg.encode(), "vector.svg")
        prepared = ai_client.prepare_vision_image(image)
        self.assertEqual(prepared["mime"], "image/png")
        self.assertGreater(prepared["width"], 0)

    def test_file_summary_reads_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper.md"
            path.write_text("# 标题\n\n正文内容", encoding="utf-8")
            summary = ai_client.file_summary(path)
        self.assertEqual(summary["name"], "paper.md")
        self.assertIn("正文内容", summary["text"])

    def test_ai_workflow_and_settings(self) -> None:
        manager = PluginManager()
        manager.load_directory(ROOT / "examples" / "plugins")
        plugin = next(
            item for item in manager.active_workflows()
            if item.name.startswith("AI 思维导图助手")
        )
        self.assertTrue(plugin.commands)
        self.assertIn("image_to_map", plugin.commands)
        ai_config = plugin.contributions.get("ai") or {}
        self.assertEqual(len(ai_config.get("vision_providers", [])), 4)
        self.assertIn("image_to_map", ai_config.get("prompts", {}))
        dialog = AISettingsDialog(None, ai_config)
        self.assertEqual(dialog.vision_provider.count(), 4)
        self.assertIn("api.openai.com", dialog.text_url.text())
        dialog.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

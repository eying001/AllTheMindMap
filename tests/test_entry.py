"""程序入口参数路由：文件路径进 GUI，选项参数进 CLI。"""
from __future__ import annotations

import sys
import unittest
from unittest.mock import patch

import main as entry


class EntryPointTests(unittest.TestCase):
    def test_file_path_opens_gui(self) -> None:
        with patch.object(sys, "argv", ["main.py", "a.opml"]), \
             patch("mindmap_studio.gui.run_gui", return_value=0) as run_gui:
            self.assertEqual(entry.main(), 0)
            run_gui.assert_called_once_with(
                argv=["main.py"], files=["a.opml"]
            )

    def test_multiple_files_open_gui_tabs(self) -> None:
        with patch.object(sys, "argv", ["main.py", "a.opml", "b.mm"]), \
             patch("mindmap_studio.gui.run_gui", return_value=0) as run_gui:
            self.assertEqual(entry.main(), 0)
            run_gui.assert_called_once_with(
                argv=["main.py"], files=["a.opml", "b.mm"]
            )

    def test_cli_flag_goes_to_cli(self) -> None:
        with patch.object(sys, "argv", ["main.py", "-i", "a.opml"]), \
             patch("mindmap_studio.cli.main", return_value=7) as cli_main, \
             patch("mindmap_studio.gui.run_gui") as run_gui:
            self.assertEqual(entry.main(), 7)
            cli_main.assert_called_once_with(["-i", "a.opml"])
            run_gui.assert_not_called()

    def test_no_args_opens_empty_gui(self) -> None:
        with patch.object(sys, "argv", ["main.py"]), \
             patch("mindmap_studio.gui.run_gui", return_value=0) as run_gui:
            self.assertEqual(entry.main(), 0)
            run_gui.assert_called_once_with()


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""程序入口：带 CLI 参数运行命令行；带文件路径则打开图形界面并加载文件。"""
from __future__ import annotations

import sys


def _looks_like_cli(args: list[str]) -> bool:
    """只要出现选项参数就交给 CLI；纯文件路径交给 GUI。"""
    return any(arg.startswith("-") for arg in args)


def main() -> int:
    args = sys.argv[1:]
    if args and _looks_like_cli(args):
        from mindmap_studio.cli import main as cli_main
        return cli_main(args)
    if args:
        # Windows“打开方式”会以 MindMapStudio.exe "文件路径" 启动
        from mindmap_studio.gui import run_gui
        return run_gui(argv=[sys.argv[0]], files=args)
    from mindmap_studio.gui import run_gui
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())

"""程序入口：带参数运行 CLI，直接运行则打开图形界面。"""
from __future__ import annotations

import sys


def main() -> int:
    args = sys.argv[1:]
    if args:
        from mindmap_studio.cli import main as cli_main
        return cli_main(args)
    from mindmap_studio.gui import run_gui
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())

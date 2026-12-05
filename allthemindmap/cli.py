"""命令行批量转换：带参数运行程序时自动进入 CLI 模式。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .registry import READABLE, WRITABLE, read_document, write_document
from .svg_render import render_svg

# GitHub Actions / 非 UTF-8 Windows 控制台也能安全输出中文
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def say(message: str) -> None:
    print(message)


def _apply_style(doc, rules: list[str], attr: str) -> None:
    for rule in rules:
        if "=" not in rule:
            raise ValueError(f"{attr} 参数格式应为 节点ID或标题=颜色，例如: 市场调研=#FFE0E0")
        target, color = rule.rsplit("=", 1)
        node = doc.find(target.strip())
        if node is None:
            raise ValueError(f"未找到节点: {target}")
        setattr(node, attr, color.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="AllTheMindMap",
        description="多格式思维导图互转与 SVG 矢量导出工具",
    )
    parser.add_argument("-i", "--input", action="append", default=[], help="输入思维导图文件（可重复）")
    parser.add_argument("-o", "--output", action="append", default=[], help="输出文件（可重复，与输入一一对应）")
    parser.add_argument("-t", "--to", help="目标格式，逗号分隔：svg,pdf,png,jpg,opml,xmind,mm,xmmap,mmap,mmat,xmmat,twdx,md")
    parser.add_argument("--outdir", help="多格式导出时的输出目录")
    parser.add_argument("--font", help="设置整张导图的字体族，例如 Source Han Sans CN 或 Arial")
    parser.add_argument("--fill", action="append", default=[], help="设置节点填充色：节点ID或标题=#RRGGBB")
    parser.add_argument("--border", action="append", default=[], help="设置节点边框色：节点ID或标题=#RRGGBB")
    parser.add_argument("--list-formats", action="store_true", help="列出支持的格式")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_formats:
        say("可读取: " + ", ".join(READABLE))
        say("可导出: " + ", ".join(WRITABLE))
        return 0
    if not args.input:
        say("请提供 -i/--input 参数，或使用 --list-formats 查看支持的格式。")
        return 1
    try:
        for index, source in enumerate(args.input):
            doc = read_document(source)
            if args.font:
                doc.meta["font_family"] = str(args.font)
            _apply_style(doc, args.fill, "fill")
            _apply_style(doc, args.border, "border")
            base = Path(source).stem
            outdir = Path(args.outdir) if args.outdir else Path(source).parent
            outputs: list[Path] = []
            if args.to:
                for fmt in [f.strip() for f in args.to.split(",") if f.strip()]:
                    outputs.append(outdir / f"{base}.{fmt}")
            elif index < len(args.output):
                outputs.append(Path(args.output[index]))
            else:
                outputs.append(outdir / f"{base}.svg")
            for target in outputs:
                target.parent.mkdir(parents=True, exist_ok=True)
                fmt = target.suffix.lstrip(".").lower()
                if fmt == "svg":
                    svg, _ = render_svg(doc)
                    target.write_text(svg, encoding="utf-8")
                else:
                    write_document(doc, str(target), fmt)
                say(f"已导出: {target}  (节点数 {doc.node_count})")
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI 需要给出友好错误
        say(f"错误: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

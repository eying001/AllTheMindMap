"""生成覆盖所有支持格式的测试样例。"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from allthemindmap.model import MindNode, MapDocument  # noqa: E402
from allthemindmap.registry import WRITABLE, write_document  # noqa: E402

# GitHub Actions 的 Windows 控制台可能不是 UTF-8，避免打印中文时 UnicodeEncodeError
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = ROOT / "tests" / "samples"


def sample_doc() -> MapDocument:
    root = MindNode(title="产品发布计划")
    for i, branch in enumerate([
        ("市场调研", ["竞品分析", "用户访谈", "问卷设计"]),
        ("产品设计", ["信息架构", "交互原型", "视觉规范"]),
        ("研发实现", ["前端开发", "后端接口", "联调测试"]),
        ("上线运营", ["灰度发布", "数据监控", "复盘总结"]),
    ]):
        title, children = branch
        node = MindNode(title=title, side="right" if i % 2 == 0 else "left")
        node.children = [MindNode(title=c) for c in children]
        root.children.append(node)
    return MapDocument(root=root, title="产品发布计划")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    doc = sample_doc()
    for fmt in WRITABLE:
        # 位图导出是导图输出，不是可供读取的思维导图样例
        if fmt in ("png", "jpg", "jpeg"):
            continue
        write_document(doc, str(OUT / f"sample.{fmt}"), fmt)

    # 旧版 XMind（content.xml）样例
    legacy = OUT / "sample_legacy.xmind"
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<xmap-content xmlns="urn:xmind:xmap:xmlns:content:2.0" version="2.0">'
        '<sheet id="s1" title="旧版工作表"><topic id="r1"><title>旧版中心主题</title>'
        '<children><topics type="attached"><topic id="c1"><title>分支一</title></topic>'
        '<topic id="c2"><title>分支二</title></topic></topics></children>'
        '</topic></sheet></xmap-content>'
    )
    with zipfile.ZipFile(legacy, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.xml", content_xml)
        zf.writestr("META-INF/manifest.xml", '<?xml version="1.0"?><manifest:manifest/>')

    print(f"已生成 {len(list(OUT.glob('*')))} 个样例文件：{OUT}")


if __name__ == "__main__":
    main()

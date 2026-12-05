"""字体发现与内置字体注册。

软件随包携带 Source Han Sans CN Heavy（思源黑体），启动时注册到 Qt，
并从当前电脑的字体库枚举可用字体，供界面选择。
"""
from __future__ import annotations

import sys
from pathlib import Path

#: 随软件分发的字体；实际 family 以 Qt 注册结果为准
BUNDLED_FAMILY = "Source Han Sans CN"
BUNDLED_WEIGHT = "Heavy"
BUNDLED_FILE = "assets/fonts/SourceHanSansCNHeavy.otf"

#: 找不到所选字体时的系统回退链
FALLBACK_FAMILIES = (
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "WenQuanYi Micro Hei",
    "Arial",
)

_registered = False
_bundled_family = BUNDLED_FAMILY


def font_path() -> Path:
    """返回内置字体路径（兼容源码运行与 PyInstaller onedir/onefile）。"""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / BUNDLED_FILE


def ensure_bundled_font() -> str:
    """把内置字体注册到 QFontDatabase；无 QApplication 时静默跳过。"""
    global _registered, _bundled_family
    if _registered:
        return _bundled_family
    try:
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return _bundled_family
    if QApplication.instance() is None:
        return _bundled_family
    path = font_path()
    if path.is_file():
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                _bundled_family = str(families[0])
    _registered = True
    return _bundled_family


def bundled_family() -> str:
    ensure_bundled_font()
    return _bundled_family


def available_families() -> list[str]:
    """当前电脑可用字体族；内置字体排在最前。"""
    ensure_bundled_font()
    try:
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return [BUNDLED_FAMILY]
    if QApplication.instance() is None:
        return [BUNDLED_FAMILY]
    families = {str(name) for name in QFontDatabase.families() if str(name).strip()}
    families.add(_bundled_family)
    return sorted(families, key=lambda name: (name != _bundled_family, name.casefold()))


def resolve_family(name: str | None) -> str:
    """把文档里保存的字体族解析为当前电脑可用的族；缺失时回退内置字体。"""
    ensure_bundled_font()
    requested = str(name or "").strip()
    if not requested:
        return _bundled_family
    # 主题可能写的是 CSS 字体栈，只取第一个作为实际字体
    if "," in requested:
        requested = requested.split(",", 1)[0].strip().strip("\"'")
    try:
        from PySide6.QtGui import QFontDatabase, QFont, QFontInfo
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return requested
    if QApplication.instance() is None:
        return requested
    families = {str(item).casefold(): str(item) for item in QFontDatabase.families()}
    found = families.get(requested.casefold())
    if found:
        # 中文别名（如“华文楷体”）在 QtSvg 中需要用 QFontInfo 的规范名（如 STKaiti）
        canonical = str(QFontInfo(QFont(found)).family() or "")
        if canonical and canonical.casefold() in families:
            return canonical
        return found
    return _bundled_family


def css_family(name: str | None = None) -> str:
    """返回 SVG 可用的单一 font-family。

    QtSvg 不支持 CSS 字体栈（不会逐项回退），所以这里必须输出单个规范字体族；
    真正缺失的字体已由 resolve_family 回退到内置思源黑体。
    """
    family = str(name or "").strip()
    if not family:
        family = bundled_family()
    family = resolve_family(family)
    return family.strip().strip("\"'")


def doc_css(doc) -> str:
    """文档字体（meta.font_family）对应的 CSS；缺失时使用内置字体。"""
    requested = ""
    if doc is not None:
        meta = getattr(doc, "meta", None)
        if isinstance(meta, dict):
            requested = str(meta.get("font_family") or "")
    if not requested:
        return css_family(bundled_family())
    return css_family(resolve_family(requested))

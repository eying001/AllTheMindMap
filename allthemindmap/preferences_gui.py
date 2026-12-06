"""首选项对话框：常规、外观、导出，以及按插件动态出现的 AI API 页。"""
from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__, fonts
from .ai_settings_gui import AISettingsPage
from .i18n import translation_manager
from .plugins import plugin_manager
from .registry import WRITABLE


def _settings() -> QSettings:
    return QSettings("AllTheMindMap", "AllTheMindMap")


def pref(key: str, default):
    return _settings().value(f"preferences/{key}", default)


def save_pref(key: str, value) -> None:
    settings = _settings()
    settings.setValue(f"preferences/{key}", value)
    settings.sync()


class GeneralPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form_group = QGroupBox("新建与关闭")
        form = QFormLayout(form_group)
        self.new_format = QComboBox()
        for value, label in (
            ("opml", "OPML（大纲）"),
            ("xmind", "XMind"),
            ("mm", "FreeMind / Freeplane"),
            ("md", "Markdown"),
        ):
            self.new_format.addItem(label, value)
        index = self.new_format.findData(str(pref("new_format", "opml")))
        self.new_format.setCurrentIndex(max(0, index))
        form.addRow("新建导图默认格式", self.new_format)
        self.confirm_close = QCheckBox("关闭标签前确认未保存的修改")
        self.confirm_close.setChecked(bool(pref("confirm_close", True)))
        form.addRow("关闭确认", self.confirm_close)
        layout.addWidget(form_group)
        hint = QLabel("新建格式决定首次 Ctrl+S 时默认保存为哪种格式。")
        hint.setStyleSheet("color:#68758A;")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

    def save(self) -> None:
        save_pref("new_format", str(self.new_format.currentData() or "opml"))
        save_pref("confirm_close", self.confirm_close.isChecked())


class AppearancePage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.color = str(pref("background", "#FAFBFD") or "#FAFBFD")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        canvas = QGroupBox("画布")
        form = QFormLayout(canvas)
        row = QHBoxLayout()
        self.color_button = QPushButton("选择颜色…")
        self.color_button.clicked.connect(self._choose_color)
        self.color_label = QLabel(self.color)
        row.addWidget(self.color_button)
        row.addWidget(self.color_label, 1)
        form.addRow("新导图默认背景", row)
        self.routing = QComboBox()
        self.routing.addItem("跟随插件默认", "")
        self.routing.addItem("贝塞尔曲线", "bezier")
        self.routing.addItem("直角折线", "orthogonal")
        routing_index = self.routing.findData(str(pref("routing", "") or ""))
        self.routing.setCurrentIndex(max(0, routing_index))
        form.addRow("新导图连线方式", self.routing)
        layout.addWidget(canvas)

        text = QGroupBox("文字")
        text_form = QFormLayout(text)
        self.font_combo = QComboBox()
        self.font_combo.addItem("跟随主题 / 内置默认", "")
        builtin = fonts.bundled_family()
        self.font_combo.addItem(f"内置 · {builtin}", builtin)
        for family in fonts.available_families():
            if family != builtin:
                self.font_combo.addItem(family, family)
        font_index = self.font_combo.findData(str(pref("font", "") or ""))
        self.font_combo.setCurrentIndex(max(0, font_index))
        text_form.addRow("新导图默认字体", self.font_combo)
        layout.addWidget(text)
        layout.addStretch(1)

    def _choose_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.color), self, "选择默认背景颜色")
        if color.isValid():
            self.color = color.name()
            self.color_label.setText(self.color)

    def save(self) -> None:
        save_pref("background", self.color)
        save_pref("routing", str(self.routing.currentData() or ""))
        save_pref("font", str(self.font_combo.currentData() or ""))


class ExportPage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        group = QGroupBox("导出默认值")
        form = QFormLayout(group)
        self.export_format = QComboBox()
        for fmt in WRITABLE:
            self.export_format.addItem(fmt.upper(), fmt)
        index = self.export_format.findData(str(pref("export_format", "svg")))
        self.export_format.setCurrentIndex(max(0, index))
        form.addRow("默认导出格式", self.export_format)
        layout.addWidget(group)
        hint = QLabel(
            "影响“快速导出”和导出对话框打开时的默认格式；单次导出仍可临时切换。"
        )
        hint.setStyleSheet("color:#68758A;")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

    def save(self) -> None:
        save_pref("export_format", str(self.export_format.currentData() or "svg"))


class LanguagePage(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        group = QGroupBox("界面语言")
        form = QFormLayout(group)
        self.combo = QComboBox()
        self.combo.addItem("跟随系统", "system")
        for code, label in translation_manager.available():
            self.combo.addItem(label, code)
        saved = str(pref("locale", "system") or "system")
        index = self.combo.findData(saved)
        self.combo.setCurrentIndex(max(0, index))
        form.addRow("语言", self.combo)
        layout.addWidget(group)
        hint = QLabel(
            "默认跟随系统；系统语言不在语言包支持范围时使用英语。"
            "语言包支持中文、英语、法语、俄语、西班牙语。"
        )
        hint.setStyleSheet("color:#68758A;")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

    def save(self) -> None:
        choice = str(self.combo.currentData() or "system")
        save_pref("locale", choice)
        translation_manager.apply_locale(translation_manager.resolve_locale(choice))


class PreferencesDialog(QDialog):
    """左侧分类、右侧设置页；AI API 页仅在检测到 AI 插件时出现。"""

    def __init__(self, owner=None, initial_page: str = "general", parent=None) -> None:
        super().__init__(parent or owner)
        self.setWindowTitle("首选项")
        self.setMinimumSize(780, 580)
        self.resize(840, 640)
        self.ai_page: AISettingsPage | None = None

        layout = QVBoxLayout(self)
        body = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setFixedWidth(160)
        self.stack = QStackedWidget()
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        layout.addLayout(body, 1)

        plugin_manager.load_all()
        self.language_page: LanguagePage | None = None

        general = GeneralPage(self)
        self._add_page("常规", general, "general")
        appearance = AppearancePage(self)
        self._add_page("外观", appearance, "appearance")
        export = ExportPage(self)
        self._add_page("导出", export, "export")
        if len(translation_manager.available()) > 1:
            self.language_page = LanguagePage(self)
            self._add_page("语言", self.language_page, "language")

        ai_config = plugin_manager.ai_config()
        if ai_config.get("vision_providers") or ai_config.get("text_defaults"):
            self.ai_page = AISettingsPage(ai_config, self)
            self._add_page("AI API", self.ai_page, "ai")

        keys = [
            self.stack.widget(i).property("page_key")
            for i in range(self.stack.count())
        ]
        index = keys.index(initial_page) if initial_page in keys else 0
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(index)
        self.stack.setCurrentIndex(index)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_page(self, title: str, widget: QWidget, key: str) -> None:
        self.nav.addItem(title)
        widget.setProperty("page_key", key)
        self.stack.addWidget(widget)

    def _accept(self) -> None:
        for index in range(self.stack.count()):
            widget = self.stack.widget(index)
            save = getattr(widget, "save", None)
            if callable(save):
                save()
        self.accept()

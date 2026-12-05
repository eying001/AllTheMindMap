"""首选项对话框：目前提供 AI API 设置页。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .ai_settings_gui import AISettingsPage
from .plugins import plugin_manager


class PreferencesDialog(QDialog):
    """左侧分类、右侧设置页；可在打开时直接定位到 AI 页。"""

    def __init__(self, owner=None, initial_page: str = "general", parent=None) -> None:
        super().__init__(parent or owner)
        self.setWindowTitle("首选项")
        self.setMinimumSize(760, 560)
        self.resize(820, 620)

        layout = QVBoxLayout(self)
        body = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setFixedWidth(160)
        self.stack = QStackedWidget()
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        layout.addLayout(body, 1)

        general = QWidget()
        general_layout = QVBoxLayout(general)
        general_layout.addWidget(QLabel(f"<h3>AllTheMindMap {__version__}</h3>"))
        general_layout.addWidget(QLabel(
            "设置保存在本机。插件与 API Key 不会写入导图文件，也不会上传到 GitHub。"
        ))
        general_layout.addStretch(1)
        self._add_page("常规", general, "general")

        plugin_manager.load_all()
        self.ai_page = AISettingsPage(plugin_manager.ai_config(), self)
        self._add_page("AI API", self.ai_page, "ai")

        index = 0 if initial_page != "ai" else 1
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
        # 保存所有页面；目前只有 AI 页有持久化状态
        for index in range(self.stack.count()):
            widget = self.stack.widget(index)
            save = getattr(widget, "save", None)
            if callable(save):
                save()
        self.accept()

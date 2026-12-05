"""文字格式对话框：字体、字号、颜色，供重命名与画布右键菜单复用。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout,
    QWidget,
)

from . import fonts


class TextFormatDialog(QDialog):
    """编辑一个或多个节点的字体/字号/文字颜色；可选同时改标题。"""

    def __init__(self, owner, nodes, allow_title: bool = False) -> None:
        super().__init__(owner)
        self.owner = owner
        self.nodes = list(nodes)
        self.allow_title = allow_title
        self.setWindowTitle("重命名主题与字体" if allow_title else "文字格式")
        self.resize(480, 300 if not allow_title else 340)
        self.setMinimumWidth(420)

        first = self.nodes[0] if self.nodes else None
        self._font_family = str(getattr(first, "font_family", "") or "")
        self._font_size = int(getattr(first, "font_size", 0) or 0)
        self._text_color = str(getattr(first, "text_color", "") or "")

        root = QVBoxLayout(self)
        form = QFormLayout()
        self.title_edit = None
        if allow_title:
            self.title_edit = QLineEdit(str(getattr(first, "title", "")), self)
            form.addRow("主题内容", self.title_edit)

        self.font_combo = QComboBox(self)
        self.font_combo.setMaxVisibleItems(30)
        self._populate_fonts()
        form.addRow("字体", self.font_combo)

        self.size_spin = QSpinBox(self)
        self.size_spin.setRange(0, 96)
        self.size_spin.setSuffix(" px")
        self.size_spin.setSpecialValueText("自动")
        self.size_spin.setValue(self._font_size)
        form.addRow("字号", self.size_spin)

        self.color_button = QPushButton(self)
        self.color_clear = QPushButton("默认", self)
        color_row = QHBoxLayout()
        color_row.addWidget(self.color_button, 1)
        color_row.addWidget(self.color_clear)
        color_widget = QWidget(self)
        color_widget.setLayout(color_row)
        form.addRow("文字颜色", color_widget)
        root.addLayout(form)

        self.preview = QLabel("示例文字 Aa 123", self)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(48)
        root.addWidget(self.preview)
        root.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.color_button.clicked.connect(self._choose_color)
        self.color_clear.clicked.connect(self._clear_color)
        self.font_combo.currentIndexChanged.connect(self._refresh_preview)
        self.size_spin.valueChanged.connect(self._refresh_preview)
        self._paint_color()
        self._refresh_preview()

    def _populate_fonts(self) -> None:
        builtin = fonts.bundled_family()
        self.font_combo.addItem("跟随文档 / 主题", "")
        self.font_combo.addItem(f"内置 · {builtin}", builtin)
        for family in fonts.available_families():
            if family != builtin:
                self.font_combo.addItem(family, family)
        index = self.font_combo.findData(self._font_family)
        if index < 0 and self._font_family:
            self.font_combo.addItem(f"{self._font_family}（本机缺失）", self._font_family)
            index = self.font_combo.count() - 1
        self.font_combo.setCurrentIndex(max(0, index))

    def _paint_color(self) -> None:
        color = self._text_color
        if not color:
            self.color_button.setText("跟随主题")
            self.color_button.setStyleSheet("")
            return
        qcolor = QColor(color)
        if not qcolor.isValid():
            self.color_button.setText(color)
            return
        text = "#FFFFFF" if qcolor.lightness() < 140 else "#0F172A"
        self.color_button.setText(color.upper())
        self.color_button.setStyleSheet(
            f"background-color: {color}; color: {text}; "
            f"border: 1px solid #64748B; padding: 3px;"
        )

    def _refresh_preview(self, *_args) -> None:
        family = str(self.font_combo.currentData() or "") or fonts.bundled_family()
        size = int(self.size_spin.value()) or 16
        color = self._text_color or "#22303F"
        self.preview.setStyleSheet(f"color: {color};")
        font = QFont(family, size)
        self.preview.setFont(font)

    def _choose_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self._text_color or "#22303F"), self, "选择文字颜色"
        )
        if color.isValid():
            self._text_color = color.name()
            self._paint_color()
            self._refresh_preview()

    def _clear_color(self) -> None:
        self._text_color = ""
        self._paint_color()
        self._refresh_preview()

    def values(self) -> dict:
        data = {
            "font_family": str(self.font_combo.currentData() or ""),
            "font_size": int(self.size_spin.value()) or None,
            "text_color": self._text_color,
        }
        if self.title_edit is not None:
            data["title"] = self.title_edit.text().strip()
        return data

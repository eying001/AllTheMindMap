"""图片插入/尺寸对话框：由 ``type: "image"`` 插件启用。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QLabel,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import images


class ImageDialog(QDialog):
    """预览图片并设置节点内显示尺寸。"""

    def __init__(self, owner, image: dict[str, Any],
                 title: str = "插入图片", parent=None,
                 max_width: float = images.DEFAULT_MAX_WIDTH,
                 max_height: float = images.DEFAULT_MAX_HEIGHT) -> None:
        super().__init__(parent or owner)
        self.image = dict(image)
        base_w = float(self.image.get("display_width")
                       or self.image.get("width") or 1)
        base_h = float(self.image.get("display_height")
                       or self.image.get("height") or 1)
        self._ratio = max(0.001, base_w / max(1.0, base_h))
        self._updating = False
        self.setWindowTitle(title)
        self.setMinimumSize(520, 480)
        self.resize(760, 680)

        outer = QVBoxLayout(self)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        content = QWidget()
        layout = QVBoxLayout(content)

        preview_frame = QFrame()
        preview_frame.setFrameShape(QFrame.Shape.StyledPanel)
        preview_layout = QVBoxLayout(preview_frame)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(320, 220)
        self.preview.setStyleSheet("background:#FAFBFD; border:1px solid #DDE3EC;")
        preview_layout.addWidget(self.preview)
        layout.addWidget(preview_frame)

        form = QFormLayout()
        name = str(self.image.get("name") or "图片")
        size = (f"{int(self.image.get('width') or 0)} × "
                f"{int(self.image.get('height') or 0)} px")
        form.addRow("文件", QLabel(name))
        form.addRow("原始尺寸", QLabel(size))
        form.addRow("格式", QLabel(str(self.image.get("mime") or "")))

        display_w, display_h = images.display_size(
            self.image, max_width, max_height
        )
        self.width_spin = QSpinBox()
        self.width_spin.setRange(20, 2000)
        self.width_spin.setSuffix(" px")
        self.width_spin.setValue(max(20, int(round(display_w or self.image.get("width") or 20))))
        self.height_spin = QSpinBox()
        self.height_spin.setRange(20, 2000)
        self.height_spin.setSuffix(" px")
        self.height_spin.setValue(max(20, int(round(display_h or self.image.get("height") or 20))))
        form.addRow("显示宽度", self.width_spin)
        form.addRow("显示高度", self.height_spin)
        layout.addLayout(form)

        hint = QLabel(
            "图片会嵌入文档：XMind 写入 resources/；SVG/PDF/PNG/JPG 会一并绘制。"
            "OPML、FreeMind、MindManager、MindMapper、Markdown 等格式只导出文字部分。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#68758A;")
        layout.addWidget(hint)
        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.width_spin.valueChanged.connect(self._width_changed)
        self.height_spin.valueChanged.connect(self._height_changed)
        self._show_preview()
        self._width_changed(self.width_spin.value())

    def _show_preview(self) -> None:
        data = images.to_bytes(self.image)
        if not data:
            self.preview.setText("无法预览")
            return
        mime = images.mime_of(self.image)
        if mime == "image/svg+xml":
            renderer = QSvgRenderer(QByteArray(data))
            if not renderer.isValid():
                self.preview.setText("SVG 预览失败")
                return
            from PySide6.QtCore import QRectF
            from PySide6.QtGui import QPainter

            size = renderer.defaultSize()
            width = 440
            height = (max(1, round(width * size.height() / size.width()))
                      if size.width() else 260)
            pixmap = QPixmap(width, height)
            pixmap.fill(Qt.GlobalColor.white)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, width, height))
            painter.end()
        else:
            pixmap = QPixmap()
            if not pixmap.loadFromData(data):
                self.preview.setText("图片预览失败")
                return
        self.preview.setPixmap(
            pixmap.scaled(460, 280, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
        )

    def _width_changed(self, value: int) -> None:
        if self._updating:
            return
        self._updating = True
        try:
            self.height_spin.setValue(max(20, int(round(value / self._ratio))))
        finally:
            self._updating = False

    def _height_changed(self, value: int) -> None:
        if self._updating:
            return
        self._updating = True
        try:
            self.width_spin.setValue(max(20, int(round(value * self._ratio))))
        finally:
            self._updating = False

    def values(self) -> dict[str, Any]:
        result = dict(self.image)
        result["display_width"] = int(self.width_spin.value())
        result["display_height"] = int(self.height_spin.value())
        return result

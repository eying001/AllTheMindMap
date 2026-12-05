"""AI API 设置页与独立设置对话框。"""
from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)


class AISettingsPage(QWidget):
    """可嵌入首选项的 AI API 设置页；``save()`` 写入 QSettings。"""

    def __init__(self, ai_config: dict, parent=None) -> None:
        super().__init__(parent)
        self.ai_config = ai_config or {}
        self.settings = QSettings("AllTheMindMap", "AI")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        vision = QGroupBox("视觉模型 API（图片理解）")
        vision_form = QFormLayout(vision)
        self.vision_provider = QComboBox()
        for provider in self.ai_config.get("vision_providers", []) or []:
            if isinstance(provider, dict):
                self.vision_provider.addItem(
                    str(provider.get("label") or provider.get("id") or "视觉模型"),
                    provider,
                )
        self.vision_url = QLineEdit()
        self.vision_model = QLineEdit()
        self.vision_key = QLineEdit()
        self.vision_key.setEchoMode(QLineEdit.EchoMode.Password)
        vision_form.addRow("模型服务", self.vision_provider)
        vision_form.addRow("API URL", self.vision_url)
        vision_form.addRow("模型 ID", self.vision_model)
        vision_form.addRow("API Key", self.vision_key)
        layout.addWidget(vision)

        text = QGroupBox("文字模型 API（完全自定义）")
        text_form = QFormLayout(text)
        defaults = self.ai_config.get("text_defaults", {}) or {}
        self.text_url = QLineEdit(str(self.settings.value("text/url", defaults.get("url", ""))))
        self.text_model = QLineEdit(str(self.settings.value("text/model", defaults.get("model", ""))))
        self.text_key = QLineEdit(str(self.settings.value("text/key", "")))
        self.text_key.setEchoMode(QLineEdit.EchoMode.Password)
        text_form.addRow("API URL", self.text_url)
        text_form.addRow("模型 ID", self.text_model)
        text_form.addRow("API Key", self.text_key)
        layout.addWidget(text)

        hint = QLabel(
            "Key 只保存在本机 QSettings。视觉预设默认使用支持图片输入的多模态模型，"
            "可在“模型 ID”替换为同平台实际可用模型。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#68758A;")
        layout.addWidget(hint)
        layout.addStretch(1)

        self.vision_provider.currentIndexChanged.connect(self._provider_changed)
        saved_id = str(self.settings.value("vision/provider", ""))
        start = 0
        for index in range(self.vision_provider.count()):
            provider = self.vision_provider.itemData(index)
            if isinstance(provider, dict) and str(provider.get("id")) == saved_id:
                start = index
                break
        if self.vision_provider.count():
            self.vision_provider.setCurrentIndex(start)
        provider = self._provider()
        self.vision_url.setText(str(self.settings.value("vision/url", provider.get("url", ""))))
        self.vision_model.setText(str(self.settings.value("vision/model", provider.get("model", ""))))
        self.vision_key.setText(str(self.settings.value("vision/key", "")))

    def _provider(self) -> dict:
        data = self.vision_provider.currentData()
        return dict(data) if isinstance(data, dict) else {}

    def _provider_changed(self, _index: int) -> None:
        provider = self._provider()
        self.vision_url.setText(str(provider.get("url") or ""))
        self.vision_model.setText(str(provider.get("model") or ""))

    def save(self) -> None:
        self.settings.setValue("vision/provider", str(self._provider().get("id", "")))
        self.settings.setValue("vision/url", self.vision_url.text().strip())
        self.settings.setValue("vision/model", self.vision_model.text().strip())
        self.settings.setValue("vision/key", self.vision_key.text().strip())
        self.settings.setValue("text/url", self.text_url.text().strip())
        self.settings.setValue("text/model", self.text_model.text().strip())
        self.settings.setValue("text/key", self.text_key.text().strip())
        self.settings.sync()


class AISettingsDialog(QDialog):
    """独立设置对话框，供工作流执行器使用。"""

    def __init__(self, owner, ai_config: dict, parent=None) -> None:
        super().__init__(parent or owner)
        self.setWindowTitle("AI API 设置")
        self.setMinimumSize(620, 540)
        layout = QVBoxLayout(self)
        self.page = AISettingsPage(ai_config, self)
        layout.addWidget(self.page, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def __getattr__(self, name: str):
        page = self.__dict__.get("page")
        if page is not None and hasattr(page, name):
            return getattr(page, name)
        raise AttributeError(name)

    def _save(self) -> None:
        self.page.save()
        self.accept()

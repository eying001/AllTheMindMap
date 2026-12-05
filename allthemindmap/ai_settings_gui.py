"""AI 设置对话框：供通用 schema 4 工作流复用。"""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class AISettingsDialog(QDialog):
    """编辑视觉/文字 API 配置，保存到本机 QSettings。"""

    def __init__(self, owner, ai_config: dict, parent=None) -> None:
        super().__init__(parent or owner)
        self.ai_config = ai_config or {}
        self.settings = QSettings("AllTheMindMap", "AI")
        self.setWindowTitle("AI API 设置")
        self.setMinimumWidth(620)

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        form_layout = QVBoxLayout(content)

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
        form_layout.addWidget(vision)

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
        form_layout.addWidget(text)

        hint = QLabel(
            "Key 只保存在本机 QSettings。视觉预设默认使用支持图片输入的多模态模型，"
            "可在“模型 ID”替换为同平台实际可用模型。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#68758A;")
        form_layout.addWidget(hint)
        form_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.vision_provider.currentIndexChanged.connect(self._provider_changed)
        saved_id = str(self.settings.value("vision/provider", ""))
        start = 0
        for index in range(self.vision_provider.count()):
            provider = self.vision_provider.itemData(index)
            if isinstance(provider, dict) and str(provider.get("id")) == saved_id:
                start = index
                break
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

    def _save(self) -> None:
        self.settings.setValue("vision/provider", str(self._provider().get("id", "")))
        self.settings.setValue("vision/url", self.vision_url.text().strip())
        self.settings.setValue("vision/model", self.vision_model.text().strip())
        self.settings.setValue("vision/key", self.vision_key.text().strip())
        self.settings.setValue("text/url", self.text_url.text().strip())
        self.settings.setValue("text/model", self.text_model.text().strip())
        self.settings.setValue("text/key", self.text_key.text().strip())
        self.settings.sync()
        self.accept()

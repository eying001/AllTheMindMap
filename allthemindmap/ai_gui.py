"""AI 工作台：视觉/文字 API 配置与四类导图生成入口。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QSettings, QThread, Signal, Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import ai_client, images
from .model import MapDocument
from .registry import write_document


class _AIWorker(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, task: Callable[[], str], parent=None) -> None:
        super().__init__(parent)
        self.task = task

    def run(self) -> None:
        try:
            self.done.emit(self.task())
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class AIWorkbenchDialog(QDialog):
    """AI 插件主窗口。配置持久化在 QSettings，不写入导图文件。"""

    def __init__(self, owner, plugin, parent=None) -> None:
        super().__init__(parent or owner)
        self.owner = owner
        self.plugin = plugin
        self.settings = QSettings("AllTheMindMap", "AI")
        self.worker: _AIWorker | None = None
        self.progress: QProgressDialog | None = None
        self.buttons: list[QPushButton] = []
        self.setWindowTitle(f"{plugin.name} · AI 工作台")
        self.setMinimumSize(680, 620)
        self.resize(860, 760)

        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        content = QWidget()
        layout = QVBoxLayout(content)

        intro = QLabel(
            "读取图片或文件，调用视觉/文字模型生成思维导图。"
            "API Key 仅保存在本机设置中；生成结果可保存为 XMind 或 OPML。"
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        layout.addWidget(self._build_vision_group())
        layout.addWidget(self._build_text_group())
        layout.addWidget(self._build_actions_group())
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        self.status = QLabel("就绪")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#68758A;")
        outer.addWidget(self.status)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self._load_settings()

    # ------------------------------------------------------------------
    def _build_vision_group(self) -> QGroupBox:
        group = QGroupBox("视觉模型 API（图片理解）")
        form = QFormLayout(group)
        self.vision_provider = QComboBox()
        for provider in self.plugin.vision_providers:
            self.vision_provider.addItem(
                str(provider.get("label") or provider.get("id") or "视觉模型"),
                provider,
            )
        self.vision_provider.currentIndexChanged.connect(self._vision_provider_changed)
        self.vision_url = QLineEdit()
        self.vision_url.setPlaceholderText("API URL；Gemini 预设为 base URL")
        self.vision_model = QLineEdit()
        self.vision_model.setPlaceholderText("视觉/多模态模型 ID")
        self.vision_key = QLineEdit()
        self.vision_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.vision_key.setPlaceholderText("API Key")
        form.addRow("模型服务", self.vision_provider)
        form.addRow("API URL", self.vision_url)
        form.addRow("模型 ID", self.vision_model)
        form.addRow("API Key", self.vision_key)
        hint = QLabel(
            "预设名称对应你选择的服务；默认模型 ID 用于图像理解，"
            "可在“模型 ID”中替换为同平台支持图片输入的多模态模型。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#68758A;")
        form.addRow("", hint)
        return group

    def _build_text_group(self) -> QGroupBox:
        group = QGroupBox("文字模型 API（完全自定义）")
        form = QFormLayout(group)
        self.text_url = QLineEdit()
        self.text_url.setPlaceholderText("完整 chat/completions URL，或 /v1 base URL")
        self.text_model = QLineEdit()
        self.text_model.setPlaceholderText("模型 ID")
        self.text_key = QLineEdit()
        self.text_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.text_key.setPlaceholderText("API Key")
        form.addRow("API URL", self.text_url)
        form.addRow("模型 ID", self.text_model)
        form.addRow("API Key", self.text_key)
        save = QPushButton("保存 API 设置")
        save.clicked.connect(self._save_settings)
        form.addRow("", save)
        return group

    def _build_actions_group(self) -> QGroupBox:
        group = QGroupBox("生成思维导图")
        layout = QVBoxLayout(group)
        actions = [
            ("图片 → OPML / XMind…", self._choose_images,
             "分析一张或多张位图/矢量图，生成导图。"),
            ("文件 → 思维导图…", self._choose_files,
             "汇总导入的文本、Markdown、PDF、DOCX、思维导图等文件。"),
            ("文件夹 → 文件关系图…", lambda: self._choose_folder(False),
             "扫描文件夹，按主题聚类并标出文件间关系。"),
            ("文件夹 → 综述式导图…", lambda: self._choose_folder(True),
             "综合文件夹内文献，生成综述性质的导图。"),
        ]
        for label, slot, tip in actions:
            button = QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            layout.addWidget(button)
            self.buttons.append(button)
        return group

    # ------------------------------------------------------------------
    def _provider(self) -> dict:
        data = self.vision_provider.currentData()
        return dict(data) if isinstance(data, dict) else {}

    def _vision_provider_changed(self, _index: int) -> None:
        provider = self._provider()
        self.vision_url.setText(str(provider.get("url") or ""))
        self.vision_model.setText(str(provider.get("model") or ""))

    def _load_settings(self) -> None:
        defaults = self.plugin.text_defaults or {}
        self.text_url.setText(str(self.settings.value("text/url", defaults.get("url", ""))))
        self.text_model.setText(str(self.settings.value("text/model", defaults.get("model", ""))))
        self.text_key.setText(str(self.settings.value("text/key", "")))

        saved_id = str(self.settings.value("vision/provider", ""))
        start = 0
        for index in range(self.vision_provider.count()):
            provider = self.vision_provider.itemData(index)
            if isinstance(provider, dict) and str(provider.get("id")) == saved_id:
                start = index
                break
        self.vision_provider.setCurrentIndex(start)
        provider = self._provider()
        self.vision_url.setText(str(self.settings.value(
            "vision/url", provider.get("url", "")
        )))
        self.vision_model.setText(str(self.settings.value(
            "vision/model", provider.get("model", "")
        )))
        self.vision_key.setText(str(self.settings.value("vision/key", "")))

    def _save_settings(self) -> None:
        self.settings.setValue("vision/provider", str(self._provider().get("id", "")))
        self.settings.setValue("vision/url", self.vision_url.text().strip())
        self.settings.setValue("vision/model", self.vision_model.text().strip())
        self.settings.setValue("vision/key", self.vision_key.text().strip())
        self.settings.setValue("text/url", self.text_url.text().strip())
        self.settings.setValue("text/model", self.text_model.text().strip())
        self.settings.setValue("text/key", self.text_key.text().strip())
        self.settings.sync()
        self.status.setText("API 设置已保存到本机。")

    def _vision_config(self) -> dict:
        provider = self._provider()
        provider["url"] = self.vision_url.text().strip()
        provider["model"] = self.vision_model.text().strip()
        return provider

    def _require_text(self) -> bool:
        if not self.text_url.text().strip() or not self.text_model.text().strip():
            QMessageBox.warning(self, "AI 设置", "请先填写文字模型 API URL 和模型 ID。")
            return False
        if not self.text_key.text().strip():
            QMessageBox.warning(self, "AI 设置", "请先填写文字模型 API Key。")
            return False
        return True

    def _require_vision(self) -> bool:
        if not self.vision_url.text().strip() or not self.vision_model.text().strip():
            QMessageBox.warning(self, "AI 设置", "请先选择/填写视觉模型 API。")
            return False
        if not self.vision_key.text().strip():
            QMessageBox.warning(self, "AI 设置", "请先填写视觉模型 API Key。")
            return False
        return True

    # ------------------------------------------------------------------
    def _choose_images(self) -> None:
        if not self._require_vision():
            return
        exts = " ".join(f"*.{ext}" for ext in images.SUPPORTED_EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择要分析的图片", "",
            f"图片 ({exts});;所有文件 (*.*)",
        )
        if paths:
            self._run_images(paths)

    def _choose_files(self) -> None:
        if not self._require_text():
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择要汇总的文件", "",
            "文档 (*.txt *.md *.markdown *.pdf *.docx *.pptx *.xlsx "
            "*.opml *.xmind *.mm *.mmap *.xmmap *.svg *.html *.csv *.json);;所有文件 (*.*)",
        )
        if paths:
            self._run_files(paths)

    def _choose_folder(self, review: bool) -> None:
        if not self._require_text():
            return
        folder = QFileDialog.getExistingDirectory(self, "选择目标文件夹")
        if folder:
            self._run_folder(folder, review)

    # ------------------------------------------------------------------
    def _run_images(self, paths: list[str]) -> None:
        try:
            pictures = [images.read_image_file(path) for path in paths]
            pictures = [ai_client.prepare_vision_image(pic) for pic in pictures]
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "图片读取失败", str(exc))
            return
        prompt = ai_client.render_prompt(
            self.plugin.prompts.get("image_to_map", ""),
            count=len(pictures),
            names="、".join(Path(path).name for path in paths),
        )
        provider = self._vision_config()
        key = self.vision_key.text().strip()
        title = Path(paths[0]).stem if paths else "AI 图片导图"
        self._start_task(
            "正在分析图片…",
            lambda: ai_client.call_vision(provider, key, prompt, pictures),
            title,
        )

    def _run_files(self, paths: list[str]) -> None:
        try:
            summaries = [ai_client.file_summary(path) for path in paths]
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "文件读取失败", str(exc))
            return
        content = ai_client.pack_files(summaries)
        prompt = ai_client.render_prompt(
            self.plugin.prompts.get("files_to_map", ""), content=content
        )
        title = Path(paths[0]).stem if paths else "AI 文件导图"
        self._start_text_task("正在汇总文件…", prompt, title)

    def _run_folder(self, folder: str, review: bool) -> None:
        files = ai_client.iter_folder_files(folder)
        if not files:
            QMessageBox.information(self, "文件夹", "没有找到可读取的文本/文档文件。")
            return
        summaries: list[dict] = []
        errors: list[str] = []
        for path in files:
            try:
                summaries.append(ai_client.file_summary(path))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path.name}: {exc}")
        if not summaries:
            QMessageBox.warning(
                self, "文件夹", "没有文件读取成功。\n" + "\n".join(errors[:8])
            )
            return
        content = ai_client.pack_files(summaries)
        key = "folder_review" if review else "folder_relations"
        prompt = ai_client.render_prompt(
            self.plugin.prompts.get(key, ""),
            content=f"文件夹：{folder}\n\n{content}",
        )
        title = Path(folder).name or "AI 文件夹导图"
        self._start_text_task(
            "正在综合文献…" if review else "正在分析文件关系…",
            prompt,
            title,
        )

    # ------------------------------------------------------------------
    def _start_text_task(self, label: str, prompt: str, title: str) -> None:
        key = self.text_key.text().strip()
        url = self.text_url.text().strip()
        model = self.text_model.text().strip()
        self._start_task(
            label,
            lambda: ai_client.call_text(url, model, key, prompt),
            title,
        )

    def _start_task(self, label: str, task: Callable[[], str], title: str) -> None:
        self._save_settings()
        for button in self.buttons:
            button.setEnabled(False)
        self.status.setText(label)
        self.progress = QProgressDialog(label, "", 0, 0, self)
        self.progress.setWindowTitle("AI 生成中")
        self.progress.setCancelButton(None)
        self.progress.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress.setMinimumDuration(0)
        self.progress.show()
        QApplication.processEvents()

        self.worker = _AIWorker(task, self)
        self.worker.done.connect(lambda text: self._task_done(text, title))
        self.worker.failed.connect(self._task_failed)
        self.worker.start()

    def _finish_progress(self) -> None:
        if self.progress is not None:
            self.progress.close()
            self.progress = None
        for button in self.buttons:
            button.setEnabled(True)

    def _task_failed(self, message: str) -> None:
        self._finish_progress()
        self.status.setText("生成失败")
        QMessageBox.warning(self, "AI 生成失败", message)

    def _task_done(self, text: str, title: str) -> None:
        self._finish_progress()
        try:
            doc = ai_client.make_document(text, title)
        except Exception as exc:  # noqa: BLE001
            self._task_failed(str(exc))
            return
        self._save_and_open(doc, title)

    def _save_and_open(self, doc: MapDocument, title: str) -> None:
        safe = "".join(ch for ch in (title or "AI 导图") if ch not in '\\/:*?"<>|')
        path, selected = QFileDialog.getSaveFileName(
            self, "保存 AI 思维导图",
            str(Path.home() / f"{safe}.xmind"),
            "XMind (*.xmind);;OPML (*.opml)",
        )
        if not path:
            return
        fmt = Path(path).suffix.lower().lstrip(".")
        if fmt not in ("xmind", "opml"):
            path = str(Path(path).with_suffix(".xmind"))
            fmt = "xmind"
        try:
            write_document(doc, path, fmt)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", f"{type(exc).__name__}: {exc}")
            return
        self.status.setText(f"已生成：{path}")
        if self.owner is not None:
            try:
                self.owner.open_file(path)
            except Exception:
                pass

    def closeEvent(self, event) -> None:
        if self.worker is not None and self.worker.isRunning():
            answer = QMessageBox.question(
                self, "AI 生成中", "AI 请求仍在进行，确定关闭工作台吗？"
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._save_settings()
        super().closeEvent(event)

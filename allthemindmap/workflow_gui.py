"""通用 schema 4 工作流执行器：声明步骤 + 宿主原语。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QSettings, QThread, Signal, Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
)

from . import ai_client, images
from .ai_settings_gui import AISettingsDialog
from .model import MapDocument
from .registry import write_document


class _WorkflowWorker(QThread):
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


class WorkflowRunner(QDialog):
    """按 plugin.commands 中声明的步骤执行一个命令。"""

    def __init__(self, owner, plugin, command_id: str,
                 initial_files: list[str] | None = None,
                 initial_folder: str = "", parent=None) -> None:
        super().__init__(parent or owner)
        self.owner = owner
        self.plugin = plugin
        self.command_id = command_id
        self.initial_files = [str(item) for item in (initial_files or [])]
        self.initial_folder = str(initial_folder or "")
        self.command = dict(plugin.commands.get(command_id) or {})
        self.ai_config = dict((plugin.contributions or {}).get("ai") or {})
        self.settings = QSettings("AllTheMindMap", "AI")
        self.worker: _WorkflowWorker | None = None
        self.progress: QProgressDialog | None = None
        self.input_type = str(self.command.get("input") or "none").lower()
        self.files: list[str] = []
        self.folder = ""
        self.pictures: list[dict] = []
        self.summaries: list[dict] = []
        self.content = ""
        self.response = ""

        title = str(self.command.get("title") or command_id)
        self.setWindowTitle(f"{plugin.name} · {title}")
        self.setMinimumSize(640, 420)
        layout = QVBoxLayout(self)
        self.heading = QLabel(f"<h3>{title}</h3>")
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.description = QLabel(str(self.command.get("description") or ""))
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        self.input_label = QLabel()
        self.input_label.setWordWrap(True)
        layout.addWidget(self.input_label)
        layout.addStretch(1)

        settings_button = QPushButton("AI API 设置…")
        settings_button.clicked.connect(self._open_settings)
        layout.addWidget(settings_button)

        self.run_button = QPushButton("开始生成…")
        self.run_button.clicked.connect(self._run)
        layout.addWidget(self.run_button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.status = QLabel("就绪")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#68758A;")
        layout.addWidget(self.status)

        self._ensure_api_and_input()

    # ------------------------------------------------------------------
    def _required_modes(self) -> tuple[bool, bool]:
        steps = [s for s in (self.command.get("steps") or []) if isinstance(s, dict)]
        needs_vision = any(str(s.get("call")).lower() == "ai.vision" for s in steps)
        needs_text = any(str(s.get("call")).lower() == "ai.chat" for s in steps)
        return needs_vision, needs_text

    def _api_ready(self) -> bool:
        needs_vision, needs_text = self._required_modes()
        provider, vision_key, text_url, text_model, text_key = self._load_ai()
        if needs_vision and not (provider.get("url") and provider.get("model") and vision_key):
            return False
        if needs_text and not (text_url and text_model and text_key):
            return False
        return True

    def _ensure_api_and_input(self) -> None:
        if not self._api_ready():
            from .preferences_gui import PreferencesDialog

            PreferencesDialog(self, initial_page="ai").exec()
        if not self._api_ready():
            self.status.setText("未配置 AI API Key，已停止打开文件。")
            self.reject()
            return
        self._choose_input()

    def _choose_input(self) -> None:
        if self.initial_files or self.initial_folder:
            if self.input_type == "images" and self.initial_files:
                try:
                    self.pictures = [
                        ai_client.prepare_vision_image(images.read_image_file(path))
                        for path in self.initial_files
                    ]
                    self.files = list(self.initial_files)
                except Exception as exc:  # noqa: BLE001
                    self.status.setText(f"图片读取失败：{exc}")
            elif self.input_type == "files":
                self.files = list(self.initial_files)
            elif self.input_type == "folder":
                self.folder = self.initial_folder or (
                    self.initial_files[0] if self.initial_files else ""
                )
            self.initial_files = []
            self.initial_folder = ""
            self._update_input_label()
            return
        if self.input_type == "images":
            paths, _ = QFileDialog.getOpenFileNames(
                self, "选择图片", "",
                "图片 (*.png *.jpg *.jpeg *.gif *.svg *.webp);;所有文件 (*.*)",
            )
            if paths:
                try:
                    self.pictures = [
                        ai_client.prepare_vision_image(images.read_image_file(path))
                        for path in paths
                    ]
                    self.files = paths
                except Exception as exc:  # noqa: BLE001
                    self.status.setText(f"图片读取失败：{exc}")
        elif self.input_type == "files":
            paths, _ = QFileDialog.getOpenFileNames(
                self, "选择文件", "",
                "文档 (*.txt *.md *.markdown *.pdf *.docx *.pptx *.xlsx "
                "*.opml *.xmind *.mm *.mmap *.xmmap *.svg *.html *.csv *.json);;所有文件 (*.*)",
            )
            self.files = paths
        elif self.input_type == "folder":
            self.folder = QFileDialog.getExistingDirectory(self, "选择目标文件夹")
        self._update_input_label()

    def _update_input_label(self) -> None:
        if self.input_type == "images":
            text = f"已选择 {len(self.pictures)} 张图片" if self.pictures else "未选择图片"
        elif self.input_type == "files":
            text = f"已选择 {len(self.files)} 个文件" if self.files else "未选择文件"
        elif self.input_type == "folder":
            text = f"文件夹：{self.folder}" if self.folder else "未选择文件夹"
        else:
            text = "此命令不需要输入文件"
        self.input_label.setText(text)

    def _open_settings(self) -> None:
        dialog = AISettingsDialog(self, self.ai_config, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status.setText("API 设置已保存")

    def _load_ai(self) -> tuple[dict, str, str, str, str]:
        """返回 (vision_provider, vision_key, text_url, text_model, text_key)。"""
        providers = self.ai_config.get("vision_providers") or []
        saved_id = str(self.settings.value("vision/provider", ""))
        provider: dict = {}
        for item in providers:
            if isinstance(item, dict) and str(item.get("id")) == saved_id:
                provider = dict(item)
                break
        if not provider and providers and isinstance(providers[0], dict):
            provider = dict(providers[0])
        provider["url"] = str(self.settings.value(
            "vision/url", provider.get("url", "")
        )).strip()
        provider["model"] = str(self.settings.value(
            "vision/model", provider.get("model", "")
        )).strip()
        vision_key = str(self.settings.value("vision/key", "")).strip()
        defaults = self.ai_config.get("text_defaults") or {}
        text_url = str(self.settings.value("text/url", defaults.get("url", ""))).strip()
        text_model = str(self.settings.value("text/model", defaults.get("model", ""))).strip()
        text_key = str(self.settings.value("text/key", "")).strip()
        return provider, vision_key, text_url, text_model, text_key

    # ------------------------------------------------------------------
    def _run(self) -> None:
        steps = [item for item in (self.command.get("steps") or []) if isinstance(item, dict)]
        if not steps:
            QMessageBox.warning(self, "工作流", "命令没有声明 steps。")
            return
        provider, vision_key, text_url, text_model, text_key = self._load_ai()
        needs_vision = any(str(step.get("call")).lower() == "ai.vision" for step in steps)
        needs_text = any(str(step.get("call")).lower() == "ai.chat" for step in steps)
        if needs_vision:
            if not provider.get("url") or not provider.get("model") or not vision_key:
                QMessageBox.warning(self, "AI 设置", "请先在 AI API 设置中填写视觉模型 URL/模型/Key。")
                return
        if needs_text:
            if not text_url or not text_model or not text_key:
                QMessageBox.warning(self, "AI 设置", "请先在 AI API 设置中填写文字模型 URL/模型/Key。")
                return

        prompts = self.ai_config.get("prompts") or {}
        self.status.setText("正在生成…")
        self.run_button.setEnabled(False)
        self.progress = QProgressDialog("正在调用 AI…", "", 0, 0, self)
        self.progress.setWindowTitle("AI 生成中")
        self.progress.setCancelButton(None)
        self.progress.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress.setMinimumDuration(0)
        self.progress.show()
        QApplication.processEvents()

        def task() -> str:
            content = self.content
            response = ""
            for step in steps:
                call = str(step.get("call") or "").lower()
                if call == "fs.collect":
                    content = self._collect()
                elif call == "ai.vision":
                    template = str(prompts.get(str(step.get("prompt") or "image_to_map"), ""))
                    prompt = ai_client.render_prompt(
                        template,
                        count=len(self.pictures),
                        names="、".join(Path(path).name for path in self.files),
                    )
                    response = ai_client.call_vision(provider, vision_key, prompt, self.pictures)
                elif call == "ai.chat":
                    template = str(prompts.get(str(step.get("prompt") or "files_to_map"), ""))
                    prompt = ai_client.render_prompt(template, content=content)
                    response = ai_client.call_text(text_url, text_model, text_key, prompt)
                elif call == "http.request":
                    response = ai_client.http_request(
                        str(step.get("url") or ""),
                        method=str(step.get("method") or "GET"),
                        headers=step.get("headers") or {},
                        body=step.get("body"),
                    )
                elif call == "template.render":
                    template = str(step.get("template") or "")
                    for key, value in (step.get("values") or {}).items():
                        template = template.replace("{" + str(key) + "}", str(value))
                    response = template
                elif call in ("doc.from_tree", "doc.from_tree_json"):
                    self.response = response
                else:
                    raise ai_client.AIError(f"未知工作流步骤：{call}")
            return response

        self.worker = _WorkflowWorker(task, self)
        self.worker.done.connect(self._done)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _collect(self) -> str:
        if self.input_type == "images":
            if not self.pictures:
                raise ai_client.AIError("没有选择图片")
            self.content = ""
            return ""
        if self.input_type == "files":
            self.summaries = [ai_client.file_summary(path) for path in self.files]
        elif self.input_type == "folder":
            if not self.folder:
                raise ai_client.AIError("没有选择文件夹")
            paths = ai_client.iter_folder_files(self.folder)
            if not paths:
                raise ai_client.AIError("文件夹中没有可读取的文档")
            summaries = []
            errors = []
            for path in paths:
                try:
                    summaries.append(ai_client.file_summary(path))
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{path.name}: {exc}")
            if not summaries:
                raise ai_client.AIError("没有文件读取成功：" + "; ".join(errors[:5]))
            self.summaries = summaries
            self.content = ai_client.pack_files(summaries)
            return f"文件夹：{self.folder}\n\n{self.content}"
        else:
            raise ai_client.AIError("没有输入文件")
        self.content = ai_client.pack_files(self.summaries)
        return self.content

    def _done(self, text: str) -> None:
        self._finish_progress()
        try:
            doc = ai_client.make_document(text)
        except Exception as exc:  # noqa: BLE001
            self._failed(str(exc))
            return
        self._save_and_open(doc)

    def _failed(self, message: str) -> None:
        self._finish_progress()
        self.status.setText("生成失败")
        QMessageBox.warning(self, "AI 生成失败", message)

    def _finish_progress(self) -> None:
        if self.progress is not None:
            self.progress.close()
            self.progress = None
        self.run_button.setEnabled(True)

    def _save_and_open(self, doc: MapDocument) -> None:
        title = doc.title or "AI 导图"
        safe = "".join(ch for ch in title if ch not in '\\/:*?"<>|') or "AI 导图"
        path, _ = QFileDialog.getSaveFileName(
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
                self, "AI 生成中", "请求仍在进行，确定关闭吗？"
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        super().closeEvent(event)

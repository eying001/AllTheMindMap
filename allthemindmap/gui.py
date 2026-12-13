"""PySide6 图形界面：矢量预览、节点选中、颜色编辑与格式导出。"""
from __future__ import annotations

import json
import sys
import time
import zipfile
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt, QPointF, QSettings, QItemSelectionModel, QUrl
from PySide6.QtGui import (
    QAction, QActionGroup, QColor, QDesktopServices, QImage, QKeySequence,
    QPainter, QPen, QShortcut,
)
from PySide6.QtWidgets import QRubberBand
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QGraphicsItem, QGraphicsRectItem,
    QGraphicsScene, QGraphicsView, QHeaderView,
    QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter,
    QStatusBar, QTabWidget, QTableWidget, QTableWidgetItem, QTextBrowser, QToolBar,
    QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget,
)

from . import __version__, editing, fonts, images
from .i18n import translation_manager
from .layout import LayoutResult
from .model import MapDocument, MindNode
from .plugins import plugin_manager
from .registry import WRITABLE, file_filter, read_document, write_document
from .svg_render import render_svg


class MindMapView(QGraphicsView):
    """支持滚轮缩放、拖拽平移、节点拖动与点击选中的矢量画布。"""

    def __init__(self, owner: "MainWindow") -> None:
        super().__init__()
        self.owner = owner
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.mouse_mode = "select"
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._press_pos: QPointF | None = None
        self._drag_node = None
        self._drag_start_scene: QPointF | None = None
        self._drag_offset = (0.0, 0.0)
        self._drag_snapshot = None
        self._drag_moved = False
        self._last_drag_refresh = 0.0
        self._rubber_band: QRubberBand | None = None
        self._rubber_origin: QPointF | None = None
        self._resize_node = None
        self._resize_handle = ""
        self._resize_start_scene: QPointF | None = None
        self._resize_size = (0.0, 0.0)
        self._resize_rect = (0.0, 0.0, 0.0, 0.0)
        self._resize_offsets = (0.0, 0.0)
        self._resize_snapshot = None
        self.setAcceptDrops(True)

    def set_mouse_mode(self, mode: str) -> None:
        self.mouse_mode = "hand" if mode == "hand" else "select"
        if self.mouse_mode == "hand":
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.owner.statusBar().showMessage(
            "手形模式：拖动画布移动视图" if self.mouse_mode == "hand"
            else "选择模式：拖背景框选，拖节点移动，拖选中框调整大小"
        )

    # ------------------------------ 命中测试 ------------------------------
    def node_at(self, scene_pos: QPointF):
        result = self.owner.layout_result
        if result is None:
            return None
        for item in reversed(result.nodes):
            x, y, w, h = item.rect
            if x <= scene_pos.x() <= x + w and y <= scene_pos.y() <= y + h:
                return item.node
        return None

    # ------------------------------ 鼠标交互 ------------------------------
    def _selected_laid(self):
        if self.owner.doc is None or not self.owner.selected_id:
            return None
        if self.owner.layout_result is None:
            return None
        return self.owner.layout_result.by_id.get(self.owner.selected_id)

    def _resize_handle_at(self, scene_pos: QPointF) -> str:
        laid = self._selected_laid()
        if laid is None:
            return ""
        x, y, w, h = laid.rect
        edge = 8.0
        nx = (scene_pos.x() - x) / max(1.0, w)
        ny = (scene_pos.y() - y) / max(1.0, h)
        inside = -edge <= scene_pos.x() - x <= w + edge and -edge <= scene_pos.y() - y <= h + edge
        if not inside:
            return ""
        left = abs(scene_pos.x() - x) <= edge
        right = abs(scene_pos.x() - (x + w)) <= edge
        top = abs(scene_pos.y() - y) <= edge
        bottom = abs(scene_pos.y() - (y + h)) <= edge
        if left and top:
            return "lt"
        if right and top:
            return "rt"
        if left and bottom:
            return "lb"
        if right and bottom:
            return "rb"
        if left:
            return "l"
        if right:
            return "r"
        if top:
            return "t"
        if bottom:
            return "b"
        return ""

    def _begin_rubber_band(self, viewport_pos: QPointF) -> None:
        if self._rubber_band is None:
            self._rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self._rubber_origin = viewport_pos
        self._rubber_band.setGeometry(QRectF(viewport_pos, viewport_pos).toRect())
        self._rubber_band.show()

    def _finish_rubber_band(self) -> None:
        if self._rubber_band is None or self._rubber_origin is None:
            return
        rect = self._rubber_band.geometry()
        self._rubber_band.hide()
        self._rubber_origin = None
        if self.owner.layout_result is None:
            return
        top_left = self.mapToScene(rect.topLeft())
        bottom_right = self.mapToScene(rect.bottomRight())
        area = QRectF(top_left, bottom_right).normalized()
        hits = []
        for item in self.owner.layout_result.nodes:
            if area.intersects(QRectF(*item.rect)):
                hits.append(item.node)
        if not hits:
            self.owner.clear_selection()
            return
        for index, node in enumerate(hits):
            self.owner.select_node(node, additive=index > 0)
        self.owner.statusBar().showMessage(f"框选了 {len(hits)} 个节点")

    def mousePressEvent(self, event) -> None:
        self._press_pos = event.position()
        additive = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if self.mouse_mode == "hand":
            super().mousePressEvent(event)
            return
        if event.button() == Qt.MouseButton.LeftButton and self.owner.doc is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            handle = self._resize_handle_at(scene_pos)
            if handle and not additive:
                laid = self._selected_laid()
                if laid is not None:
                    self._resize_node = laid.node
                    self._resize_handle = handle
                    self._resize_start_scene = scene_pos
                    self._resize_size = (laid.w, laid.h)
                    self._resize_rect = laid.rect
                    self._resize_offsets = (float(laid.node.offset_x or 0.0),
                                            float(laid.node.offset_y or 0.0))
                    self._resize_snapshot = deepcopy(self.owner.doc)
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor
                                   if handle in {"lt", "rb"} else
                                   Qt.CursorShape.SizeBDiagCursor
                                   if handle in {"rt", "lb"} else
                                   Qt.CursorShape.SizeHorCursor
                                   if handle in {"l", "r"} else Qt.CursorShape.SizeVerCursor)
                    return
            node = self.node_at(scene_pos)
            if node is not None:
                if additive:
                    self.owner.select_node(node, additive=True)
                    return
                self._drag_node = node
                self._drag_start_scene = scene_pos
                self._drag_offset = (float(node.offset_x or 0.0),
                                     float(node.offset_y or 0.0))
                self._drag_snapshot = deepcopy(self.owner.doc)
                self._drag_moved = False
                self._last_drag_refresh = 0.0
                self.owner.select_node(node)
                return
            if not additive:
                self.owner.clear_selection()
            self._begin_rubber_band(event.position())
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_node is not None and self._resize_start_scene is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            delta = scene_pos - self._resize_start_scene
            if abs(delta.x()) < 1.0 and abs(delta.y()) < 1.0:
                return
            start_x, start_y, start_w, start_h = self._resize_rect
            width, height = self._resize_size
            # 锚定对边：拖动右边时左边不动，拖左边时右边不动。
            if "l" in self._resize_handle:
                width -= delta.x()
            if "r" in self._resize_handle:
                width += delta.x()
            if "t" in self._resize_handle:
                height -= delta.y()
            if "b" in self._resize_handle:
                height += delta.y()
            width = max(40.0, width)
            height = max(30.0, height)
            if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier
                    and self._resize_handle in {"lt", "rt", "lb", "rb"}):
                ratio = start_w / max(1.0, start_h)
                if abs(width - start_w) >= abs((height - start_h) * ratio):
                    height = width / ratio
                else:
                    width = height * ratio
                if width < 40.0:
                    width = 40.0
                    height = width / ratio
                if height < 30.0:
                    height = 30.0
                    width = height * ratio
            node = self._resize_node
            params = dict(node.shape_params or {})
            params["width"] = width
            params["height"] = height
            node.shape_params = params
            self.owner.refresh_scene()

            # 自动布局可能重新居中节点；用偏移量把未拖动的对边钉住，
            # 这样鼠标下的那条边会准确跟随指针。
            laid = (self.owner.layout_result.by_id.get(node.id)
                    if self.owner.layout_result is not None else None)
            if laid is not None:
                nx, ny, nw, nh = laid.rect
                adjust_x = adjust_y = 0.0
                if "r" in self._resize_handle:
                    adjust_x = start_x - nx
                elif "l" in self._resize_handle:
                    adjust_x = (start_x + start_w) - (nx + nw)
                if "b" in self._resize_handle:
                    adjust_y = start_y - ny
                elif "t" in self._resize_handle:
                    adjust_y = (start_y + start_h) - (ny + nh)
                if abs(adjust_x) > 0.01 or abs(adjust_y) > 0.01:
                    node.offset_x = float(node.offset_x or 0.0) + adjust_x
                    node.offset_y = float(node.offset_y or 0.0) + adjust_y
                    self.owner.refresh_scene()
            return
        if self._rubber_band is not None and self._rubber_origin is not None:
            rect = QRectF(self._rubber_origin, event.position()).normalized()
            self._rubber_band.setGeometry(rect.toRect())
            return
        if self._drag_node is not None and self._drag_start_scene is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            delta = scene_pos - self._drag_start_scene
            if abs(delta.x()) + abs(delta.y()) > 2:
                self._drag_moved = True
            self._drag_node.offset_x = self._drag_offset[0] + delta.x()
            self._drag_node.offset_y = self._drag_offset[1] + delta.y()
            now = time.monotonic()
            # 节流重绘，拖动大图时不至于卡顿；松手时再保证一次最终重绘
            if now - self._last_drag_refresh > 0.03:
                self._last_drag_refresh = now
                self.owner.refresh_scene()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_node is not None:
            node = self._resize_node
            self._resize_node = None
            self._resize_start_scene = None
            self._resize_handle = ""
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if self._resize_snapshot is not None:
                self.owner._push_undo(self._resize_snapshot)
            self._resize_snapshot = None
            self.owner.modified = True
            self.owner.refresh_scene()
            self.owner.statusBar().showMessage(f"已调整节点大小：{node.title}")
            return
        if self._rubber_band is not None and self._rubber_origin is not None:
            self._finish_rubber_band()
            return
        if self._drag_node is not None:
            node = self._drag_node
            if self._drag_moved:
                self.owner._push_undo(self._drag_snapshot)
                self.owner.modified = True
                self.owner.refresh_scene()
                self.owner.statusBar().showMessage(f"已移动节点：{node.title}")
            else:
                self.owner.select_node(node)
            self._drag_node = None
            self._drag_snapshot = None
            self._drag_moved = False
            self._press_pos = None
            return
        if (self._press_pos is not None and event.button() == Qt.MouseButton.LeftButton
                and (event.position() - self._press_pos).manhattanLength() < 5):
            scene_pos = self.mapToScene(event.position().toPoint())
            additive = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self.owner.select_at(scene_pos, additive=additive)
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        factor = 1.18 if event.angleDelta().y() > 0 else 1 / 1.18
        self.scale(factor, factor)

    def mouseDoubleClickEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        layout_result = self.owner.layout_result
        if layout_result is not None:
            for item in reversed(layout_result.nodes):
                x, y, w, h = item.rect
                if x <= scene_pos.x() <= x + w and y <= scene_pos.y() <= y + h:
                    self.owner.rename_node(item.node)
                    return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.pos())
        node = self.node_at(scene_pos)
        owner = self.owner
        if node is not None:
            if node.id not in owner.selected_ids:
                owner.select_node(node)
            menu = owner.build_node_context_menu(node)
        else:
            menu = owner.build_background_context_menu()
        menu.exec(event.globalPos())

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.isLocalFile()]
        if paths:
            self.owner.open_dropped_paths(paths)
        event.acceptProposedAction()


class PluginDropArea(QLabel):
    """插件窗口中的拖放安装区域。"""

    def __init__(self, dialog: "PluginDialog") -> None:
        super().__init__("把 .atmmp 插件包拖到这里安装，或点击下方“安装插件…”")
        self.dialog = dialog
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(66)
        self.setStyleSheet(
            "QLabel{border:2px dashed #94A3B8;border-radius:8px;"
            "padding:12px;color:#475569;background:#F8FAFC;}"
        )

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() and any(
            url.toLocalFile().lower().endswith(".atmmp")
            for url in event.mimeData().urls() if url.isLocalFile()
        ):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".atmmp"):
                self.dialog.install_plugin(url.toLocalFile())
                break
        event.acceptProposedAction()


def plugin_readme(plugin) -> str:
    """读取插件包内的 README.md；没有 Markdown 时返回空串。"""
    source = Path(getattr(plugin, "source", "") or "")
    if not source.exists():
        return ""
    try:
        if source.is_dir():
            candidates = [source / "README.md", source / "readme.md"]
            candidates.extend(sorted(source.glob("*.md")))
            for item in candidates:
                if item.is_file():
                    return item.read_text(encoding="utf-8-sig", errors="replace")
            return ""
        if zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as archive:
                names = archive.namelist()
                preferred = ["README.md", "readme.md"]
                for name in preferred:
                    if name in names:
                        return archive.read(name).decode("utf-8-sig", errors="replace")
                for name in names:
                    if name.lower().endswith(".md"):
                        return archive.read(name).decode("utf-8-sig", errors="replace")
    except (OSError, zipfile.BadZipFile, KeyError):
        return ""
    return ""


class PluginDetailDialog(QDialog):
    """插件详情：显示插件包自带的 Markdown 说明。"""

    def __init__(self, plugin, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"插件详情 - {plugin.name}")
        self.resize(720, 560)
        layout = QVBoxLayout(self)
        header = QLabel(
            f"<b>{plugin.name}</b> &nbsp; v{getattr(plugin, 'version', '')} "
            f"&nbsp; <span style='color:#64748B'>{getattr(plugin, 'kind', '')}</span>"
        )
        header.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(header)
        browser = QTextBrowser(self)
        browser.setOpenExternalLinks(False)
        text = plugin_readme(plugin).strip()
        if text:
            if hasattr(browser, "setMarkdown"):
                browser.setMarkdown(text)
            else:
                browser.setPlainText(text)
        else:
            browser.setPlainText("插件功能未知")
        layout.addWidget(browser, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class PluginDialog(QDialog):
    """查看插件、加载错误，并临时启用/禁用插件。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("插件管理")
        self.resize(920, 460)
        self.reload_requested = False
        self._populating = False

        layout = QVBoxLayout(self)
        self.drop_area = PluginDropArea(self)
        layout.addWidget(self.drop_area)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.table = QTableWidget(0, 7, self)
        self.table.setHorizontalHeaderLabels(
            ["启用", "名称", "类型", "版本", "说明", "扩展名/优先级", "来源"]
        )
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self.on_item_changed)
        layout.addWidget(self.table)

        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        install_button = QPushButton("安装插件…", self)
        open_folder_button = QPushButton("打开插件文件夹", self)
        self.uninstall_button = QPushButton("卸载选中插件", self)
        self.uninstall_button.setEnabled(False)
        self.detail_button = QPushButton("插件详情…", self)
        self.detail_button.setEnabled(False)
        reload_button = QPushButton("重新加载插件", self)
        buttons.addButton(install_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(open_folder_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.detail_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.uninstall_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(reload_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        install_button.clicked.connect(self.choose_plugin)
        open_folder_button.clicked.connect(self.open_plugin_folder)
        self.detail_button.clicked.connect(self.open_detail)
        self.table.cellDoubleClicked.connect(lambda *_: self.open_detail())
        self.uninstall_button.clicked.connect(self.uninstall_selected_plugin)
        reload_button.clicked.connect(self.reload_plugins)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(buttons)
        self.populate()

    def populate(self) -> None:
        self._populating = True
        rows = plugin_manager.snapshot()
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            flag = QTableWidgetItem()
            flag.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            flag.setCheckState(
                Qt.CheckState.Checked if row["enabled"] == "true" else Qt.CheckState.Unchecked
            )
            self.table.setItem(row_index, 0, flag)
            for column, key in enumerate(
                ("name", "kind", "version", "description", "detail", "source"), start=1
            ):
                self.table.setItem(row_index, column, QTableWidgetItem(row[key]))
        errors = plugin_manager.errors
        self.error_label.setText(
            "加载错误：" + "；".join(errors) if errors else "没有加载错误。"
        )
        self._populating = False
        self.uninstall_button.setEnabled(False)
        self.detail_button.setEnabled(False)

    def _selection_changed(self) -> None:
        row = self.table.currentRow()
        has_selection = row >= 0 and self.table.item(row, 1) is not None
        self.uninstall_button.setEnabled(has_selection)
        self.detail_button.setEnabled(has_selection)

    def open_detail(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        name_item = self.table.item(row, 1)
        if name_item is None:
            return
        plugin = plugin_manager.find(name_item.text())
        if plugin is None:
            QMessageBox.warning(self, "插件详情", f"未找到插件：{name_item.text()}")
            return
        PluginDetailDialog(plugin, self).exec()

    def open_plugin_folder(self) -> None:
        folders = plugin_manager.plugin_dirs()
        if not folders:
            QMessageBox.information(self, "插件文件夹", "没有可用的插件目录。")
            return
        folder = folders[0]
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "插件文件夹", f"无法创建目录：{exc}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            QMessageBox.warning(self, "插件文件夹", f"无法打开：{folder}")

    def uninstall_selected_plugin(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        name_item = self.table.item(row, 1)
        if name_item is None:
            return
        name = name_item.text()
        plugin = plugin_manager.find(name)
        if plugin is None:
            QMessageBox.warning(self, "卸载插件", f"未找到插件：{name}")
            return
        source = Path(plugin.source).resolve() if plugin.source else None
        managed = (plugin_manager.plugin_dirs()[0]).resolve()
        allowed = False
        if source is not None:
            try:
                source.relative_to(managed)
                allowed = True
            except ValueError:
                allowed = False
        if not allowed:
            QMessageBox.information(
                self, "无法卸载",
                "该插件来自示例或外部插件目录，插件管理只能卸载主插件目录中的插件。\n"
                f"来源：{source or '未知'}",
            )
            return
        answer = QMessageBox.question(
            self, "卸载插件",
            f"确定卸载“{name}”吗？\n\n将删除：{source}\n"
            "删除后相关格式/主题/菜单会立即消失。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            plugin_manager.uninstall(name)
            settings = QSettings("AllTheMindMap", "AllTheMindMap")
            raw = settings.value("plugins/disabled", [])
            disabled = [str(value) for value in raw] if isinstance(raw, (list, tuple)) else []
            settings.setValue("plugins/disabled", [value for value in disabled if value != name])
            plugin_manager.load_all(force=True)
            apply_disabled_plugins()
            self.populate()
            self.reload_requested = True
            self.status_label.setText(f"已卸载：{name}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "卸载失败", f"{type(exc).__name__}: {exc}")

    def on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._populating or item.column() != 0:
            return
        name_item = self.table.item(item.row(), 1)
        if name_item is None:
            return
        name = name_item.text()
        enabled = item.checkState() == Qt.CheckState.Checked
        plugin_manager.set_enabled(name, enabled)

        settings = QSettings("AllTheMindMap", "AllTheMindMap")
        raw = settings.value("plugins/disabled", [])
        disabled = [str(value) for value in raw] if isinstance(raw, (list, tuple)) else []
        if enabled:
            disabled = [value for value in disabled if value != name]
        elif name not in disabled:
            disabled.append(name)
        settings.setValue("plugins/disabled", disabled)
        self.reload_requested = True

    def choose_plugin(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择插件",
            "",
            "AllTheMindMap 插件 (*.atmmp);;所有文件 (*.*)",
        )
        if path:
            self.install_plugin(path)

    def install_plugin(self, path: str) -> None:
        """校验、安装并立即加载一个 .atmmp 插件包。"""
        try:
            from .plugins.js_plugins import load_atmmp_plugin

            plugin = load_atmmp_plugin(path, plugin_manager)
            target = plugin_manager.target_path(plugin.name, ".atmmp")
            overwrite = False
            if target.exists():
                answer = QMessageBox.question(
                    self, "插件已存在",
                    f"插件“{plugin.name}”已安装，是否覆盖？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                overwrite = True
            installed, installed_plugin = plugin_manager.install(path, overwrite=overwrite)
            apply_disabled_plugins()
            self.populate()
            self.reload_requested = True
            self.status_label.setText(
                f"已安装并加载：{installed_plugin.name} → {installed}"
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "插件安装失败", f"{type(exc).__name__}: {exc}")
            self.status_label.setText(f"安装失败：{exc}")

    def reload_plugins(self) -> None:
        plugin_manager.load_all(force=True)
        apply_disabled_plugins()
        self.populate()
        self.reload_requested = True


def apply_disabled_plugins() -> None:
    """把用户禁用的插件状态应用到全局插件管理器。"""
    settings = QSettings("AllTheMindMap", "AllTheMindMap")
    raw = settings.value("plugins/disabled", [])
    names = [str(value) for value in raw] if isinstance(raw, (list, tuple)) else []
    for name in names:
        plugin_manager.set_enabled(name, False)



class OutlineTree(QTreeWidget):
    """左侧大纲：支持把节点及其整个子树拖到另一个节点下面。"""

    def __init__(self, owner: "MainWindow") -> None:
        super().__init__(owner)
        self.owner = owner
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    def dropEvent(self, event) -> None:
        target_item = self.itemAt(event.position().toPoint())
        selected = self.selectedItems()
        if not selected:
            return
        source_item = selected[0]
        source_id = str(source_item.data(0, Qt.ItemDataRole.UserRole + 1))
        doc = self.owner.doc
        if doc is None:
            return
        source = doc.find(source_id)
        if source is None or source is doc.root:
            event.ignore()
            return
        target = doc.root
        if target_item is not None:
            target_id = str(target_item.data(0, Qt.ItemDataRole.UserRole + 1))
            target = doc.find(target_id) or doc.root
        if target is source or source in list(target.walk()):
            event.ignore()
            return
        self.owner._push_undo()
        if not editing.move_under(doc, source, target):
            event.ignore()
            return
        self.owner.modified = True
        self.owner.populate_tree()
        self.owner.refresh_scene()
        self.owner.select_node(source)
        self.owner.statusBar().showMessage(
            f"已将「{source.title}」移动到「{target.title}」下面"
        )
        event.acceptProposedAction()


class DocumentTab(QWidget):
    """一个打开文件的独立工作区：画布、大纲、撤销栈与文档状态。"""

    def __init__(self, owner: "MainWindow") -> None:
        super().__init__()
        self.owner = owner
        self.doc = None
        self.layout_result = None
        self.current_path = ""
        self.selected_id = ""
        self.selected_ids: set[str] = set()
        self.modified = False
        #: 新建文档的默认保存格式（新建空白导图为 opml）
        self.default_format = "opml"
        self.undo_stack: list = []
        self.redo_stack: list = []
        self.highlights: list[QGraphicsRectItem] = []
        self.svg_renderer: QSvgRenderer | None = None

        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor("#FAFBFD"))
        self.view = MindMapView(owner)
        self.view.setScene(self.scene)
        self.tree = OutlineTree(owner)
        self.tree.setHeaderLabels(["主题", "ID"])
        self.tree.setColumnWidth(0, 175)
        self.tree.setColumnWidth(1, 72)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.itemClicked.connect(owner.on_tree_clicked)
        self.tree.itemChanged.connect(owner.on_tree_item_changed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(owner.on_tree_context_menu)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        left = QWidget(splitter)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(6, 6, 0, 6)
        left_layout.addWidget(QLabel("主题大纲（点击定位，拖拽调整父子层级）"))
        left_layout.addWidget(self.tree)
        splitter.addWidget(left)
        splitter.addWidget(self.view)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 900])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"AllTheMindMap - 多格式思维导图转换器 v{__version__}")
        self.resize(1250, 820)
        fonts.ensure_bundled_font()
        self._updating_tree = False
        self._suppress_undo = False
        self.current_mouse_mode = "select"
        apply_disabled_plugins()
        if getattr(plugin_manager, "js_deferred", False):
            plugin_manager.load_all(force=True)
            apply_disabled_plugins()
        self._build_ui()
        self.setAcceptDrops(True)
        self.statusBar().showMessage("欢迎使用！可打开文件，或将思维导图文件拖入窗口。")
        translation_manager.apply_locale(translation_manager.resolve_locale())
        translation_manager.retranslate_widget(self)
        app = QApplication.instance()
        if app is not None:
            translation_manager.install_event_filter(app)

    # ------------------------------ 当前选项卡状态 ------------------------------
    def _current_tab(self) -> "DocumentTab | None":
        tabs = getattr(self, "tabs", None)
        if tabs is None or tabs.count() == 0:
            return None
        return tabs.currentWidget()

    @property
    def doc(self):
        tab = self._current_tab()
        return tab.doc if tab is not None else None

    @doc.setter
    def doc(self, value) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.doc = value

    @property
    def layout_result(self):
        tab = self._current_tab()
        return tab.layout_result if tab is not None else None

    @layout_result.setter
    def layout_result(self, value) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.layout_result = value

    @property
    def current_path(self) -> str:
        tab = self._current_tab()
        return tab.current_path if tab is not None else ""

    @current_path.setter
    def current_path(self, value: str) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.current_path = value or ""
            self._update_tab_title(tab)

    @property
    def selected_id(self) -> str:
        tab = self._current_tab()
        return tab.selected_id if tab is not None else ""

    @selected_id.setter
    def selected_id(self, value: str) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.selected_id = value or ""

    @property
    def selected_ids(self) -> set[str]:
        tab = self._current_tab()
        return tab.selected_ids if tab is not None else set()

    @selected_ids.setter
    def selected_ids(self, value) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.selected_ids = {str(item) for item in value}

    @property
    def modified(self) -> bool:
        tab = self._current_tab()
        return bool(tab.modified) if tab is not None else False

    @modified.setter
    def modified(self, value: bool) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.modified = bool(value)
            self._update_tab_title(tab)

    @property
    def undo_stack(self) -> list:
        tab = self._current_tab()
        return tab.undo_stack if tab is not None else []

    @undo_stack.setter
    def undo_stack(self, value: list) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.undo_stack = value

    @property
    def redo_stack(self) -> list:
        tab = self._current_tab()
        return tab.redo_stack if tab is not None else []

    @redo_stack.setter
    def redo_stack(self, value: list) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.redo_stack = value

    @property
    def scene(self):
        tab = self._current_tab()
        return tab.scene if tab is not None else None

    @property
    def view(self):
        tab = self._current_tab()
        return tab.view if tab is not None else None

    @property
    def tree(self):
        tab = self._current_tab()
        return tab.tree if tab is not None else None

    @property
    def svg_renderer(self):
        tab = self._current_tab()
        return tab.svg_renderer if tab is not None else None

    @svg_renderer.setter
    def svg_renderer(self, value) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.svg_renderer = value

    def _update_tab_title(self, tab: "DocumentTab | None" = None) -> None:
        tab = tab or self._current_tab()
        if tab is None or getattr(self, "tabs", None) is None:
            return
        index = self.tabs.indexOf(tab)
        if index < 0:
            return
        name = Path(tab.current_path).name if tab.current_path else "未命名"
        display = f"* {name}" if tab.modified else name
        self.tabs.setTabText(index, display)
        tip = tab.current_path or "尚未保存的导图"
        self.tabs.setTabToolTip(index, f"{tip}（未保存）" if tab.modified else tip)
        if tab is self._current_tab():
            # 星号只放在选项卡上；窗口标题保持软件名 + 文件名，不放未保存标记
            self.setWindowTitle(f"AllTheMindMap - {name}")

    def _on_tab_changed(self, index: int) -> None:
        if index < 0:
            self.setWindowTitle(
                f"AllTheMindMap - 多格式思维导图转换器 v{__version__}"
            )
            self.sync_editor_actions()
            if getattr(self, "empty_hint", None) is not None:
                self.empty_hint.setGeometry(self.tabs.rect())
                self.empty_hint.show()
                self.empty_hint.raise_()
            return
        if getattr(self, "empty_hint", None) is not None:
            self.empty_hint.hide()
        tab = self.tabs.widget(index)
        self._update_tab_title(tab)
        self._sync_font_combo()
        self.sync_editor_actions()
        if tab is not None and tab.doc is not None:
            name = Path(tab.current_path).name if tab.current_path else "未命名"
            self.statusBar().showMessage(
                f"当前文件: {name} · {tab.doc.node_count} 个主题"
            )

    def _new_tab(self) -> "DocumentTab":
        tab = DocumentTab(self)
        if getattr(self, "empty_hint", None) is not None:
            self.empty_hint.hide()
        index = self.tabs.addTab(tab, "未命名")
        self.tabs.setCurrentIndex(index)
        tab.view.set_mouse_mode(getattr(self, "current_mouse_mode", "select"))
        self._update_tab_title(tab)
        return tab

    def _confirm_close(self, tab: "DocumentTab") -> bool:
        if tab is None or not tab.modified:
            return True
        from .preferences_gui import pref

        if not bool(pref("confirm_close", True)):
            return True
        self.tabs.setCurrentWidget(tab)
        name = Path(tab.current_path).name if tab.current_path else "未命名导图"
        answer = QMessageBox.question(
            self, "关闭文件",
            f"“{name}”有未保存的修改，是否保存？",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            self.action_save()
            return not tab.modified
        return True

    def close_current_tab(self) -> None:
        self.close_tab(self.tabs.currentIndex())

    def _tab_context_menu(self, pos) -> None:
        index = self.tabs.tabBar().tabAt(pos)
        menu = QMenu(self)
        if index >= 0:
            menu.addAction("关闭当前标签", lambda: self.close_tab(index))
            menu.addAction("关闭其他标签", lambda: self.close_other_tabs(index))
            menu.addAction("关闭全部标签", self.close_all_tabs)
            menu.addSeparator()
        menu.addAction("新建空白导图", self.new_document)
        menu.addAction("打开文件…", self.action_open)
        menu.exec(self.tabs.mapToGlobal(pos))

    def close_other_tabs(self, keep_index: int) -> None:
        for index in reversed([i for i in range(self.tabs.count()) if i != keep_index]):
            if not self.close_tab(index):
                return

    def close_all_tabs(self) -> None:
        for index in reversed(range(self.tabs.count())):
            if not self.close_tab(index):
                return

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if getattr(self, "empty_hint", None) is not None:
            self.empty_hint.setGeometry(self.tabs.rect())

    def close_tab(self, index: int) -> bool:
        tab = self.tabs.widget(index)
        if tab is None or not self._confirm_close(tab):
            return False
        self.tabs.removeTab(index)
        tab.deleteLater()
        if self.tabs.count() == 0:
            self.statusBar().showMessage("所有选项卡已关闭 · Ctrl+N 新建或 Ctrl+O 打开文件")
        return True

    def refresh_all_tabs(self) -> None:
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            if tab is not None and tab.doc is not None:
                self._render_tab(tab)

    def _populate_font_combo(self) -> None:
        self._updating_font = True
        try:
            self.font_combo.clear()
            builtin = fonts.bundled_family()
            self.font_combo.addItem("跟随主题 / 默认", "")
            self.font_combo.addItem(f"内置 · {builtin}", builtin)
            for family in fonts.available_families():
                if family == builtin:
                    continue
                self.font_combo.addItem(family, family)
        finally:
            self._updating_font = False

    def _sync_font_combo(self) -> None:
        if not hasattr(self, "font_combo"):
            return
        doc = self.doc
        requested = str(doc.meta.get("font_family") or "") if doc is not None else ""
        builtin = fonts.bundled_family()
        target = requested or ""
        index = self.font_combo.findData(target)
        if index < 0:
            self.font_combo.addItem(f"{requested}（本机缺失）", requested)
            index = self.font_combo.count() - 1
        self._updating_font = True
        try:
            self.font_combo.setCurrentIndex(max(0, index))
        finally:
            self._updating_font = False

    def _font_changed(self, index: int) -> None:
        if self._updating_font or index < 0 or self.doc is None:
            return
        family = str(self.font_combo.itemData(index) or "")
        current = str(self.doc.meta.get("font_family") or "")
        if family == current:
            return
        self._push_undo()
        if not family:
            self.doc.meta.pop("font_family", None)
            display = "跟随主题"
        else:
            self.doc.meta["font_family"] = family
            display = fonts.resolve_family(family)
        self.modified = True
        self.refresh_scene()
        self.statusBar().showMessage(f"已切换导图字体：{display}")

    def _build_ui(self) -> None:
        toolbar = QToolBar("主工具栏")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        actions = [
            ("新建", "Ctrl+N", self.new_document),
            ("打开", "Ctrl+O", self.action_open),
            ("撤销", "Ctrl+Z", self.undo),
            ("重做", "Ctrl+Y", self.redo),
            ("保存", "Ctrl+S", self.action_save),
            ("适应窗口", "Ctrl+0", self.action_fit),
            ("放大", "Ctrl++", self.action_zoom_in),
            ("缩小", "Ctrl+-", self.action_zoom_out),
        ]
        for text, shortcut, slot in actions:
            act = QAction(text, self)
            act.setShortcut(shortcut)
            act.triggered.connect(slot)
            toolbar.addAction(act)
            if text == "适应窗口":
                self.fit_action = act
        toolbar.addSeparator()
        self.mouse_mode_group = QActionGroup(self)
        self.select_mode_action = QAction("选择", self)
        self.select_mode_action.setCheckable(True)
        self.select_mode_action.setChecked(True)
        self.select_mode_action.setShortcut("Ctrl+V")
        self.select_mode_action.triggered.connect(lambda: self.set_mouse_mode("select"))
        self.hand_mode_action = QAction("手形", self)
        self.hand_mode_action.setCheckable(True)
        self.hand_mode_action.setShortcut("Ctrl+H")
        self.hand_mode_action.triggered.connect(lambda: self.set_mouse_mode("hand"))
        self.toggle_mode_action = QAction("切换鼠标模式", self)
        self.toggle_mode_action.setShortcut("Ctrl+M")
        self.toggle_mode_action.setToolTip("快捷键 Ctrl+M：在选择与手形之间快速切换")
        self.toggle_mode_action.triggered.connect(self.toggle_mouse_mode)
        self.mouse_mode_group.addAction(self.select_mode_action)
        self.mouse_mode_group.addAction(self.hand_mode_action)
        toolbar.addAction(self.select_mode_action)
        toolbar.addAction(self.hand_mode_action)
        toolbar.addAction(self.toggle_mode_action)
        toolbar.addSeparator()
        self.fill_button = QAction("填充颜色", self)
        self.fill_button.triggered.connect(lambda: self.edit_color("fill"))
        self.border_button = QAction("边框颜色", self)
        self.border_button.triggered.connect(lambda: self.edit_color("border"))
        reset = QAction("恢复默认配色", self)
        reset.triggered.connect(self.reset_colors)
        toolbar.addAction(self.fill_button)
        toolbar.addAction(self.border_button)
        toolbar.addAction(reset)
        toolbar.addSeparator()

        edit_actions = [
            ("添加子节点", "Ctrl+Tab", self.add_child),
            ("添加同级", "Ctrl+Space", self.add_sibling),
        ]
        for text, shortcut, slot in edit_actions:
            act = QAction(text, self)
            act.setShortcut(shortcut)
            act.triggered.connect(slot)
            toolbar.addAction(act)
        # 这些操作不再占工具栏，但保留快捷键
        for sequence, slot in (
            ("Ctrl+Shift+S", self.action_export),
            ("Ctrl+F2", self.rename_selected),
            ("Ctrl+Delete", self.delete_node),
            ("Ctrl+Up", lambda: self.move_node(-1)),
            ("Ctrl+Down", lambda: self.move_node(1)),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(slot)

        self.format_combo = QComboBox()
        self.format_combo.addItems([f for f in WRITABLE if f != "markdown"])
        from .preferences_gui import pref

        export_default = str(pref("export_format", "svg") or "svg")
        export_index = self.format_combo.findText(export_default)
        if export_index >= 0:
            self.format_combo.setCurrentIndex(export_index)
        toolbar.addWidget(QLabel("  导出格式:"))
        toolbar.addWidget(self.format_combo)
        quick = QAction("快速导出", self)
        quick.triggered.connect(self.action_export)
        toolbar.addAction(quick)

        font_bar = QToolBar("文本字体", self)
        font_bar.setMovable(False)
        font_bar.addWidget(QLabel("  文本字体:"))
        self._updating_font = False
        self.font_combo = QComboBox(self)
        self.font_combo.setMinimumWidth(240)
        self.font_combo.setMaxVisibleItems(30)
        self.font_combo.setToolTip("选择整张导图的文字字体；内置思源黑体随软件分发")
        self._populate_font_combo()
        self.font_combo.currentIndexChanged.connect(self._font_changed)
        font_bar.addWidget(self.font_combo)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, font_bar)

        self.tabs = QTabWidget(self)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._tab_context_menu)
        self.setCentralWidget(self.tabs)
        self.empty_hint = QLabel(
            "尚未打开文件\n\nCtrl+N 新建空白导图      Ctrl+O 打开文件", self.tabs
        )
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setStyleSheet("color: #8A94A6; font-size: 16px; background: #FAFBFD;")
        self.empty_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.empty_hint.hide()

        help_bar = QToolBar("说明")
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, help_bar)
        hint = QLabel("  拖入文件快速导入 · 滚轮缩放 · Ctrl+M 切换选择/手形 · Ctrl+Tab 添加子节点 · Ctrl+Space 新建同级 · Ctrl+Delete 删除 · Ctrl+0 适应窗口 · Ctrl+S 保存回原格式")
        help_bar.addWidget(hint)

        menu = self.menuBar().addMenu("文件")
        menu.addAction("新建空白导图", self.new_document)
        menu.addAction("打开…", self.action_open)
        close_tab_action = menu.addAction("关闭当前标签", self.close_current_tab)
        close_tab_action.setShortcut("Ctrl+W")
        menu.addAction("保存", self.action_save)
        menu.addAction("导出…", self.action_export)
        menu.addSeparator()
        menu.addAction("导出 PNG 图片…", self.action_export_png)
        menu.addAction("导出 JPG 图片…", self.action_export_jpg)
        menu.addSeparator()
        menu.addAction("退出", self.close)
        self.edit_menu = self.menuBar().addMenu("编辑")
        edit_menu = self.edit_menu
        edit_menu.addAction("撤销", self.undo)
        edit_menu.addAction("重做", self.redo)
        edit_menu.addSeparator()
        edit_menu.addAction("添加子节点", self.add_child)
        edit_menu.addAction("添加同级主题", self.add_sibling)
        edit_menu.addAction("重命名主题", self.rename_selected)
        edit_menu.addAction("删除主题", self.delete_node)
        edit_menu.addAction("上移", lambda: self.move_node(-1))
        edit_menu.addAction("下移", lambda: self.move_node(1))
        edit_menu.addSeparator()
        edit_menu.addAction("填充颜色", lambda: self.edit_color("fill"))
        edit_menu.addAction("边框颜色", lambda: self.edit_color("border"))
        edit_menu.addAction("恢复默认配色", self.reset_colors)
        edit_menu.addSeparator()
        self.shape_action = QAction("节点形状…", self)
        self.shape_action.setShortcut("Ctrl+Shift+F")
        self.shape_action.triggered.connect(self.edit_shape)
        edit_menu.addAction(self.shape_action)
        self.image_action = QAction("插入图片…", self)
        self.image_action.triggered.connect(self.insert_image)
        edit_menu.addAction(self.image_action)
        self.routing_menu = edit_menu.addMenu("连线方式")
        self.routing_group = QActionGroup(self)
        self.routing_group.setExclusive(True)
        self.routing_actions: dict[str, QAction] = {}
        for label, mode in (("贝塞尔曲线", "bezier"), ("直角折线", "orthogonal")):
            act = QAction(label, self, checkable=True)
            act.setData(mode)
            act.triggered.connect(lambda checked=False, m=mode: self.set_edge_routing(m))
            self.routing_group.addAction(act)
            self.routing_menu.addAction(act)
            self.routing_actions[mode] = act
        edit_menu.addSeparator()
        self.preferences_action = edit_menu.addAction("首选项…", self.open_preferences)
        self.plugin_menu = self.menuBar().addMenu("插件")
        self.plugin_menu.addAction("插件管理…", self.action_plugins)
        self.reload_action = self.plugin_menu.addAction("重新加载插件", self.reload_plugins)
        self._plugin_actions: list[QAction] = []
        self.sync_plugin_actions()
        about_menu = self.menuBar().addMenu("帮助")
        about_menu.addAction("检查更新…", self.check_updates)
        about_menu.addAction("关于…", self.action_about)
        self.setStatusBar(QStatusBar())
        # 启动时不创建空白选项卡，直接显示空状态页
        self._on_tab_changed(-1)
        self.empty_hint.setGeometry(self.tabs.rect())
        self.empty_hint.show()
        self.empty_hint.raise_()
        self.sync_editor_actions()

    # ------------------------------ 文件操作 ------------------------------

    def contextMenuEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.pos())
        node = self.node_at(scene_pos)
        owner = self.owner
        if node is not None:
            if node.id not in owner.selected_ids:
                owner.select_node(node)
            menu = owner.build_node_context_menu(node)
        else:
            menu = owner.build_background_context_menu()
        menu.exec(event.globalPos())

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        """拖入文件/文件夹：优先交给 AI 插件处理，否则按普通文件打开。"""
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.isLocalFile()]
        if paths:
            self.open_dropped_paths(paths)
        event.acceptProposedAction()

    def open_dropped_paths(self, paths: list[str]) -> None:
        if not paths:
            return
        # 插件包优先安装，不参与 AI 输入
        packages = [p for p in paths if p.lower().endswith(".atmmp")]
        if packages:
            for path in packages:
                self.install_plugin_file(path)
            return
        if self._try_ai_drop(paths):
            return
        for path in paths:
            if Path(path).is_dir():
                self.statusBar().showMessage("文件夹需要安装并启用 AI 插件后才能处理")
                continue
            self.open_file(path)

    def _try_ai_drop(self, paths: list[str]) -> bool:
        """把拖入的图片/文档/文件夹映射到 AI 工作流命令。"""
        if not plugin_manager.ai_enabled() and not any(
            p.name.startswith("AI 思维导图助手") for p in plugin_manager.plugins
        ):
            return False
        dirs = [p for p in paths if Path(p).is_dir()]
        images = [p for p in paths if Path(p).suffix.lower() in
                  {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}]
        normal_exts = {".opml", ".xmind", ".mm", ".mmap", ".xmmap",
                       ".mmat", ".xmmat", ".twdx", ".md", ".markdown",
                       ".nwk", ".newick", ".tre", ".tree", ".nhx", ".nexus"}
        documents = [p for p in paths if p not in images and p not in dirs
                     and Path(p).suffix.lower() not in normal_exts]
        candidates: list[tuple[object, str, dict]] = []
        for plugin, command_id, command in plugin_manager.workflow_entries():
            if not plugin.name.startswith("AI 思维导图助手"):
                continue
            input_type = str(command.get("input") or "none").lower()
            if dirs and input_type == "folder":
                candidates.append((plugin, command_id, command))
            elif images and input_type == "images" and not dirs:
                candidates.append((plugin, command_id, command))
            elif documents and input_type == "files" and not dirs:
                candidates.append((plugin, command_id, command))
        if not candidates:
            return False

        def run(plugin, command_id: str) -> None:
            plugin_manager.open_workflow(
                plugin, command_id, self,
                initial_files=images or documents or dirs,
                initial_folder=dirs[0] if dirs else "",
            )
            self.refresh_all_tabs()

        if len(candidates) == 1:
            plugin, command_id, _ = candidates[0]
            run(plugin, command_id)
            return True
        menu = QMenu(self)
        for plugin, command_id, command in candidates:
            title = str(command.get("title") or command_id)
            menu.addAction(title, lambda p=plugin, cid=command_id: run(p, cid))
        menu.exec(self.mapToGlobal(self.rect().center()))
        return True

    def install_plugin_file(self, path: str) -> None:
        dialog = PluginDialog(self)
        dialog.install_plugin(path)
        dialog.exec()
        if dialog.reload_requested:
            self.sync_plugin_actions()
            self.refresh_formats()
            self.refresh_all_tabs()

    def open_file(self, path: str) -> None:
        try:
            doc = read_document(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "打开失败", f"{type(exc).__name__}: {exc}")
            return
        if not doc.meta.get("font_family"):
            doc.meta["font_family"] = fonts.bundled_family()
        resolved = str(Path(path).resolve())
        # 同一文件已经打开时直接切到对应选项卡
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            if tab is not None and tab.current_path:
                try:
                    if str(Path(tab.current_path).resolve()) == resolved:
                        self.tabs.setCurrentIndex(index)
                        return
                except OSError:
                    pass
        tab = self._current_tab()
        if tab is None or tab.doc is not None or tab.current_path or tab.modified:
            tab = self._new_tab()
        else:
            self.tabs.setCurrentWidget(tab)
        self.doc = doc
        tab.default_format = Path(path).suffix.lstrip(".").lower() or "opml"
        self.current_path = path
        self.modified = False
        self.selected_id = ""
        self.selected_ids.clear()
        self.refresh_scene(fit=True)
        self.populate_tree()
        self._sync_font_combo()
        self.sync_editor_actions()
        self._update_tab_title(tab)
        self.statusBar().showMessage(
            f"已打开 {Path(path).name} · 来源格式: {doc.source_format} · 共 {doc.node_count} 个主题"
        )

    def action_open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开思维导图", "", file_filter())
        if path:
            self.open_file(path)

    def new_document(self) -> None:
        """新建空白树状图；默认格式、背景、字体与连线取自首选项。"""
        from .preferences_gui import pref

        tab = self._current_tab()
        if tab is None or tab.doc is not None or tab.current_path or tab.modified:
            tab = self._new_tab()
        fmt = str(pref("new_format", "opml") or "opml").lower()
        if fmt not in WRITABLE:
            fmt = "opml"
        tab.default_format = fmt
        self.doc = MapDocument(
            root=MindNode(title="中心主题"), title="未命名", source_format=fmt
        )
        font = str(pref("font", "") or "").strip() or fonts.bundled_family()
        self.doc.meta["font_family"] = font
        background = str(pref("background", "#FAFBFD") or "#FAFBFD")
        self.doc.meta["canvas_background"] = {"color": background}
        routing = str(pref("routing", "") or "")
        if routing in ("bezier", "orthogonal"):
            self.doc.meta["edge_routing"] = routing
        self.current_path = ""
        self.modified = True
        self.selected_id = ""
        self.refresh_scene(fit=True)
        self.populate_tree()
        self._sync_font_combo()
        self.select_node(self.doc.root)
        self._update_tab_title(tab)
        self.statusBar().showMessage(
            f"已新建空白导图 · 默认保存格式为 {fmt.upper()}"
        )

    def _save_new_document(self) -> bool:
        """保存尚未落盘的新建文档；默认使用该选项卡的 default_format（OPML）。"""
        if self.doc is None:
            return False
        tab = self._current_tab()
        default_format = str(getattr(tab, "default_format", "opml") or "opml").lower()
        if default_format not in WRITABLE:
            default_format = "opml"
        initial = f"未命名.{default_format}"
        path, _ = QFileDialog.getSaveFileName(
            self, "保存思维导图", initial,
            f"{default_format.upper()} 文件 (*.{default_format});;所有文件 (*.*)",
        )
        if not path:
            return False
        fmt = Path(path).suffix.lstrip(".").lower()
        if not fmt:
            path = f"{path}.{default_format}"
            fmt = default_format
        if fmt not in WRITABLE:
            fmt = default_format
            path = str(Path(path).with_suffix(f".{fmt}"))
        try:
            write_document(self.doc, path, fmt)
            self.current_path = path
            self.modified = False
            self.statusBar().showMessage(f"已保存: {path}")
            return True
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))
            return False

    def action_save(self) -> None:
        if self.doc is None:
            return
        if not self.current_path:
            self._save_new_document()
            return
        fmt = Path(self.current_path).suffix.lstrip(".").lower()
        if fmt not in WRITABLE:
            self.action_export()
            return
        try:
            write_document(self.doc, self.current_path, fmt)
            self.modified = False
            self.statusBar().showMessage(f"已保存: {self.current_path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))

    def action_export(self) -> None:
        if self.doc is None:
            QMessageBox.information(self, "提示", "请先打开一个思维导图文件。")
            return
        fmt = self.format_combo.currentText()
        default = Path(self.current_path).stem + "." + fmt if self.current_path else "mindmap." + fmt
        path, _ = QFileDialog.getSaveFileName(self, f"导出为 {fmt.upper()}", default,
                                              f"{fmt.upper()} 文件 (*.{fmt});;所有文件 (*.*)")
        if not path:
            return
        try:
            if fmt == "svg":
                svg, _ = render_svg(self.doc)
                Path(path).write_text(svg, encoding="utf-8")
            else:
                write_document(self.doc, path, fmt)
            if not self.current_path:
                self.current_path = path
            self.statusBar().showMessage(f"已导出: {path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", f"{type(exc).__name__}: {exc}")

    def action_export_png(self) -> None:
        self._export_bitmap("png")

    def action_export_jpg(self) -> None:
        self._export_bitmap("jpg")

    def _export_bitmap(self, fmt: str) -> None:
        if self.doc is None:
            QMessageBox.information(self, "提示", "请先打开一个思维导图文件。")
            return
        label = "PNG" if fmt == "png" else "JPG"
        path, _ = QFileDialog.getSaveFileName(
            self, f"导出 {label} 图片", f"mindmap.{fmt}",
            f"{label} (*.{fmt})",
        )
        if not path:
            return
        try:
            write_document(self.doc, path, fmt)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", f"{type(exc).__name__}: {exc}")
            return
        self.statusBar().showMessage(f"已导出 {label}: {path}")

    # ------------------------------ 预览与选择 ------------------------------

    def _render_tab(self, tab: "DocumentTab | None", fit: bool = False) -> None:
        if tab is None or tab.doc is None:
            return
        svg, result = render_svg(tab.doc)
        tab.layout_result = result
        # renderer 必须与 QGraphicsSvgItem 同生命周期，否则绘制时会出现悬空指针
        tab.svg_renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        tab.scene.clear()
        tab.highlights = []
        item = QGraphicsSvgItem()
        item.setSharedRenderer(tab.svg_renderer)
        tab.scene.addItem(item)
        tab.scene.setSceneRect(QRectF(0, 0, result.width, result.height))
        if tab.selected_id and not tab.selected_ids:
            tab.selected_ids = {tab.selected_id}
        for node_id in list(tab.selected_ids):
            laid = result.by_id.get(node_id)
            if laid is not None:
                self._add_highlight_tab(tab, laid.rect)
        if fit:
            self._fit_tab(tab)

    def refresh_scene(self, fit: bool = False) -> None:
        self._render_tab(self._current_tab(), fit)

    def _add_highlight_tab(self, tab: "DocumentTab | None",
                           rect: tuple[float, float, float, float]) -> None:
        if tab is None:
            return
        x, y, w, h = rect
        highlight = QGraphicsRectItem(QRectF(x - 4, y - 4, w + 8, h + 8))
        pen = QPen(QColor("#E4572E"))
        pen.setWidth(2)
        pen.setStyle(Qt.PenStyle.DashLine)
        highlight.setPen(pen)
        highlight.setZValue(10)
        highlight.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        tab.scene.addItem(highlight)
        tab.highlights.append(highlight)
        if len(tab.selected_ids) == 1:
            for hx, hy in (
                (x - 4, y - 4), (x + w / 2 - 3, y - 4), (x + w + 4, y - 4),
                (x - 4, y + h / 2 - 3), (x + w + 4, y + h / 2 - 3),
                (x - 4, y + h + 4), (x + w / 2 - 3, y + h + 4), (x + w + 4, y + h + 4),
            ):
                handle = QGraphicsRectItem(QRectF(hx - 3, hy - 3, 7, 7), highlight)
                handle.setBrush(QColor("#FFFFFF"))
                handle.setPen(QPen(QColor("#E4572E"), 1.4))
                handle.setZValue(11)

    def _draw_highlights_tab(self, tab: "DocumentTab | None") -> None:
        if tab is None or tab.layout_result is None:
            return
        for item in list(tab.highlights):
            tab.scene.removeItem(item)
        tab.highlights = []
        for node_id in tab.selected_ids:
            laid = tab.layout_result.by_id.get(node_id)
            if laid is not None:
                self._add_highlight_tab(tab, laid.rect)

    def _fit_tab(self, tab: "DocumentTab | None") -> None:
        if tab is not None and tab.layout_result is not None and tab.view is not None:
            rect = QRectF(0, 0, tab.layout_result.width, tab.layout_result.height)
            tab.view.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def selected_node(self) -> MindNode | None:
        if self.doc is None or not self.selected_id:
            return None
        return self.doc.find(self.selected_id)

    def selected_nodes(self) -> list[MindNode]:
        if self.doc is None:
            return []
        nodes: list[MindNode] = []
        seen: set[str] = set()
        ordered = ([self.selected_id] if self.selected_id else []) + list(self.selected_ids)
        for node_id in ordered:
            if not node_id or node_id in seen:
                continue
            node = self.doc.find(node_id)
            if node is not None:
                nodes.append(node)
                seen.add(node_id)
        return nodes

    def _tree_item(self, node_id: str) -> QTreeWidgetItem | None:
        iterator = QTreeWidgetItemIterator(self.tree)
        while iterator.value() is not None:
            item = iterator.value()
            if str(item.data(0, Qt.ItemDataRole.UserRole + 1)) == node_id:
                return item
            iterator += 1
        return None

    def _update_tree_selection(self, tab: "DocumentTab", additive: bool) -> None:
        if tab is None or tab.tree is None:
            return
        model = tab.tree.selectionModel()
        if model is None:
            return
        model.clearSelection()
        for node_id in tab.selected_ids:
            item = self._tree_item(node_id)
            if item is not None:
                model.select(
                    tab.tree.indexFromItem(item),
                    QItemSelectionModel.SelectionFlag.Select
                    | QItemSelectionModel.SelectionFlag.Rows,
                )
        current = self._tree_item(tab.selected_id) if tab.selected_id else None
        if current is not None:
            model.setCurrentIndex(
                tab.tree.indexFromItem(current),
                QItemSelectionModel.SelectionFlag.NoUpdate,
            )

    def select_node(self, node: MindNode | None, additive: bool = False) -> None:
        if node is None:
            return
        tab = self._current_tab()
        if tab is None:
            return
        if additive:
            if node.id in tab.selected_ids:
                tab.selected_ids.discard(node.id)
                if tab.selected_id == node.id:
                    tab.selected_id = next(iter(tab.selected_ids), "")
            else:
                tab.selected_ids.add(node.id)
                tab.selected_id = node.id
        else:
            tab.selected_ids = {node.id}
            tab.selected_id = node.id
        self._draw_highlights_tab(tab)
        self._update_tree_selection(tab, additive)
        count = len(tab.selected_ids)
        if count > 1:
            self.statusBar().showMessage(f"已选中 {count} 个主题 · 右键可批量设置格式")
        elif count == 1:
            self.statusBar().showMessage(
                f"选中: {node.title} · 填充 {node.fill or '默认'} · 边框 {node.border or '默认'} "
                f"· 子节点 {len(node.children)}"
            )
        else:
            self.statusBar().showMessage("未选中主题")
        self.sync_editor_actions()

    def clear_selection(self) -> None:
        tab = self._current_tab()
        if tab is None:
            return
        tab.selected_ids.clear()
        tab.selected_id = ""
        self._draw_highlights_tab(tab)
        if tab.tree is not None and tab.tree.selectionModel() is not None:
            tab.tree.selectionModel().clearSelection()
        self.sync_editor_actions()

    def select_at(self, pos: QPointF, additive: bool = False) -> None:
        if self.layout_result is None:
            return
        for item in reversed(self.layout_result.nodes):
            x, y, w, h = item.rect
            if x <= pos.x() <= x + w and y <= pos.y() <= y + h:
                self.select_node(item.node, additive=additive)
                return
        if not additive:
            self.clear_selection()

    def on_tree_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        node_id = item.data(0, Qt.ItemDataRole.UserRole + 1)
        if self.doc:
            modifiers = QApplication.keyboardModifiers()
            additive = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            self.select_node(self.doc.find(str(node_id)), additive=additive)

    def on_tree_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        """在大纲中直接编辑主题文字。"""
        if self._updating_tree or column != 0 or self.doc is None:
            return
        node_id = str(item.data(0, Qt.ItemDataRole.UserRole + 1))
        node = self.doc.find(node_id)
        if node is None:
            return
        title = item.text(0).strip()
        if not title:
            item.setText(0, node.title)
            return
        if title != node.title:
            self._push_undo()
            editing.rename_node(self.doc, node, title)
            self.modified = True
            self.refresh_scene()
            self.select_node(node)

    def populate_tree(self) -> None:
        self._updating_tree = True
        self.tree.clear()

        def add(node: MindNode, parent: QTreeWidgetItem | None) -> None:
            entry = QTreeWidgetItem([node.title, node.id[:8]])
            entry.setData(0, Qt.ItemDataRole.UserRole + 1, node.id)
            if node.fill:
                entry.setBackground(0, QColor(node.fill))
            if parent is None:
                self.tree.addTopLevelItem(entry)
            else:
                parent.addChild(entry)
            entry.setExpanded(True)
            for child in node.children:
                add(child, entry)

        add(self.doc.root, None)
        self._updating_tree = False

    # ------------------------------ 编辑操作 ------------------------------

    def _push_undo(self, snapshot=None) -> None:
        if self._suppress_undo:
            return
        self.undo_stack.append(deepcopy(self.doc) if snapshot is None else snapshot)
        self.redo_stack.clear()
        if len(self.undo_stack) > 50:
            self.undo_stack.pop(0)

    def _restore(self, stack_from: list, stack_to: list, message: str) -> None:
        if not stack_from or self.doc is None:
            return
        stack_to.append(deepcopy(self.doc))
        self.doc = stack_from.pop()
        if self.selected_id and self.doc.find(self.selected_id) is None:
            self.selected_id = ""
        self.selected_ids = {node_id for node_id in self.selected_ids
                             if self.doc.find(node_id) is not None}
        if not self.selected_ids and self.selected_id:
            self.selected_ids = {self.selected_id}
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        if self.selected_id:
            self.select_node(self.doc.find(self.selected_id))
        self.statusBar().showMessage(message)

    def undo(self) -> None:
        self._restore(self.undo_stack, self.redo_stack, "已撤销上一步操作")

    def redo(self) -> None:
        self._restore(self.redo_stack, self.undo_stack, "已重做操作")

    def _find_parent(self, node: MindNode) -> MindNode | None:
        if self.doc is None:
            return None

        def walk(parent: MindNode) -> MindNode | None:
            for child in parent.children:
                if child is node:
                    return parent
                found = walk(child)
                if found is not None:
                    return found
            return None

        return walk(self.doc.root)

    def _commit_structure_change(self, node: MindNode, rename: bool = False) -> None:
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.select_node(node)
        if rename:
            # 新增与随后的重命名算作一步操作，只压入一次撤销快照
            self._suppress_undo = True
            try:
                self.rename_selected()
            finally:
                self._suppress_undo = False

    def add_child(self) -> None:
        if self.doc is None:
            return
        parent = self.selected_node() or self.doc.root
        self._push_undo()
        node = editing.add_child(self.doc, parent)
        self._commit_structure_change(node, rename=True)

    def add_child_topic(self, parent: MindNode | None = None) -> None:
        """右键“新增子级主题”：直接新增默认名为“主题”的子节点。"""
        if self.doc is None:
            return
        parent = parent or self.selected_node() or self.doc.root
        self._push_undo()
        node = editing.add_child(self.doc, parent, title="主题")
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.select_node(node)
        self.statusBar().showMessage(f"已新增子级主题：{node.title}")

    def add_child_topic_dialog(self, parent: MindNode | None = None) -> None:
        """节点编辑插件启用时：新增子主题并打开样式/文字编辑窗口。"""
        if self.doc is None:
            return
        if not plugin_manager.editor_shape_editing():
            self.add_child_topic(parent)
            return
        parent = parent or self.selected_node() or self.doc.root
        snapshot = deepcopy(self.doc)
        node = editing.add_child(self.doc, parent, title="主题")
        from .editor_gui import ShapeDialog

        dialog = ShapeDialog(self, node, new_topic=True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            editing.delete_node(self.doc, node)
            self.refresh_scene()
            self.populate_tree()
            self.select_node(parent)
            return
        self._push_undo(snapshot)
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.select_node(node)
        self.statusBar().showMessage(f"已新增子级主题：{node.title}")

    def add_sibling(self) -> None:
        if self.doc is None:
            return
        node = self.selected_node()
        if node is None:
            self.add_child()
            return
        self._push_undo()
        sibling = editing.add_sibling(self.doc, node)
        if sibling is None:
            self.undo_stack.pop()
            self.add_child()
            return
        self._commit_structure_change(sibling, rename=True)

    def rename_selected(self) -> None:
        node = self.selected_node()
        if node is not None:
            self.rename_node(node)

    def rename_node(self, node: MindNode) -> None:
        if self.doc is None:
            return
        from .text_gui import TextFormatDialog

        dialog = TextFormatDialog(self, [node], allow_title=True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        title = str(values.get("title") or "").strip()
        if not title:
            QMessageBox.information(self, "提示", "主题内容不能为空。")
            return
        changed = (
            title != node.title
            or str(values.get("font_family") or "") != str(node.font_family or "")
            or values.get("font_size") != node.font_size
            or str(values.get("text_color") or "") != str(node.text_color or "")
        )
        if not changed:
            return
        self._push_undo()
        if title != node.title:
            editing.rename_node(self.doc, node, title)
        node.font_family = str(values.get("font_family") or "")
        node.font_size = values.get("font_size")
        node.text_color = str(values.get("text_color") or "")
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.select_node(node)

    def on_tree_context_menu(self, pos) -> None:
        tab = self._current_tab()
        if tab is None or tab.doc is None or tab.tree is None:
            return
        item = tab.tree.itemAt(pos)
        if item is None:
            return
        node_id = str(item.data(0, Qt.ItemDataRole.UserRole + 1))
        node = tab.doc.find(node_id)
        if node is None:
            return
        if node.id not in self.selected_ids:
            self.select_node(node)
        menu = self.build_tree_context_menu(node)
        menu.exec(tab.tree.viewport().mapToGlobal(pos))

    def build_tree_context_menu(self, node: MindNode) -> QMenu:
        menu = QMenu(self)
        add_action = (lambda: self.add_child_topic_dialog(node)
                      if plugin_manager.editor_shape_editing()
                      else self.add_child_topic(node))
        menu.addAction("添加子节点", add_action)
        menu.addSeparator()
        menu.addAction("重命名主题…", lambda: self.rename_node(node))
        menu.addAction("删除主题", self.delete_node)
        return menu

    def build_node_context_menu(self, node: MindNode) -> QMenu:
        menu = QMenu(self)
        add_action = (lambda: self.add_child_topic_dialog(node)
                      if plugin_manager.editor_shape_editing()
                      else self.add_child_topic(node))
        menu.addAction("添加子节点", add_action)
        menu.addSeparator()
        menu.addAction("文字格式…", self.edit_text_format)
        if plugin_manager.editor_shape_editing():
            menu.addAction("图形格式…", self.edit_shape)
            color_menu = menu.addMenu("图形颜色")
            color_menu.addAction("填充颜色…", lambda: self.edit_color("fill"))
            color_menu.addAction("边框颜色…", lambda: self.edit_color("border"))
        if plugin_manager.image_enabled():
            label = "更换图片…" if node.image else plugin_manager.image_label()
            menu.addAction(label, lambda: self.insert_image(node))
            if node.image:
                menu.addAction("移除图片", lambda: self.remove_image(node))
        menu.addSeparator()
        menu.addAction("重命名主题…", lambda: self.rename_node(node))
        menu.addAction("删除主题", self.delete_node)
        return menu

    def build_background_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("新建空白导图", self.new_document)
        menu.addAction("打开…", self.action_open)
        menu.addAction("保存", self.action_save)
        menu.addAction("导出…", self.action_export)
        menu.addAction(self.fit_action)
        menu.addSeparator()
        menu.addAction("背景颜色设置…", self.edit_canvas_background)
        return menu

    def edit_text_format(self) -> None:
        nodes = self.selected_nodes()
        if self.doc is None or not nodes:
            QMessageBox.information(self, "提示", "请先选中至少一个主题。")
            return
        from .text_gui import TextFormatDialog

        dialog = TextFormatDialog(self, nodes, allow_title=False)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        self._push_undo()
        for node in nodes:
            node.font_family = str(values.get("font_family") or "")
            node.font_size = values.get("font_size")
            node.text_color = str(values.get("text_color") or "")
        self.modified = True
        self.refresh_scene()
        self._refresh_selection_view()
        self.statusBar().showMessage(f"已修改 {len(nodes)} 个主题的文字格式")

    def edit_canvas_background(self) -> None:
        if self.doc is None:
            return
        from PySide6.QtWidgets import QColorDialog

        current_meta = self.doc.meta.get("canvas_background")
        if not isinstance(current_meta, dict):
            current_meta = {}
        current = str(current_meta.get("color") or "")
        if not current and self.layout_result is not None:
            current = str(self.layout_result.background or "")
        color = QColorDialog.getColor(
            QColor(current or "#FFFFFF"), self, "选择整图背景颜色"
        )
        if not color.isValid():
            return
        self._push_undo()
        self.doc.meta["canvas_background"] = {**current_meta, "color": color.name()}
        self.modified = True
        self.refresh_scene()
        self.statusBar().showMessage(f"已修改整图背景色：{color.name()}")

    def _refresh_selection_view(self) -> None:
        tab = self._current_tab()
        if tab is None:
            return
        if not tab.selected_ids and tab.selected_id:
            tab.selected_ids = {tab.selected_id}
        self._draw_highlights_tab(tab)
        self._update_tree_selection(tab, True)
        self.sync_editor_actions()

    def delete_node(self) -> None:
        if self.doc is None:
            return
        targets = [node for node in self.selected_nodes() if node is not self.doc.root]
        if not targets:
            if self.selected_node() is self.doc.root:
                QMessageBox.information(self, "提示", "中心主题不能删除。")
            return
        if len(targets) == 1:
            question = (f"确定删除“{targets[0].title}”及其 "
                        f"{len(list(targets[0].walk())) - 1} 个子主题吗？")
        else:
            question = f"确定删除选中的 {len(targets)} 个主题及其子主题吗？"
        answer = QMessageBox.question(
            self, "删除主题", question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._push_undo()
        for node in sorted(targets, key=lambda item: len(list(item.walk())), reverse=True):
            current = self.doc.find(node.id)
            if current is not None and current is not self.doc.root:
                editing.delete_node(self.doc, current)
        self.selected_id = ""
        self.selected_ids.clear()
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.statusBar().showMessage(f"已删除 {len(targets)} 个主题")

    def move_node(self, delta: int) -> None:
        if self.doc is None:
            return
        node = self.selected_node()
        if node is None:
            return
        snapshot = deepcopy(self.doc)
        if not editing.move_sibling(self.doc, node, delta):
            return
        self._push_undo(snapshot)
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.select_node(node)

    def sync_editor_actions(self) -> None:
        """按节点编辑插件启用状态显示/隐藏形状与连线菜单。"""
        action = getattr(self, "shape_action", None)
        if action is None:
            return
        enabled = plugin_manager.editor_shape_editing()
        action.setVisible(enabled)
        self.routing_menu.menuAction().setVisible(enabled)
        action.setEnabled(enabled and self.doc is not None
                         and self.selected_node() is not None)
        image_action = getattr(self, "image_action", None)
        if image_action is not None:
            image_enabled = plugin_manager.image_enabled()
            image_action.setVisible(image_enabled)
            image_action.setEnabled(image_enabled and self.doc is not None
                                    and self.selected_node() is not None)
        mode = None
        if self.doc is not None:
            mode = self.doc.meta.get("edge_routing") or plugin_manager.default_edge_routing()
        for key, item in self.routing_actions.items():
            item.setChecked(key == mode)

    def insert_image(self, node: MindNode | None = None) -> None:
        if self.doc is None:
            QMessageBox.information(self, "提示", "请先打开一个思维导图文件。")
            return
        if not plugin_manager.image_enabled():
            QMessageBox.information(self, "提示", "安装并启用图片插件后才能插入图片。")
            return
        node = node or self.selected_node()
        if node is None:
            QMessageBox.information(self, "提示", "请先选中一个主题。")
            return
        extensions = plugin_manager.image_extensions()
        patterns = " ".join(f"*.{ext}" for ext in extensions)
        path, _ = QFileDialog.getOpenFileName(
            self, "选择图片", "",
            f"图片文件 ({patterns});;所有文件 (*.*)",
        )
        if not path:
            return
        try:
            image = images.read_image_file(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "图片无法读取", f"{type(exc).__name__}: {exc}")
            return
        from .image_gui import ImageDialog

        max_width, max_height = plugin_manager.image_limits()
        dialog = ImageDialog(
            self, image,
            "更换图片" if node.image else "插入图片",
            max_width=max_width, max_height=max_height,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        snapshot = deepcopy(self.doc)
        self._push_undo(snapshot)
        node.image = dialog.values()
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self._refresh_selection_view()
        self.statusBar().showMessage(f"已插入图片：{node.title or node.id}")

    def remove_image(self, node: MindNode | None = None) -> None:
        if self.doc is None:
            return
        node = node or self.selected_node()
        if node is None or not node.image:
            return
        snapshot = deepcopy(self.doc)
        self._push_undo(snapshot)
        node.image = {}
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self._refresh_selection_view()
        self.statusBar().showMessage("已移除图片")

    def edit_shape(self) -> None:
        node = self.selected_node()
        if node is None or self.doc is None:
            QMessageBox.information(self, "提示", "请先选中一个主题。")
            return
        if not plugin_manager.editor_shape_editing():
            QMessageBox.information(self, "提示", "安装并启用节点编辑插件后才能修改形状。")
            return
        from .editor_gui import ShapeDialog

        snapshot = deepcopy(self.doc)
        targets = [item for item in self.selected_nodes() if item is not node]
        dialog = ShapeDialog(self, node)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._push_undo(snapshot)
        for item in targets:
            item.shape = node.shape
            item.shape_params = deepcopy(node.shape_params)
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self._refresh_selection_view()
        self.statusBar().showMessage(
            f"已修改 {len(targets) + 1} 个主题的图形格式"
            if targets else f"已修改节点样式：{node.title}"
        )

    def set_edge_routing(self, mode: str) -> None:
        if self.doc is None or mode not in ("bezier", "orthogonal"):
            return
        if self.doc.meta.get("edge_routing") == mode:
            return
        snapshot = deepcopy(self.doc)
        self.doc.meta["edge_routing"] = mode
        self._push_undo(snapshot)
        self.modified = True
        self.refresh_scene()
        self.sync_editor_actions()
        label = "直角折线" if mode == "orthogonal" else "贝塞尔曲线"
        self.statusBar().showMessage(f"连线方式已切换为：{label}")

    def edit_color(self, attr: str) -> None:
        from PySide6.QtWidgets import QColorDialog

        nodes = self.selected_nodes()
        if not nodes:
            QMessageBox.information(self, "提示", "请先单击画布或大纲中的一个主题。")
            return
        current = QColor(getattr(nodes[0], attr) or "#FFFFFF")
        color = QColorDialog.getColor(current, self, "选择" + ("填充" if attr == "fill" else "边框") + "颜色")
        if not color.isValid():
            return
        self._push_undo()
        for node in nodes:
            setattr(node, attr, color.name().upper())
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self._refresh_selection_view()
        label = "填充" if attr == "fill" else "边框"
        self.statusBar().showMessage(f"已修改 {len(nodes)} 个主题的{label}色为 {color.name()}")

    def reset_colors(self) -> None:
        if self.doc is None:
            return
        self._push_undo()
        for node in self.doc.root.walk():
            node.fill = node.border = ""
        self.modified = True
        self.refresh_scene()
        self.populate_tree()
        self.statusBar().showMessage("已恢复默认配色")

    # ------------------------------ 视图与帮助 ------------------------------

    def action_fit(self) -> None:
        self._fit_tab(self._current_tab())

    def set_mouse_mode(self, mode: str) -> None:
        mode = "hand" if mode == "hand" else "select"
        self.current_mouse_mode = mode
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            if tab is not None and getattr(tab, "view", None) is not None:
                tab.view.set_mouse_mode(mode)
        self.select_mode_action.setChecked(mode == "select")
        self.hand_mode_action.setChecked(mode == "hand")
        self.statusBar().showMessage(
            "手形模式：拖动画布移动视图" if mode == "hand"
            else "选择模式：拖背景框选、拖节点移动、拖选中框调整大小"
        )

    def toggle_mouse_mode(self) -> None:
        current = getattr(self, "current_mouse_mode", "select")
        self.set_mouse_mode("hand" if current == "select" else "select")

    def action_zoom_in(self) -> None:
        if self.view is not None:
            self.view.scale(1.2, 1.2)

    def action_zoom_out(self) -> None:
        if self.view is not None:
            self.view.scale(1 / 1.2, 1 / 1.2)

    def refresh_formats(self) -> None:
        """插件注册/启用状态变化后刷新导出格式下拉框。"""
        current = self.format_combo.currentText()
        self.format_combo.clear()
        self.format_combo.addItems([f for f in WRITABLE if f != "markdown"])
        if current in WRITABLE:
            self.format_combo.setCurrentText(current)

    def sync_plugin_actions(self) -> None:
        """插件新增的功能放入「编辑」菜单，插件菜单只保留管理入口。"""
        menu = getattr(self, "edit_menu", None)
        if menu is None:
            return
        for action in getattr(self, "_plugin_actions", []):
            menu.removeAction(action)
        self._plugin_actions = []
        for plugin in plugin_manager.workbench_plugins():
            label = getattr(plugin, "workbench_label", "") or "插件工作台"
            action = QAction(f"{plugin.name} · {label}…", self)
            action.setToolTip(f"打开“{plugin.name}”的{label}")
            action.triggered.connect(
                lambda checked=False, item=plugin: self.open_plugin_workbench(item)
            )
            menu.insertAction(self.preferences_action, action)
            self._plugin_actions.append(action)
        groups: dict[str, QMenu] = {}
        for plugin, command_id, command in plugin_manager.workflow_entries():
            label = str(command.get("title") or command_id)
            submenu = groups.get(plugin.name)
            if submenu is None:
                submenu = QMenu(plugin.name, self)
                groups[plugin.name] = submenu
            action = QAction(label, self)
            action.triggered.connect(
                lambda checked=False, item=plugin, cid=command_id:
                self.open_workflow_command(item, cid)
            )
            submenu.addAction(action)
        for submenu in groups.values():
            menu.insertMenu(self.preferences_action, submenu)
            self._plugin_actions.append(submenu.menuAction())
        translation_manager.retranslate_widget(self)
        self.sync_editor_actions()

    def open_preferences(self, initial_page: str = "general") -> None:
        from .preferences_gui import PreferencesDialog

        PreferencesDialog(self, initial_page=initial_page).exec()
        translation_manager.apply_locale(translation_manager.resolve_locale())
        translation_manager.retranslate_widget(self)

    def action_plugins(self) -> None:
        dialog = PluginDialog(self)
        dialog.exec()
        if dialog.reload_requested:
            self.sync_plugin_actions()
            self.refresh_formats()
            self.sync_editor_actions()
            self.refresh_all_tabs()
            self.statusBar().showMessage(
                f"插件状态已更新：已加载 {len(plugin_manager.plugins)} 个插件"
            )

    def open_workflow_command(self, plugin, command_id: str) -> None:
        plugin_manager.open_workflow(plugin, command_id, self)
        self.refresh_all_tabs()

    def open_plugin_workbench(self, plugin) -> None:
        """由动态菜单项调用，打开插件自己的工作台。"""
        plugin_manager.open_workbench(plugin, self)
        self.refresh_all_tabs()

    def reload_plugins(self) -> None:
        plugin_manager.load_all(force=True)
        apply_disabled_plugins()
        self.sync_plugin_actions()
        self.refresh_formats()
        self.sync_editor_actions()
        self.refresh_all_tabs()
        self.statusBar().showMessage(
            f"插件已重新加载：{len(plugin_manager.plugins)} 个，"
            f"{len(plugin_manager.errors)} 条错误"
        )

    @staticmethod
    def _version_tuple(value: str) -> tuple[int, ...]:
        parts = []
        for item in str(value).lstrip("vV").split("."):
            digits = "".join(ch for ch in item if ch.isdigit())
            parts.append(int(digits or 0))
        return tuple(parts)

    def check_updates(self) -> None:
        if not hasattr(self, "_update_manager"):
            self._update_manager = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(
            "https://api.github.com/repos/eying001/AllTheMindMap/releases/latest"
        ))
        request.setRawHeader(b"User-Agent", b"AllTheMindMap")
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        self.statusBar().showMessage("正在检查 GitHub 最新版本…")
        reply = self._update_manager.get(request)
        self._update_reply = reply
        reply.finished.connect(lambda: self._finish_update_check(reply))

    def _finish_update_check(self, reply) -> None:
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self.statusBar().showMessage("检查更新失败")
                QMessageBox.warning(
                    self, "检查更新",
                    f"无法连接 GitHub：{reply.errorString()}",
                )
                return
            data = json.loads(bytes(reply.readAll()).decode("utf-8"))
            latest = str(data.get("tag_name") or "").lstrip("vV")
            if not latest:
                QMessageBox.information(self, "检查更新", "GitHub 上没有可识别的版本号。")
                return
            url = str(data.get("html_url") or
                      "https://github.com/eying001/AllTheMindMap/releases")
            if self._version_tuple(latest) > self._version_tuple(__version__):
                QMessageBox.information(
                    self, "发现新版本",
                    f"当前版本：{__version__}\n最新版本：{latest}\n\n"
                    f"下载页面：\n{url}",
                )
            else:
                QMessageBox.information(
                    self, "检查更新",
                    f"当前版本：{__version__}\n"
                    f"GitHub 最新版本：{latest}\n\n当前已经是较新的版本。",
                )
        except (ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "检查更新", f"解析版本信息失败：{exc}")
        finally:
            self.statusBar().showMessage("版本检查完成")
            reply.deleteLater()
            if getattr(self, "_update_reply", None) is reply:
                self._update_reply = None

    def action_about(self) -> None:
        QMessageBox.about(
            self, "关于 AllTheMindMap",
            "AllTheMindMap v" + __version__ + "\n\n"
            "支持读取: OPML, XMind, FreeMind(.mm), MindManager(.mmap/.xmmap/.mmat/.xmmat), "
            "MindMapper(.twdx), Markdown, SVG，"
            "以及实验性 .mmas/.emmx/.emmo/.mindnode/.gmind/.pos/.km\n"
            "支持导出: SVG/PNG/PDF, XMind, OPML, .mm, .mmap/.xmmap/.mmat/.xmmat, .twdx, Markdown\n\n"
            "可新增/删除/重命名/移动主题，修改填充与边框颜色，Ctrl+Z/Y 撤销重做，"
            "Ctrl+S 保存回原格式；SVG 矢量预览可无级缩放。\n"
            "说明: 旧版二进制 .mmap 无公开格式，仅能尽力恢复其中文本；"
            "现代 ZIP+Document.xml 版本可完整读取主题树。\n"
            f"已加载插件: {len(plugin_manager.plugins)} 个；"
            "可把 .atmmp 插件包拖到“插件 → 插件管理…”窗口安装。\n"
            "命令行: python main.py -i 输入.xmind -t svg,md",
        )

    def closeEvent(self, event) -> None:
        for index in range(self.tabs.count()):
            tab = self.tabs.widget(index)
            if tab is not None and not self._confirm_close(tab):
                event.ignore()
                return
        event.accept()


def run_gui(argv: list[str] | None = None,
            files: list[str] | tuple[str, ...] | None = None) -> int:
    app = QApplication(argv or sys.argv)
    fonts.ensure_bundled_font()
    window = MainWindow()
    window.show()
    for path in files or ():
        try:
            window.open_file(str(path))
        except Exception as exc:  # noqa: BLE001 - 单个文件失败不应阻止启动
            window.statusBar().showMessage(f"打开失败: {path}: {exc}")
    window.raise_()
    window.activateWindow()
    return app.exec()

"""进化树插件工作台（插件层实现，核心思维导图不依赖本模块）。"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from ..svg_render import export_pdf, render_svg
from .api import PhyloPlugin
from .phylo import diagnose
from .phylo_visual import PhyloVisualMixin


class PhyloDialog(PhyloVisualMixin, QDialog):
    """进化树插件工作台：布局、注释、图例、导出与诊断。"""

    def __init__(self, owner: "MainWindow", plugin: PhyloPlugin) -> None:
        super().__init__(owner)
        self.owner = owner
        self.plugin = plugin
        self.tree_mode = self._is_tree_document(getattr(owner, "doc", None))
        self.setWindowTitle(
            f"进化树工作台 - {plugin.name}"
            + ("" if self.tree_mode else "（当前不是进化树）")
        )
        self.resize(760, 620)
        self.setMinimumSize(420, 320)
        self.setSizeGripEnabled(True)
        cfg = dict(plugin.layout_config or {})
        export = dict(plugin.export or {})
        legend = dict(plugin.legend or {})

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        self.mode_warning = QLabel(self)
        self.mode_warning.setWordWrap(True)
        self.mode_warning.setStyleSheet(
            "color:#92400E;background:#FEF3C7;border:1px solid #F59E0B;"
            "border-radius:4px;padding:6px;"
        )
        self.mode_warning.setText(
            "当前文件不是 Newick/进化树文件。iTOL 工作台的所有设置只对进化树生效，"
            "对思维导图不生效，因此全部选项已锁定。打开 .nwk / .newick / .tre 后再编辑。"
        )
        self.mode_warning.setVisible(not self.tree_mode)
        root.addWidget(self.mode_warning)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(content)
        root.addWidget(self.scroll, 1)
        layout_box = QGroupBox("展示模式与分支样式", self)
        form = QFormLayout(layout_box)
        self.layout_combo = QComboBox(self)
        if str(getattr(plugin, "engine", "") or "").lower() == "itol":
            self.layout_combo.addItems(["rectangular", "circular", "fan", "unrooted"])
        else:
            self.layout_combo.addItems(["radial", "fan", "rect"])
        self.layout_combo.setCurrentText(str(cfg.get("layout") or plugin.layout or "radial"))
        form.addRow("布局模式", self.layout_combo)
        self.angle_start = QDoubleSpinBox(self)
        self.angle_start.setRange(-720, 720)
        is_fan = str(cfg.get("layout") or "").lower() == "fan"
        self.angle_start.setValue(float(cfg.get(
            "fan_angle_start" if is_fan else "angle_start", -65 if is_fan else -90)))
        self.angle_end = QDoubleSpinBox(self)
        self.angle_end.setRange(-720, 720)
        self.angle_end.setValue(float(cfg.get(
            "fan_angle_end" if is_fan else "angle_end", 65 if is_fan else 270)))
        form.addRow("角度起止", self._row(self.angle_start, self.angle_end))
        self.radius_step = QDoubleSpinBox(self)
        self.radius_step.setRange(10, 400)
        self.radius_step.setValue(float(cfg.get("radius_step", 82)))
        self.branch_scale = QDoubleSpinBox(self)
        self.branch_scale.setRange(1, 300)
        self.branch_scale.setValue(float(cfg.get("branch_scale", 42)))
        form.addRow("层级半径 / 支长比例", self._row(self.radius_step, self.branch_scale))
        self.label_margin = QDoubleSpinBox(self)
        self.label_margin.setRange(40, 600)
        self.label_margin.setValue(float(cfg.get("label_margin", 170)))
        self.font_size = QSpinBox(self)
        self.font_size.setRange(8, 48)
        self.font_size.setValue(int(cfg.get("font_size", 13)))
        form.addRow("标签留白 / 字号", self._row(self.label_margin, self.font_size))
        self.background_edit = QLineEdit(str(plugin.background or ""), self)
        self.background_edit.setPlaceholderText("#FFFFFF")
        form.addRow("画布背景", self.background_edit)
        content_layout.addWidget(layout_box)

        annotation_box = QGroupBox("可视化注释与数据集", self)
        ann_layout = QVBoxLayout(annotation_box)
        self.annotation_tabs = QTabWidget(self)
        self.node_rules = [dict(item) for item in (plugin.annotation_rules or []) if isinstance(item, dict)]
        self.branch_rule_items = [dict(item) for item in (plugin.branch_rules or []) if isinstance(item, dict)]
        self.highlight_items = [dict(item) for item in (plugin.highlights or []) if isinstance(item, dict)]
        self.dataset_items = [dict(item) for item in (plugin.datasets or []) if isinstance(item, dict)]
        self.group_items = [dict(item) for item in (getattr(plugin, "groups", None) or []) if isinstance(item, dict)]
        self.legend_items_data = [dict(item) for item in ((plugin.legend or {}).get("items") or []) if isinstance(item, dict)]
        self.annotation_tabs.addTab(self._build_node_tab(), "节点样式")
        self.annotation_tabs.addTab(self._build_group_tab(), "分组与分支")
        self.annotation_tabs.addTab(self._build_highlight_tab(), "高亮")
        self.annotation_tabs.addTab(self._build_dataset_tab(), "数据集")
        self.annotation_tabs.addTab(self._build_legend_tab(), "图例")
        self.annotation_tabs.addTab(self._build_advanced_tab(), "高级 JSON")
        ann_layout.addWidget(self.annotation_tabs)
        content_layout.addWidget(annotation_box)

        legend_box = QGroupBox("图例配置", self)
        legend_form = QFormLayout(legend_box)
        self.legend_show = QCheckBox("显示图例", self)
        self.legend_show.setChecked(legend.get("show", True) is not False)
        legend_form.addRow(self.legend_show)
        self.legend_title = QLineEdit(str(legend.get("title") or "图例"), self)
        self.legend_position = QComboBox(self)
        self.legend_position.addItems(["bottom-left", "bottom-right", "top-left", "top-right"])
        self.legend_position.setCurrentText(str(legend.get("position") or "bottom-left"))
        legend_form.addRow("标题 / 位置", self._row(self.legend_title, self.legend_position))
        legend_form.addRow(QLabel("条目在上方“图例”标签中可视化编辑。"))
        content_layout.addWidget(legend_box)

        export_box = QGroupBox("出版级导出设置", self)
        export_form = QFormLayout(export_box)
        self.export_dpi = QSpinBox(self)
        self.export_dpi.setRange(72, 1200)
        self.export_dpi.setValue(int(export.get("dpi") or 300))
        self.export_page = QComboBox(self)
        self.export_page.addItems(["A4", "A3", "LETTER", "LEGAL"])
        self.export_page.setCurrentText(str(export.get("page") or "A4"))
        export_form.addRow("DPI / 纸张", self._row(self.export_dpi, self.export_page))
        self.export_orientation = QComboBox(self)
        self.export_orientation.addItems(["landscape", "portrait"])
        self.export_orientation.setCurrentText(str(export.get("orientation") or "landscape"))
        self.export_margin = QDoubleSpinBox(self)
        self.export_margin.setRange(0, 50)
        self.export_margin.setValue(float(export.get("margin_mm") or 10))
        export_form.addRow("方向 / 页边距(mm)", self._row(self.export_orientation, self.export_margin))
        content_layout.addWidget(export_box)

        self.diagnostics = QTextBrowser(self)
        self.diagnostics.setMinimumHeight(90)
        content_layout.addWidget(QLabel("常见报错排查"))
        content_layout.addWidget(self.diagnostics)

        self.action_bar = QWidget(self)
        buttons = QHBoxLayout(self.action_bar)
        buttons.setContentsMargins(0, 4, 0, 0)
        apply_button = QPushButton("应用并刷新", self.action_bar)
        save_button = QPushButton("保存配置到插件文件", self.action_bar)
        svg_button = QPushButton("导出 SVG", self.action_bar)
        pdf_button = QPushButton("导出 PDF", self.action_bar)
        close_button = QPushButton("关闭", self.action_bar)
        self.close_button = close_button
        self.disable_buttons = (apply_button, save_button, svg_button, pdf_button)
        for button in (apply_button, save_button, svg_button, pdf_button, close_button):
            buttons.addWidget(button)
        root.addWidget(self.action_bar)
        apply_button.clicked.connect(self.apply_settings)
        save_button.clicked.connect(self.save_settings)
        svg_button.clicked.connect(self.export_svg)
        pdf_button.clicked.connect(self.export_pdf)
        close_button.clicked.connect(self.accept)
        self._lock_for_non_tree()
        self.run_diagnostics()

    @staticmethod
    def _is_tree_document(doc) -> bool:
        if doc is None:
            return False
        if bool((getattr(doc, "meta", None) or {}).get("phylo")):
            return True
        source_format = str(getattr(doc, "source_format", "") or "").lower()
        return source_format in {"nwk", "newick", "tre", "tree", "nhx", "nexus"}

    def _lock_for_non_tree(self) -> None:
        if self.tree_mode:
            return
        self.scroll.setEnabled(False)
        for button in self.disable_buttons:
            button.setEnabled(False)

    @staticmethod
    def _row(first: QWidget, second: QWidget) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(first)
        row.addWidget(second)
        return widget

    def _json_list(self, widget: QPlainTextEdit, label: str) -> list[dict] | None:
        text = widget.toPlainText().strip() or "[]"
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            QMessageBox.warning(self, f"{label}格式错误", str(exc))
            return None
        if not isinstance(value, list):
            QMessageBox.warning(self, f"{label}格式错误", "必须是 JSON 数组")
            return None
        return value

    def apply_settings(self) -> bool:
        if not self.tree_mode:
            self.owner.statusBar().showMessage("当前文件不是进化树，iTOL 设置未应用")
            return False
        rules = list(self.node_rules)
        items = []
        for row in range(self.legend_table.rowCount()):
            color_item = self.legend_table.item(row, 0)
            label_item = self.legend_table.item(row, 1)
            color = color_item.text().strip() if color_item else ""
            label = label_item.text().strip() if label_item else ""
            if color or label:
                items.append({"color": color or "#64748B", "label": label})
        try:
            datasets = json.loads(self.datasets_edit.toPlainText() or "[]")
        except json.JSONDecodeError as exc:
            QMessageBox.warning(self, "数据集 JSON 错误", str(exc))
            return False
        if not isinstance(datasets, list):
            QMessageBox.warning(self, "数据集 JSON 错误", "必须是数组")
            return False
        self.dataset_items = [item for item in datasets if isinstance(item, dict)]
        cfg = dict(self.plugin.layout_config or {})
        cfg.update({
            "layout": self.layout_combo.currentText(),
            "angle_start": self.angle_start.value(),
            "angle_end": self.angle_end.value(),
            "fan_angle_start": self.angle_start.value(),
            "fan_angle_end": self.angle_end.value(),
            "radius_step": self.radius_step.value(),
            "branch_scale": self.branch_scale.value(),
            "label_margin": self.label_margin.value(),
            "font_size": self.font_size.value(),
        })
        self.plugin.layout = self.layout_combo.currentText()
        self.plugin.layout_config = cfg
        if str(getattr(self.plugin, "engine", "") or "").lower() == "itol":
            self.plugin.labels = {**(self.plugin.labels or {}), "size": self.font_size.value()}
        self.plugin.annotation_rules = rules
        self.plugin.branch_rules = list(self.branch_rule_items)
        self.plugin.groups = list(self.group_items)
        self.plugin.highlights = list(self.highlight_items)
        self.plugin.datasets = list(self.dataset_items)
        self.plugin.background = self.background_edit.text().strip()
        self.plugin.defs = self.defs_edit.toPlainText()
        self.plugin.legend = {
            "show": self.legend_show.isChecked(),
            "title": self.legend_title.text(),
            "position": self.legend_position.currentText(),
            "items": items,
        }
        self.plugin.export = {
            "dpi": self.export_dpi.value(),
            "page": self.export_page.currentText(),
            "orientation": self.export_orientation.currentText(),
            "margin_mm": self.export_margin.value(),
        }
        self.owner.refresh_scene(fit=True)
        self.run_diagnostics()
        self.owner.statusBar().showMessage("进化树设置已应用")
        return True

    def save_settings(self) -> None:
        if not self.apply_settings():
            return
        source = Path(self.plugin.source)
        if not source.exists() or source.suffix.lower() != ".atmmp":
            QMessageBox.warning(self, "保存失败", "插件来源不是 .atmmp 包")
            return
        QMessageBox.information(
            self, "插件包",
            "当前设置已在本次运行中生效；.atmmp 是只读插件包，"
            "请修改插件源码后重新打包。",
        )
        return

    def export_svg(self) -> None:
        if self.owner.doc is None or not self.tree_mode:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出进化树 SVG", "phylo.svg", "SVG (*.svg)")
        if not path:
            return
        svg, _ = render_svg(self.owner.doc)
        Path(path).write_text(svg, encoding="utf-8")
        self.owner.statusBar().showMessage(f"已导出 SVG：{path}")

    def export_pdf(self) -> None:
        if self.owner.doc is None or not self.tree_mode:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出进化树 PDF", "phylo.pdf", "PDF (*.pdf)")
        if not path:
            return
        try:
            svg, _ = render_svg(self.owner.doc)
            export_pdf(svg, path, self.plugin.export)
            self.owner.statusBar().showMessage(f"已导出 PDF：{path}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "PDF 导出失败", f"{type(exc).__name__}: {exc}")

    def run_diagnostics(self) -> None:
        if not self.tree_mode:
            self.diagnostics.setPlainText(
                "当前打开的不是进化树文件，iTOL 工作台不会修改这张思维导图。\n"
                "打开 .nwk / .newick / .tre 文件后，本页所有选项会自动解锁。"
            )
            return
        if self.owner.doc is None:
            self.diagnostics.setPlainText("请先打开一个 Newick 文件。")
            return
        messages = diagnose(self.owner.doc, self.owner.layout_result)
        self.diagnostics.setPlainText("\n".join(f"• {m}" for m in messages))

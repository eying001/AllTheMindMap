"""iTOL 工作台的可视化注释/数据集编辑 mixin。"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QTextBrowser,
    QVBoxLayout, QWidget,
)


class PhyloVisualMixin:
    """由 PhyloDialog 继承；所有方法只依赖对话框属性。"""

    def _node_choices(self) -> list[tuple[str, str]]:
        doc = getattr(self.owner, "doc", None)
        if doc is None:
            return []
        return [(node.id, node.title) for node in doc.root.walk()]

    def _make_node_combo(self) -> QComboBox:
        combo = QComboBox(self)
        for node_id, title in self._node_choices():
            combo.addItem(title, node_id)
        return combo

    def _color_button(self, color: str, setter) -> QPushButton:
        button = QPushButton("颜色", self)
        button.setStyleSheet(
            "QPushButton { background-color: %s; color: white; "
            "border: 1px solid #64748B; border-radius: 4px; padding: 3px 10px; }"
            % color
        )

        def choose() -> None:
            picked = QColorDialog.getColor(QColor(color), self, "选择颜色")
            if picked.isValid():
                setter(picked.name())
                button.setStyleSheet(
                    "QPushButton { background-color: %s; color: white; "
                    "border: 1px solid #64748B; border-radius: 4px; padding: 3px 10px; }"
                    % picked.name()
                )

        button.clicked.connect(choose)
        return button

    def _build_node_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.node_combo = self._make_node_combo()
        form.addRow("节点", self.node_combo)
        self.node_fill = "#FFFFFF"
        self.node_border = "#64748B"
        self.node_text = "#1E293B"
        colors = QWidget(page)
        color_row = QHBoxLayout(colors)
        color_row.setContentsMargins(0, 0, 0, 0)
        color_row.addWidget(QLabel("填充"))
        color_row.addWidget(self._color_button(self.node_fill, lambda v: setattr(self, "node_fill", v)))
        color_row.addWidget(QLabel("边框"))
        color_row.addWidget(self._color_button(self.node_border, lambda v: setattr(self, "node_border", v)))
        color_row.addWidget(QLabel("文字"))
        color_row.addWidget(self._color_button(self.node_text, lambda v: setattr(self, "node_text", v)))
        form.addRow("颜色", colors)
        self.node_shape = QComboBox(page)
        self.node_shape.addItems(["", "round", "rect", "ellipse", "diamond", "hexagon", "dot"])
        self.node_symbol = QLineEdit(page)
        self.node_symbol.setPlaceholderText("★、● 等，可留空")
        form.addRow("形状 / 符号", self._row(self.node_shape, self.node_symbol))
        self.node_heat = QDoubleSpinBox(page)
        self.node_heat.setRange(0, 1)
        self.node_heat.setSingleStep(0.1)
        self.node_stripe = QCheckBox("条纹", page)
        form.addRow("热力图值 / 条纹", self._row(self.node_heat, self.node_stripe))
        layout.addLayout(form)
        buttons = QHBoxLayout()
        add = QPushButton("添加/更新节点样式", page)
        remove = QPushButton("删除选中规则", page)
        add.clicked.connect(self._add_node_rule)
        remove.clicked.connect(self._remove_node_rule)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        self.node_rule_list = QListWidget(page)
        self.node_rule_list.setMinimumHeight(90)
        layout.addWidget(self.node_rule_list)
        self._refresh_node_rules()
        return page

    def _build_branch_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.branch_key = QLineEdit("group", page)
        self.branch_value = QLineEdit(page)
        self.branch_color = "#DC2626"
        self.branch_width = QDoubleSpinBox(page)
        self.branch_width.setRange(0.5, 12)
        self.branch_width.setValue(2.4)
        form.addRow("注释字段 / 值", self._row(self.branch_key, self.branch_value))
        form.addRow("颜色 / 线宽", self._row(
            self._color_button(self.branch_color, lambda v: setattr(self, "branch_color", v)),
            self.branch_width,
        ))
        layout.addLayout(form)
        buttons = QHBoxLayout()
        add = QPushButton("添加分支颜色规则", page)
        remove = QPushButton("删除选中", page)
        add.clicked.connect(self._add_branch_rule)
        remove.clicked.connect(self._remove_branch_rule)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        self.branch_rule_list = QListWidget(page)
        self.branch_rule_list.setMinimumHeight(90)
        layout.addWidget(self.branch_rule_list)
        self._refresh_branch_rules()
        return page

    def _build_highlight_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.highlight_node = self._make_node_combo()
        self.highlight_color = "#FEE2E2"
        self.highlight_opacity = QDoubleSpinBox(page)
        self.highlight_opacity.setRange(0.05, 1.0)
        self.highlight_opacity.setSingleStep(0.05)
        self.highlight_opacity.setValue(0.45)
        form.addRow("节点", self.highlight_node)
        form.addRow("颜色 / 透明度", self._row(
            self._color_button(self.highlight_color, lambda v: setattr(self, "highlight_color", v)),
            self.highlight_opacity,
        ))
        layout.addLayout(form)
        buttons = QHBoxLayout()
        add = QPushButton("添加高亮", page)
        remove = QPushButton("删除选中", page)
        add.clicked.connect(self._add_highlight)
        remove.clicked.connect(self._remove_highlight)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        self.highlight_list = QListWidget(page)
        self.highlight_list.setMinimumHeight(90)
        layout.addWidget(self.highlight_list)
        self._refresh_highlights()
        return page

    def _build_dataset_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.dataset_type = QComboBox(page)
        self.dataset_type.addItems(["COLORSTRIP", "HEATMAP", "SIMPLEBAR", "SYMBOLS", "TEXT", "BINARY"])
        self.dataset_label = QLineEdit(page)
        self.dataset_label.setPlaceholderText("例如：耐药性")
        self.dataset_colors = QLineEdit("#FEE2E2,#FCA5A5,#DC2626", page)
        form.addRow("类型 / 名称", self._row(self.dataset_type, self.dataset_label))
        form.addRow("颜色列表", self.dataset_colors)
        layout.addLayout(form)
        self.dataset_table = QTableWidget(0, 2, page)
        self.dataset_table.setHorizontalHeaderLabels(["节点", "值"])
        for row, (_node_id, title) in enumerate(self._node_choices()):
            self.dataset_table.insertRow(row)
            item = QTableWidgetItem(title)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.dataset_table.setItem(row, 0, item)
            self.dataset_table.setItem(row, 1, QTableWidgetItem(""))
        self.dataset_table.setMinimumHeight(130)
        layout.addWidget(self.dataset_table)
        buttons = QHBoxLayout()
        add = QPushButton("添加数据集", page)
        remove = QPushButton("删除选中", page)
        add.clicked.connect(self._add_dataset)
        remove.clicked.connect(self._remove_dataset)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        self.dataset_list = QListWidget(page)
        self.dataset_list.setMinimumHeight(70)
        layout.addWidget(self.dataset_list)
        self._refresh_datasets()
        return page

    def _build_legend_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        self.legend_table = QTableWidget(0, 2, page)
        self.legend_table.setHorizontalHeaderLabels(["颜色", "文字"])
        for item in self.legend_items_data:
            row = self.legend_table.rowCount()
            self.legend_table.insertRow(row)
            self.legend_table.setItem(row, 0, QTableWidgetItem(str(item.get("color") or "#64748B")))
            self.legend_table.setItem(row, 1, QTableWidgetItem(str(item.get("label") or item.get("text") or "")))
        self.legend_table.setMinimumHeight(100)
        layout.addWidget(self.legend_table)
        buttons = QHBoxLayout()
        add = QPushButton("添加图例行", page)
        remove = QPushButton("删除选中", page)
        add.clicked.connect(self._add_legend_row)
        remove.clicked.connect(self._remove_legend_row)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        hint = QLabel("颜色填 #RRGGBB；也可在“高级 JSON”里编辑完整图例。", page)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return page

    def _build_advanced_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        self.rules_edit = QPlainTextEdit(page)
        self.rules_edit.setPlainText(json.dumps(self.node_rules, ensure_ascii=False, indent=2))
        self.rules_edit.setMinimumHeight(120)
        layout.addWidget(QLabel("节点/注释规则 JSON（高级）"))
        layout.addWidget(self.rules_edit)
        self.datasets_edit = QPlainTextEdit(page)
        self.datasets_edit.setPlainText(json.dumps(self.dataset_items, ensure_ascii=False, indent=2))
        self.datasets_edit.setMinimumHeight(100)
        layout.addWidget(QLabel("数据集 JSON（高级，完整字段）"))
        layout.addWidget(self.datasets_edit)
        self.defs_edit = QPlainTextEdit(page)
        self.defs_edit.setPlaceholderText('<defs><pattern id="phylo_stripe">…</pattern></defs>')
        self.defs_edit.setPlainText(self.plugin.defs or "")
        self.defs_edit.setMinimumHeight(60)
        layout.addWidget(QLabel("SVG <defs>（条纹/渐变图案）"))
        layout.addWidget(self.defs_edit)
        buttons = QHBoxLayout()
        load_rules = QPushButton("从 JSON 载入可视化规则", page)
        load_rules.clicked.connect(self._load_rules_json)
        tutorial = QPushButton("打开数据集教程", page)
        tutorial.clicked.connect(self.show_dataset_tutorial)
        buttons.addWidget(load_rules)
        buttons.addWidget(tutorial)
        layout.addLayout(buttons)
        return page

    def _refresh_node_rules(self) -> None:
        if not hasattr(self, "node_rule_list"):
            return
        self.node_rule_list.clear()
        titles = {node_id: title for node_id, title in self._node_choices()}
        for rule in self.node_rules:
            when = rule.get("when") or {}
            title = titles.get(str(when.get("id")), str(when.get("id") or "全部节点"))
            self.node_rule_list.addItem(f"{title}  →  {json.dumps(rule.get('style') or {}, ensure_ascii=False)}")

    def _legend_items_from_table(self) -> list[dict]:
        items = []
        for row in range(self.legend_table.rowCount()):
            color_item = self.legend_table.item(row, 0)
            label_item = self.legend_table.item(row, 1)
            color = color_item.text().strip() if color_item else ""
            label = label_item.text().strip() if label_item else ""
            if color or label:
                items.append({"color": color or "#64748B", "label": label})
        return items

    def _refresh_visual(self) -> None:
        """把可视化列表立即写回插件并重绘，不必先点“应用并刷新”。"""
        self.plugin.annotation_rules = list(self.node_rules)
        self.plugin.branch_rules = list(self.branch_rule_items)
        self.plugin.highlights = list(self.highlight_items)
        self.plugin.datasets = list(self.dataset_items)
        legend = dict(self.plugin.legend or {})
        legend["items"] = self._legend_items_from_table()
        self.plugin.legend = legend
        if getattr(self, "owner", None) is not None:
            self.owner.refresh_scene(fit=False)

    def _add_node_rule(self) -> None:
        node_id = self.node_combo.currentData()
        if not node_id:
            return
        style = {
            "fill": self.node_fill,
            "border": self.node_border,
            "text_color": self.node_text,
        }
        if self.node_shape.currentText():
            style["shape"] = self.node_shape.currentText()
        if self.node_symbol.text().strip():
            style["symbol"] = self.node_symbol.text().strip()
        if self.node_heat.value() > 0:
            style["heatmap"] = self.node_heat.value()
        if self.node_stripe.isChecked():
            style["stripe"] = "phylo_stripe"
        rule = {"when": {"id": str(node_id)}, "style": style}
        for index, old in enumerate(self.node_rules):
            if isinstance(old.get("when"), dict) and str(old["when"].get("id")) == str(node_id):
                self.node_rules[index] = rule
                break
        else:
            self.node_rules.append(rule)
        self._refresh_node_rules()
        self._sync_advanced_json()
        self._refresh_visual()

    def _remove_node_rule(self) -> None:
        row = self.node_rule_list.currentRow()
        if row >= 0:
            self.node_rules.pop(row)
            self._refresh_node_rules()
            self._sync_advanced_json()
            self._refresh_visual()

    def _refresh_branch_rules(self) -> None:
        if not hasattr(self, "branch_rule_list"):
            return
        self.branch_rule_list.clear()
        for rule in self.branch_rule_items:
            when = rule.get("when") or {}
            annotation = when.get("annotation") or {}
            if isinstance(annotation, dict) and annotation:
                key, value = next(iter(annotation.items()))
            else:
                key, value = "?", "?"
            self.branch_rule_list.addItem(f"{key}={value}  {rule.get('color', '')}")

    def _add_branch_rule(self) -> None:
        key = self.branch_key.text().strip()
        value = self.branch_value.text().strip()
        if not key or not value:
            return
        self.branch_rule_items.append({
            "when": {"annotation": {key: value}},
            "color": self.branch_color,
            "width": self.branch_width.value(),
        })
        self._refresh_branch_rules()
        self._refresh_visual()

    def _remove_branch_rule(self) -> None:
        row = self.branch_rule_list.currentRow()
        if row >= 0:
            self.branch_rule_items.pop(row)
            self._refresh_branch_rules()
            self._refresh_visual()

    def _refresh_highlights(self) -> None:
        if not hasattr(self, "highlight_list"):
            return
        self.highlight_list.clear()
        for item in self.highlight_items:
            match = item.get("match") or {}
            self.highlight_list.addItem(f"{match.get('title', '?')}  {item.get('color', '')}")

    def _add_highlight(self) -> None:
        title = self.highlight_node.currentText()
        if not title:
            return
        self.highlight_items.append({
            "match": {"title": title},
            "color": self.highlight_color,
            "opacity": self.highlight_opacity.value(),
        })
        self._refresh_highlights()
        self._refresh_visual()

    def _remove_highlight(self) -> None:
        row = self.highlight_list.currentRow()
        if row >= 0:
            self.highlight_items.pop(row)
            self._refresh_highlights()
            self._refresh_visual()

    def _refresh_datasets(self) -> None:
        if not hasattr(self, "dataset_list"):
            return
        self.dataset_list.clear()
        for item in self.dataset_items:
            self.dataset_list.addItem(f"{item.get('type', '')} · {item.get('label', '')}")

    def _add_dataset(self) -> None:
        values = {}
        for row in range(self.dataset_table.rowCount()):
            node = self.dataset_table.item(row, 0).text()
            value = self.dataset_table.item(row, 1).text().strip()
            if value:
                values[node] = value
        if not values:
            return
        self.dataset_items.append({
            "type": self.dataset_type.currentText(),
            "label": self.dataset_label.text().strip() or self.dataset_type.currentText(),
            "values": values,
            "colors": [c.strip() for c in self.dataset_colors.text().split(",") if c.strip()],
        })
        self._refresh_datasets()
        self._sync_advanced_json()
        self._refresh_visual()

    def _remove_dataset(self) -> None:
        row = self.dataset_list.currentRow()
        if row >= 0:
            self.dataset_items.pop(row)
            self._refresh_datasets()
            self._sync_advanced_json()
            self._refresh_visual()

    def _add_legend_row(self) -> None:
        self.legend_table.insertRow(self.legend_table.rowCount())
        self._refresh_visual()

    def _remove_legend_row(self) -> None:
        row = self.legend_table.currentRow()
        if row >= 0:
            self.legend_table.removeRow(row)
            self._refresh_visual()

    def _load_rules_json(self) -> None:
        try:
            value = json.loads(self.rules_edit.toPlainText() or "[]")
        except json.JSONDecodeError as exc:
            QMessageBox.warning(self, "规则 JSON 错误", str(exc))
            return
        if not isinstance(value, list):
            QMessageBox.warning(self, "规则 JSON 错误", "必须是数组")
            return
        self.node_rules = [item for item in value if isinstance(item, dict)]
        self._refresh_node_rules()

    def _sync_advanced_json(self) -> None:
        if hasattr(self, "rules_edit"):
            self.rules_edit.setPlainText(json.dumps(self.node_rules, ensure_ascii=False, indent=2))
        if hasattr(self, "datasets_edit"):
            self.datasets_edit.setPlainText(json.dumps(self.dataset_items, ensure_ascii=False, indent=2))

    def show_dataset_tutorial(self) -> None:
        md = Path(self.plugin.runtime_dir or "") / "DATASETS.md"
        if not md.is_file():
            QMessageBox.information(self, "数据集教程", "插件未内置 DATASETS.md。")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("iTOL 数据集写法教程")
        dialog.resize(760, 620)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser(dialog)
        browser.setMarkdown(md.read_text(encoding="utf-8"))
        layout.addWidget(browser)
        close = QPushButton("关闭", dialog)
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

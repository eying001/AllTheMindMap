"""节点形状编辑对话框：由 ``type: "editor"`` 插件启用。

提供矩形/圆角矩形/菱形/三角形/多边形/多角星/钢笔曲线等参数编辑，
并可在同一窗口切换整张导图的连线方式（贝塞尔 / 直角折线）。
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import quoteattr

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from . import fonts, images, shapes
from .plugins import plugin_manager
from .text_gui import NewlineTextEdit


def _preview_pixmap(shape: str, params: dict, width: float, height: float,
                    fill: str = "#E8F1FF", background: str = "#FFFFFF",
                    background_params: dict | None = None) -> QPixmap:
    width = max(40.0, min(360.0, width))
    height = max(30.0, min(300.0, height))
    definition, fill_value = shapes.gradient_def("preview", fill, params)
    canvas_def, canvas_fill = shapes.gradient_def(
        "preview-canvas", background or "#FFFFFF", background_params or {}
    )
    body = shapes.markup(
        shape, {"shape": shape, **params}, 10, 10, width, height,
        fill_value, "#2F5597", 2.0,
    )
    defs = "".join(
        f"<defs>{item}</defs>" for item in (definition, canvas_def) if item
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width + 20:.0f}" height="{height + 20:.0f}">'
        f'{defs}<rect width="100%" height="100%" fill={quoteattr(canvas_fill)}/>'
        f'{body}</svg>'
    )
    pixmap = QPixmap(int(width + 20), int(height + 20))
    pixmap.fill(QColor("#FFFFFF"))
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


class PenCanvas(QWidget):
    """钢笔顶点采集画布：左键添加，右键撤销；显示闭合平滑预览。"""

    MARGIN = 14

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.points: list[tuple[float, float]] = []
        self.pen_aspect = 1.0
        self.smooth = True
        self.on_change = None
        self.setMinimumSize(260, 150)
        self.setStyleSheet("background:#FFFFFF;border:1px dashed #94A3B8;")

    def set_points(self, points: list, aspect: float | None = None) -> None:
        self.points = []
        for item in points or []:
            try:
                self.points.append((float(item[0]), float(item[1])))
            except (TypeError, ValueError, IndexError):
                continue
        if aspect is not None:
            try:
                self.pen_aspect = max(0.05, min(20.0, float(aspect)))
            except (TypeError, ValueError):
                self.pen_aspect = 1.0
        self.update()

    def clear(self) -> None:
        self.points = []
        self.pen_aspect = 1.0
        self.update()
        if callable(self.on_change):
            self.on_change()

    def set_smooth(self, smooth: bool) -> None:
        self.smooth = bool(smooth)
        self.update()

    def undo(self) -> None:
        if self.points:
            self.points.pop()
            self.update()
            if callable(self.on_change):
                self.on_change()

    def _area(self) -> tuple[float, float]:
        return (max(1.0, self.width() - self.MARGIN * 2),
                max(1.0, self.height() - self.MARGIN * 2))

    def mousePressEvent(self, event) -> None:
        area_w, area_h = self._area()
        pos = event.position()
        if event.button() == Qt.MouseButton.RightButton:
            self.undo()
            return
        x = (pos.x() - self.MARGIN) / area_w
        y = (pos.y() - self.MARGIN) / area_h
        if 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
            if not self.points:
                self.pen_aspect = area_w / area_h
            self.points.append((round(x, 4), round(y, 4)))
            self.update()
            if callable(self.on_change):
                self.on_change()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area_w, area_h = self._area()
        rect = QRectF(self.MARGIN, self.MARGIN, area_w, area_h)
        if len(self.points) >= 3:
            body = shapes.markup(
                "pen", {"shape": "pen", "pen_points": self.points,
                        "pen_aspect": self.pen_aspect, "smooth": self.smooth},
                self.MARGIN, self.MARGIN, area_w, area_h,
                "#E8F1FF", "#2F5597", 2.0,
            )
            svg = (
                f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'width="{self.width()}" height="{self.height()}">{body}</svg>'
            )
            renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
            renderer.render(painter, QRectF(0, 0, self.width(), self.height()))
        pen = QPen(QColor("#2F5597"))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(QColor("#FFFFFF"))
        for x, y in shapes.pen_fit_points(self.points, area_w, area_h, self.pen_aspect):
            center = QPointF(self.MARGIN + x, self.MARGIN + y)
            painter.drawEllipse(center, 3.5, 3.5)
        painter.end()


class ShapeDialog(QDialog):
    """逐节点编辑形状参数，并设置整张导图的连线方式。"""

    def __init__(self, owner, node, new_topic: bool = False) -> None:
        super().__init__(owner)
        self.owner = owner
        self.node = node
        self.new_topic = new_topic
        self.setWindowTitle("新建子级主题" if new_topic else "节点样式与形状")
        self.resize(620, 600)
        self.setMinimumSize(420, 320)
        self.setSizeGripEnabled(True)
        params = dict(getattr(node, "shape_params", None) or {})
        self.image_data = dict(getattr(node, "image", None) or {})
        shape = shapes.normalize_shape(getattr(node, "shape", "") or "round")
        allowed = plugin_manager.editor_shapes()
        if shape not in allowed:
            allowed = [shape, *allowed]

        root = QVBoxLayout(self)
        scroll = QScrollArea(self)
        self.scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        title_box = QGroupBox("主题文字", self)
        title_form = QFormLayout(title_box)
        self.title_edit = NewlineTextEdit(str(getattr(node, "title", "")), self)
        title_form.addRow("主题名称", self.title_edit)
        title_form.addRow(QLabel("Shift+Enter 插入 \\n 换行；输入 $\\n 显示字面量 \\n"))
        self.font_family = str(getattr(node, "font_family", "") or "")
        self.font_combo = QComboBox(self)
        self.font_combo.setMaxVisibleItems(30)
        builtin = fonts.bundled_family()
        self.font_combo.addItem("跟随文档 / 主题", "")
        self.font_combo.addItem(f"内置 · {builtin}", builtin)
        for family in fonts.available_families():
            if family != builtin:
                self.font_combo.addItem(family, family)
        font_index = self.font_combo.findData(self.font_family)
        if font_index < 0 and self.font_family:
            self.font_combo.addItem(f"{self.font_family}（本机缺失）", self.font_family)
            font_index = self.font_combo.count() - 1
        self.font_combo.setCurrentIndex(max(0, font_index))
        title_form.addRow("字体", self.font_combo)
        self.font_size = QSpinBox(self)
        self.font_size.setRange(0, 96)
        self.font_size.setSuffix(" px")
        self.font_size.setSpecialValueText("自动")
        self.font_size.setValue(int(getattr(node, "font_size", 0) or 0))
        title_form.addRow("字号", self.font_size)
        self.text_color = str(getattr(node, "text_color", "") or "")
        self.text_color_button = QPushButton(self)
        self.text_color_default = QPushButton("默认", self)
        text_row = QHBoxLayout()
        text_row.addWidget(self.text_color_button, 1)
        text_row.addWidget(self.text_color_default)
        text_widget = QWidget(self)
        text_widget.setLayout(text_row)
        title_form.addRow("文字颜色", text_widget)
        content_layout.addWidget(title_box)

        text_pos_box = QGroupBox("文字位置（相对节点框）", self)
        text_pos_form = QFormLayout(text_pos_box)
        self.text_dx = QDoubleSpinBox(self)
        self.text_dx.setRange(-500, 500)
        self.text_dx.setSuffix(" px")
        self.text_dx.setValue(float(params.get("text_dx") or 0))
        self.text_dy = QDoubleSpinBox(self)
        self.text_dy.setRange(-500, 500)
        self.text_dy.setSuffix(" px")
        self.text_dy.setValue(float(params.get("text_dy") or 0))
        text_pos_form.addRow("偏移 X / Y", self._row(self.text_dx, self.text_dy))
        self.text_align = str(params.get("text_align") or "center")
        self.text_valign = str(params.get("text_valign") or "middle")
        self.text_align_label = QLabel(self)
        horizontal = QHBoxLayout()
        for label, value in (("左对齐", "left"), ("居中对齐", "center"), ("右对齐", "right")):
            button = QPushButton(label, self)
            button.clicked.connect(lambda _=False, v=value: self._set_text_align(v))
            horizontal.addWidget(button)
        vertical = QHBoxLayout()
        for label, value in (("靠上", "top"), ("上下居中", "middle"), ("靠下", "bottom")):
            button = QPushButton(label, self)
            button.clicked.connect(lambda _=False, v=value: self._set_text_valign(v))
            vertical.addWidget(button)
        text_pos_form.addRow(horizontal)
        text_pos_form.addRow(vertical)
        text_pos_form.addRow(self.text_align_label)
        content_layout.addWidget(text_pos_box)

        shape_box = QGroupBox("形状", self)
        shape_form = QFormLayout(shape_box)
        self.shape_combo = QComboBox(self)
        self.shape_combo.addItem("跟随主题默认", "")
        for name in allowed:
            self.shape_combo.addItem(shapes.SHAPE_LABELS.get(name, name), name)
        index = self.shape_combo.findData(shape)
        self.shape_combo.setCurrentIndex(max(0, index))
        shape_form.addRow("类型", self.shape_combo)
        self.image_shape_button = QPushButton("导入 PNG / SVG 图片作为节点形状…", self)
        self.image_shape_button.clicked.connect(self._choose_shape_image)
        shape_form.addRow(self.image_shape_button)
        self.image_shape_label = QLabel(self)
        self.image_shape_label.setWordWrap(True)
        if self.image_data:
            self.image_shape_label.setText(
                f"当前图片：{self.image_data.get('name') or '已嵌入图片'} "
                f"({self.image_data.get('width', '?')}×{self.image_data.get('height', '?')})"
            )
        shape_form.addRow(self.image_shape_label)
        content_layout.addWidget(shape_box)

        color_box = QGroupBox("背景颜色与渐变", self)
        self.color_box = color_box
        color_form = QFormLayout(color_box)
        self.fill_color = str(getattr(node, "fill", "") or "")
        self.fill_button = QPushButton(self)
        self.fill_default = QPushButton("跟随主题", self)
        fill_row = QHBoxLayout()
        fill_row.addWidget(self.fill_button, 1)
        fill_row.addWidget(self.fill_default)
        fill_widget = QWidget(self)
        fill_widget.setLayout(fill_row)
        color_form.addRow("背景/填充色", fill_widget)

        self.gradient_check = QCheckBox("启用形状与背景渐变", self)
        self.gradient_check.setChecked(bool(params.get("gradient")))
        color_form.addRow(self.gradient_check)
        self.gradient_color = str(params.get("gradient_color") or "#FFFFFF")
        self.gradient_button = QPushButton(self)
        color_form.addRow("渐变末端色", self.gradient_button)
        self.gradient_span = QDoubleSpinBox(self)
        self.gradient_span.setRange(1, 100)
        self.gradient_span.setDecimals(0)
        self.gradient_span.setSuffix(" %")
        self.gradient_span.setValue(float(params.get("gradient_span") or 100))
        self.gradient_position = QDoubleSpinBox(self)
        self.gradient_position.setRange(0, 100)
        self.gradient_position.setDecimals(0)
        self.gradient_position.setSuffix(" %")
        self.gradient_position.setValue(float(params.get("gradient_position") if params.get("gradient_position") is not None else 50))
        self.gradient_angle = QDoubleSpinBox(self)
        self.gradient_angle.setRange(0, 360)
        self.gradient_angle.setDecimals(0)
        self.gradient_angle.setSuffix(" °")
        self.gradient_angle.setValue(float(params.get("gradient_angle") or 0))
        color_form.addRow("渐变跨度", self.gradient_span)
        color_form.addRow("渐变位置", self.gradient_position)
        self.gradient_angle.setToolTip("0° 从左到右，90° 从上到下，可任意角度")
        color_form.addRow("渐变方向", self.gradient_angle)
        content_layout.addWidget(color_box)

        canvas_box = QGroupBox("整图背景（画布）", self)
        canvas_form = QFormLayout(canvas_box)
        canvas_cfg = owner.doc.meta.get("canvas_background")
        if not isinstance(canvas_cfg, dict):
            canvas_cfg = {}
        self.canvas_color = str(canvas_cfg.get("color") or "")
        self.canvas_button = QPushButton(self)
        self.canvas_default = QPushButton("跟随主题", self)
        canvas_row = QHBoxLayout()
        canvas_row.addWidget(self.canvas_button, 1)
        canvas_row.addWidget(self.canvas_default)
        canvas_widget = QWidget(self)
        canvas_widget.setLayout(canvas_row)
        canvas_form.addRow("画布颜色", canvas_widget)
        self.canvas_gradient_check = QCheckBox("启用整图背景渐变", self)
        self.canvas_gradient_check.setChecked(bool(canvas_cfg.get("gradient")))
        canvas_form.addRow(self.canvas_gradient_check)
        self.canvas_gradient_color = str(canvas_cfg.get("gradient_color") or "#FFFFFF")
        self.canvas_gradient_button = QPushButton(self)
        canvas_form.addRow("渐变末端色", self.canvas_gradient_button)
        self.canvas_span = QDoubleSpinBox(self)
        self.canvas_span.setRange(1, 100)
        self.canvas_span.setDecimals(0)
        self.canvas_span.setSuffix(" %")
        self.canvas_span.setValue(float(canvas_cfg.get("gradient_span") or 100))
        self.canvas_position = QDoubleSpinBox(self)
        self.canvas_position.setRange(0, 100)
        self.canvas_position.setDecimals(0)
        self.canvas_position.setSuffix(" %")
        self.canvas_position.setValue(float(
            canvas_cfg.get("gradient_position") if canvas_cfg.get("gradient_position") is not None else 50
        ))
        self.canvas_angle = QDoubleSpinBox(self)
        self.canvas_angle.setRange(0, 360)
        self.canvas_angle.setDecimals(0)
        self.canvas_angle.setSuffix(" °")
        self.canvas_angle.setValue(float(canvas_cfg.get("gradient_angle") or 0))
        self.canvas_angle.setToolTip("0° 从左到右，90° 从上到下，可任意角度")
        canvas_form.addRow("渐变跨度", self.canvas_span)
        canvas_form.addRow("渐变位置", self.canvas_position)
        canvas_form.addRow("渐变方向", self.canvas_angle)
        content_layout.addWidget(canvas_box)

        params_box = QGroupBox("尺寸与参数（0 表示自动）", self)
        self.form = QFormLayout(params_box)
        self.width_spin = self._double(0, 1200, params.get("width"), " px")
        self.height_spin = self._double(0, 1200, params.get("height"), " px")
        self.radius_spin = self._double(0, 400, params.get("radius"), " px")
        self.side_spin = self._double(0, 800, params.get("side"), " px")
        self.direction_combo = QComboBox(self)
        for label, value in (("向上", "up"), ("向下", "down"), ("向左", "left"), ("向右", "right")):
            self.direction_combo.addItem(label, value)
        direction = str(params.get("direction") or "up")
        self.direction_combo.setCurrentIndex(max(0, self.direction_combo.findData(direction)))
        self.sides_spin = QSpinBox(self)
        self.sides_spin.setRange(3, 32)
        self.sides_spin.setValue(int(params.get("sides") or 6))
        self.star_spin = QSpinBox(self)
        self.star_spin.setRange(3, 32)
        self.star_spin.setValue(int(params.get("star_points") or 5))
        self.outer_spin = self._double(0, 600, params.get("outer_radius"), " px")
        self.inner_ratio = QDoubleSpinBox(self)
        self.inner_ratio.setRange(0.10, 0.95)
        self.inner_ratio.setSingleStep(0.05)
        self.inner_ratio.setValue(float(params.get("inner_ratio") or 0.45))
        self.rotation_spin = QDoubleSpinBox(self)
        self.rotation_spin.setRange(-180, 180)
        self.rotation_spin.setSuffix(" °")
        self.rotation_spin.setValue(float(params.get("rotation") or 0))

        self.form.addRow("宽度", self.width_spin)
        self.form.addRow("高度", self.height_spin)
        self.form.addRow("圆角弧度", self.radius_spin)
        self.form.addRow("菱形边长", self.side_spin)
        self.form.addRow("三角形朝向", self.direction_combo)
        self.form.addRow("多边形边数", self.sides_spin)
        self.form.addRow("星角数量", self.star_spin)
        self.form.addRow("外接半径", self.outer_spin)
        self.form.addRow("内外半径比", self.inner_ratio)
        self.form.addRow("旋转角度", self.rotation_spin)
        content_layout.addWidget(params_box)

        self.pen_box = QGroupBox("钢笔顶点（左键添加，右键撤销）", self)
        pen_layout = QVBoxLayout(self.pen_box)
        self.pen_canvas = PenCanvas(self)
        self.pen_canvas.set_points(
            params.get("pen_points") or [], params.get("pen_aspect")
        )
        self.pen_canvas.set_smooth(bool(params.get("smooth", True)))
        pen_layout.addWidget(self.pen_canvas)
        pen_buttons = QHBoxLayout()
        self.pen_undo = QPushButton("撤销上一点", self)
        self.pen_clear = QPushButton("清空", self)
        self.pen_smooth = QCheckBox("平滑闭合", self)
        self.pen_smooth.setChecked(bool(params.get("smooth", True)))
        pen_buttons.addWidget(self.pen_undo)
        pen_buttons.addWidget(self.pen_clear)
        pen_buttons.addWidget(self.pen_smooth)
        pen_buttons.addStretch(1)
        pen_layout.addLayout(pen_buttons)
        content_layout.addWidget(self.pen_box)

        preview_box = QGroupBox("预览", self)
        preview_layout = QVBoxLayout(preview_box)
        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(130)
        preview_layout.addWidget(self.preview)
        content_layout.addWidget(preview_box)

        routing_box = QGroupBox("连线方式（整张导图）", self)
        routing_form = QFormLayout(routing_box)
        self.routing_combo = QComboBox(self)
        self.routing_combo.addItem("贝塞尔曲线", "bezier")
        self.routing_combo.addItem("直角折线", "orthogonal")
        current = str(getattr(owner.doc, "meta", {}).get("edge_routing") or "")
        if current not in ("bezier", "orthogonal"):
            current = plugin_manager.default_edge_routing()
        self.routing_combo.setCurrentIndex(max(0, self.routing_combo.findData(current)))
        routing_form.addRow("样式", self.routing_combo)
        content_layout.addWidget(routing_box)

        edge_box = QGroupBox("连线颜色与虚线（整张导图）", self)
        edge_form = QFormLayout(edge_box)
        edge = owner.doc.meta.get("edge_style")
        if not isinstance(edge, dict):
            edge = {}
        self._edge_touched = False
        self._has_edge_style = bool(edge)
        self.edge_color = str(edge.get("color") or "#94A3B8")
        self.edge_color_button = QPushButton(self)
        edge_form.addRow("颜色", self.edge_color_button)
        self.edge_width = QDoubleSpinBox(self)
        self.edge_width.setRange(0.25, 12.0)
        self.edge_width.setDecimals(2)
        self.edge_width.setSingleStep(0.25)
        self.edge_width.setSuffix(" pt")
        width_pt = edge.get("width_pt")
        if width_pt is None and edge.get("width") is not None:
            try:
                width_pt = float(edge["width"]) * 72.0 / 96.0
            except (TypeError, ValueError):
                width_pt = 1.0
        self.edge_width.setValue(float(width_pt or 1.0))
        edge_form.addRow("粗细", self.edge_width)
        self.edge_dash = QComboBox(self)
        for label, value in (
            ("实线", "solid"),
            ("短横线虚线", "dash"),
            ("点虚线", "dot"),
            ("横杠与点交叉", "dashdot"),
        ):
            self.edge_dash.addItem(label, value)
        dash = str(edge.get("dash") or "solid")
        self.edge_dash.setCurrentIndex(max(0, self.edge_dash.findData(dash)))
        edge_form.addRow("虚线类型", self.edge_dash)
        self.edge_density = QDoubleSpinBox(self)
        self.edge_density.setRange(0.25, 3.0)
        self.edge_density.setDecimals(2)
        self.edge_density.setSingleStep(0.05)
        self.edge_density.setSuffix(" ×")
        self.edge_density.setValue(float(edge.get("density") or 1.0))
        self.edge_width.setToolTip("常用磅值：0.5、0.75、1、1.5、2、2.25、3、4.5、6 pt")
        self.edge_density.setToolTip("0.25–3 倍；数值越大虚线间隔越长")
        edge_form.addRow("虚线密度", self.edge_density)
        content_layout.addWidget(edge_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons = buttons
        self.reset_button = QPushButton("恢复默认形状", self)
        buttons.addButton(self.reset_button, QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        self.reset_button.clicked.connect(self._reset)
        root.addWidget(buttons)

        for widget in (self.width_spin, self.height_spin, self.radius_spin,
                       self.side_spin, self.outer_spin, self.inner_ratio,
                       self.rotation_spin):
            widget.valueChanged.connect(self._refresh)
        for widget in (self.sides_spin, self.star_spin):
            widget.valueChanged.connect(self._refresh)
        self.shape_combo.currentIndexChanged.connect(self._refresh)
        self.direction_combo.currentIndexChanged.connect(self._refresh)
        self.pen_smooth.stateChanged.connect(self._pen_smooth_changed)
        self.pen_undo.clicked.connect(self.pen_canvas.undo)
        self.pen_clear.clicked.connect(self.pen_canvas.clear)
        self.pen_canvas.on_change = self._refresh
        self.fill_button.clicked.connect(self._choose_fill)
        self.fill_default.clicked.connect(self._clear_fill)
        self.gradient_button.clicked.connect(self._choose_gradient)
        self.gradient_check.stateChanged.connect(self._refresh_gradient_controls)
        for widget in (self.gradient_span, self.gradient_position,
                       self.gradient_angle):
            widget.valueChanged.connect(self._refresh)
        self.text_color_button.clicked.connect(self._choose_text_color)
        self.text_color_default.clicked.connect(self._clear_text_color)
        self.canvas_button.clicked.connect(self._choose_canvas)
        self.canvas_default.clicked.connect(self._clear_canvas)
        self.canvas_gradient_button.clicked.connect(self._choose_canvas_gradient)
        self.canvas_gradient_check.stateChanged.connect(self._refresh_gradient_controls)
        for widget in (self.canvas_span, self.canvas_position, self.canvas_angle):
            widget.valueChanged.connect(self._refresh)
        self.edge_color_button.clicked.connect(self._choose_edge_color)
        self.edge_width.valueChanged.connect(self._mark_edge_touched)
        self.edge_dash.currentIndexChanged.connect(self._mark_edge_touched)
        self.edge_density.valueChanged.connect(self._mark_edge_touched)
        self._sync_color_buttons()

        self._refresh()

    # ------------------------------------------------------------------
    @staticmethod
    def _row(first: QWidget, second: QWidget) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(first)
        row.addWidget(second)
        return widget

    def _double(self, minimum: float, maximum: float, value, suffix: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(self)
        spin.setRange(minimum, maximum)
        spin.setDecimals(1)
        spin.setSuffix(suffix)
        try:
            spin.setValue(float(value or 0))
        except (TypeError, ValueError):
            spin.setValue(0)
        return spin

    def _paint_button(self, button: QPushButton, color: str, empty_text: str) -> None:
        if not color:
            button.setText(empty_text)
            button.setStyleSheet("")
            return
        qcolor = QColor(color)
        if not qcolor.isValid():
            button.setText(color)
            button.setStyleSheet("")
            return
        text = "#FFFFFF" if qcolor.lightness() < 140 else "#0F172A"
        button.setText(color.upper())
        button.setStyleSheet(
            f"background-color: {color}; color: {text}; "
            f"border: 1px solid #64748B; padding: 3px;"
        )

    def _pen_smooth_changed(self, *_args) -> None:
        self.pen_canvas.set_smooth(self.pen_smooth.isChecked())
        self._refresh()

    def _sync_color_buttons(self) -> None:
        self._paint_button(self.fill_button, self.fill_color, "选择颜色…")
        self._paint_button(self.gradient_button, self.gradient_color, "选择颜色")
        self._paint_button(self.edge_color_button, self.edge_color, "跟随主题")
        self._paint_button(self.canvas_button, self.canvas_color, "选择颜色…")
        self._paint_button(self.canvas_gradient_button, self.canvas_gradient_color, "选择颜色")
        self._paint_button(self.text_color_button, self.text_color, "跟随主题")
        self._refresh_gradient_controls()

    def _choose_fill(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.fill_color or "#E8F1FF"), self, "选择背景/填充颜色"
        )
        if color.isValid():
            self.fill_color = color.name()
            self._sync_color_buttons()
            self._refresh()

    def _clear_fill(self) -> None:
        self.fill_color = ""
        self._sync_color_buttons()
        self._refresh()

    def _choose_text_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.text_color or "#22303F"), self, "选择文字颜色"
        )
        if color.isValid():
            self.text_color = color.name()
            self._sync_color_buttons()

    def _clear_text_color(self) -> None:
        self.text_color = ""
        self._sync_color_buttons()

    def _choose_canvas(self) -> None:
        result = getattr(self.owner, "layout_result", None)
        default = (result.background if result is not None else "") or "#FFFFFF"
        color = QColorDialog.getColor(
            QColor(self.canvas_color or default), self, "选择整图背景颜色"
        )
        if color.isValid():
            self.canvas_color = color.name()
            self._sync_color_buttons()
            self._refresh()

    def _clear_canvas(self) -> None:
        self.canvas_color = ""
        self._sync_color_buttons()
        self._refresh()

    def _choose_canvas_gradient(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.canvas_gradient_color or "#FFFFFF"), self, "选择整图渐变末端颜色"
        )
        if color.isValid():
            self.canvas_gradient_color = color.name()
            self._sync_color_buttons()
            self._refresh()

    def _choose_gradient(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.gradient_color or "#FFFFFF"), self, "选择渐变末端颜色"
        )
        if color.isValid():
            self.gradient_color = color.name()
            self._sync_color_buttons()
            self._refresh()

    def _choose_edge_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.edge_color or "#94A3B8"), self, "选择连线颜色"
        )
        if color.isValid():
            self.edge_color = color.name()
            self._edge_touched = True
            self._sync_color_buttons()

    def _mark_edge_touched(self, *_args) -> None:
        self._edge_touched = True

    def _refresh_gradient_controls(self, *_args) -> None:
        enabled = self.gradient_check.isChecked()
        for widget in (self.gradient_button, self.gradient_span,
                       self.gradient_position, self.gradient_angle):
            widget.setEnabled(enabled)
        canvas_enabled = self.canvas_gradient_check.isChecked()
        for widget in (self.canvas_gradient_button, self.canvas_span,
                       self.canvas_position, self.canvas_angle):
            widget.setEnabled(canvas_enabled)
        if hasattr(self, "preview"):
            self._refresh()

    def _canvas_gradient_params(self) -> dict:
        if not self.canvas_gradient_check.isChecked():
            return {}
        return {
            "gradient": True,
            "gradient_color": self.canvas_gradient_color or "#FFFFFF",
            "gradient_span": round(self.canvas_span.value(), 1),
            "gradient_position": round(self.canvas_position.value(), 1),
            "gradient_angle": round(self.canvas_angle.value(), 1),
        }

    def _gradient_params(self) -> dict:
        if not self.gradient_check.isChecked():
            return {}
        return {
            "gradient": True,
            "gradient_color": self.gradient_color or "#FFFFFF",
            "gradient_span": round(self.gradient_span.value(), 1),
            "gradient_position": round(self.gradient_position.value(), 1),
            "gradient_angle": round(self.gradient_angle.value(), 1),
        }

    def _accept(self) -> None:
        if self._shape() == "image" and not self.image_data:
            QMessageBox.information(self, "图片形状", "请先导入 PNG 或 SVG 图片。")
            return
        self.apply()
        self.accept()

    def _shape(self) -> str:
        return shapes.normalize_shape(self.shape_combo.currentData() or "round")

    def _theme_default(self) -> bool:
        return not self.shape_combo.currentData()

    def _params(self) -> dict:
        if self._theme_default():
            return {}
        shape = self._shape()
        out: dict = {}
        for key, spin in (("width", self.width_spin), ("height", self.height_spin),
                          ("radius", self.radius_spin), ("side", self.side_spin),
                          ("outer_radius", self.outer_spin)):
            if spin.value() > 0:
                out[key] = round(spin.value(), 2)
        if abs(self.rotation_spin.value()) > 0.01:
            out["rotation"] = round(self.rotation_spin.value(), 1)
        if shape == "triangle":
            out["direction"] = str(self.direction_combo.currentData())
        if shape == "polygon":
            out["sides"] = self.sides_spin.value()
        if shape == "star":
            out["star_points"] = self.star_spin.value()
            out["inner_ratio"] = round(self.inner_ratio.value(), 2)
        if shape == "pen":
            points = list(self.pen_canvas.points)
            if points:
                out["pen_points"] = points
                out["pen_aspect"] = round(self.pen_canvas.pen_aspect, 4)
            out["smooth"] = self.pen_smooth.isChecked()
        return out

    def _current_size(self) -> tuple[float, float]:
        width = self.width_spin.value()
        height = self.height_spin.value()
        if width <= 0 or height <= 0:
            from types import SimpleNamespace

            probe = SimpleNamespace(shape=self._shape(), shape_params=self._params())
            auto_w, auto_h = shapes.node_box(probe, None, 150.0, 100.0)
            width = width if width > 0 else auto_w
            height = height if height > 0 else auto_h
        return width, height

    def _choose_shape_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择节点形状图片", "",
            "图片 (*.png *.jpg *.jpeg *.webp *.svg);;所有文件 (*.*)",
        )
        if not path:
            return
        try:
            self.image_data = images.read_image_file(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导入图片失败", f"{type(exc).__name__}: {exc}")
            return
        index = self.shape_combo.findData("image")
        if index < 0:
            self.shape_combo.addItem(shapes.SHAPE_LABELS.get("image", "图片形状"), "image")
            index = self.shape_combo.count() - 1
        self.shape_combo.setCurrentIndex(index)
        if self.width_spin.value() <= 0 or self.height_spin.value() <= 0:
            try:
                width = float(self.image_data.get("width") or 0)
                height = float(self.image_data.get("height") or 0)
            except (TypeError, ValueError):
                width = height = 0
            if width > 0 and height > 0:
                scale = min(240.0 / width, 180.0 / height, 1.0)
                self.width_spin.setValue(max(40.0, round(width * scale)))
                self.height_spin.setValue(max(30.0, round(height * scale)))
        self.image_shape_label.setText(
            f"当前图片：{self.image_data.get('name') or Path(path).name} "
            f"({self.image_data.get('width', '?')}×{self.image_data.get('height', '?')})"
        )
        self._refresh()

    def _set_text_align(self, value: str) -> None:
        self.text_align = value
        self._sync_text_position_label()

    def _set_text_valign(self, value: str) -> None:
        self.text_valign = value
        self._sync_text_position_label()

    def _sync_text_position_label(self) -> None:
        labels_h = {"left": "左对齐", "center": "居中", "right": "右对齐"}
        labels_v = {"top": "靠上", "middle": "上下居中", "bottom": "靠下"}
        self.text_align_label.setText(
            f"当前：{labels_h.get(self.text_align, '居中')} · "
            f"{labels_v.get(self.text_valign, '上下居中')}"
        )

    def _text_params(self) -> dict:
        return {
            "text_dx": round(self.text_dx.value(), 2),
            "text_dy": round(self.text_dy.value(), 2),
            "text_align": self.text_align,
            "text_valign": self.text_valign,
        }

    def _image_preview(self) -> QPixmap:
        try:
            data = images.to_bytes(self.image_data)
        except Exception:  # noqa: BLE001
            return QPixmap()
        if not data:
            return QPixmap()
        mime = str(self.image_data.get("mime") or "")
        if "svg" in mime:
            renderer = QSvgRenderer(QByteArray(data))
            if renderer.isValid():
                image = QImage(300, 200, QImage.Format.Format_ARGB32)
                image.fill(QColor("#FFFFFF"))
                painter = QPainter(image)
                renderer.render(painter, QRectF(0, 0, 300, 200))
                painter.end()
                return QPixmap.fromImage(image)
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            return pixmap.scaled(300, 200, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        return QPixmap()

    def _refresh(self) -> None:
        shape = self._shape()
        self._sync_text_position_label()
        is_image = shape == "image"
        self.color_box.setEnabled(not is_image)
        self.text_color_button.setEnabled(not is_image)
        self.text_color_default.setEnabled(not is_image)
        self.image_shape_button.setEnabled(True)
        rows = {
            "radius": self.radius_spin,
            "side": self.side_spin,
            "direction": self.direction_combo,
            "sides": self.sides_spin,
            "star_points": self.star_spin,
            "outer_radius": self.outer_spin,
            "inner_ratio": self.inner_ratio,
            "rotation": self.rotation_spin,
        }
        visible = {
            "radius": shape in ("round",),
            "side": shape == "diamond",
            "direction": shape == "triangle",
            "sides": shape == "polygon",
            "star_points": shape == "star",
            "outer_radius": shape in ("polygon", "star"),
            "inner_ratio": shape == "star",
            "rotation": shape in ("triangle", "polygon", "star", "hexagon"),
        }
        for key, widget in rows.items():
            self.form.setRowVisible(widget, visible[key])
        self.pen_box.setVisible(shape == "pen")
        if is_image:
            self.preview.setPixmap(self._image_preview())
            return
        width, height = self._current_size()
        preview_params = {**self._params(), **self._gradient_params()}
        preview_fill = self.fill_color
        if not preview_fill:
            result = getattr(self.owner, "layout_result", None)
            item = result.by_id.get(self.node.id) if result is not None else None
            preview_fill = (item.fill if item is not None else "") or "#E8F1FF"
        if preview_fill.startswith("url("):
            preview_fill = "#E8F1FF"
        result = getattr(self.owner, "layout_result", None)
        preview_bg = self.canvas_color or (
            (result.background if result is not None else "") or "#FFFFFF"
        )
        if preview_bg.startswith("url("):
            preview_bg = "#FFFFFF"
        self.preview.setPixmap(_preview_pixmap(
            shape, preview_params, width, height, preview_fill,
            preview_bg, self._canvas_gradient_params(),
        ))

    def _reset(self) -> None:
        self.shape_combo.setCurrentIndex(0)
        for spin in (self.width_spin, self.height_spin, self.radius_spin,
                     self.side_spin, self.outer_spin, self.inner_ratio,
                     self.rotation_spin):
            spin.setValue(0)
        self.pen_canvas.clear()
        self.text_dx.setValue(0)
        self.text_dy.setValue(0)
        self.text_align = "center"
        self.text_valign = "middle"
        self._refresh()

    def apply(self) -> None:
        previous_shape = str(getattr(self.node, "shape", "") or "")
        title = self.title_edit.text().strip() or "主题"
        self.node.title = title
        self.node.font_family = str(self.font_combo.currentData() or "")
        self.node.font_size = self.font_size.value() or None
        self.node.text_color = self.text_color
        gradient = self._gradient_params()
        text_params = self._text_params()
        if self._theme_default():
            self.node.shape = ""
            self.node.shape_params = {**gradient, **text_params}
        else:
            self.node.shape = self._shape()
            self.node.shape_params = {**self._params(), **gradient, **text_params}
        if self.node.shape == "image":
            self.node.image = dict(self.image_data)
            # 图片形状本身决定颜色，颜色字段不可修改
            self.node.fill = ""
            self.node.border = ""
        else:
            self.node.fill = self.fill_color
            if previous_shape == "image" and self.node.shape != "image":
                # 从图片形状切回普通形状时移除作为底图的图片
                self.node.image = {}
        canvas_gradient = self._canvas_gradient_params()
        if self.canvas_color or canvas_gradient:
            canvas_meta = {"color": self.canvas_color or "", **canvas_gradient}
            self.owner.doc.meta["canvas_background"] = canvas_meta
        else:
            self.owner.doc.meta.pop("canvas_background", None)
        routing = str(self.routing_combo.currentData() or "bezier")
        self.owner.doc.meta["edge_routing"] = routing
        if self._edge_touched or self._has_edge_style:
            self.owner.doc.meta["edge_style"] = {
                "color": self.edge_color or "",
                "width_pt": round(self.edge_width.value(), 2),
                "dash": str(self.edge_dash.currentData() or "solid"),
                "density": round(self.edge_density.value(), 2),
            }

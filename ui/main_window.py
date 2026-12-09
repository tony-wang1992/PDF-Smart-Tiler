"""主窗口：窗口任意位置拖曳导入、参数控制面板、可视化分割画布、矢量导出与 1:1 直接打印。"""

from __future__ import annotations

import copy
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional, Tuple

from PySide6.QtCore import QMarginsF, QSize, QSizeF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QImage,
    QKeySequence,
    QPageLayout,
    QPageSize,
    QPainter,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.app_info import APP_DISPLAY_TITLE, APP_VERSION, get_resource_path
from core.config_store import (
    apply_preferences_to_config,
    load_preferences,
    save_preferences,
)
from core.models import (
    PAPER_PRESETS_MM,
    PaperOrientation,
    SplitMode,
    TileConfig,
    TilingPlan,
    detect_standard_size_label,
)
from core.tiler_engine import (
    compute_centered_offset,
    compute_tiling_plan,
    detect_blank_tiles,
    export_tiled_pdf,
    get_pdf_info,
    render_page_to_pil,
)
from ui.canvas_widget import TileCanvasView
from ui.theme import DARK_THEME, LIGHT_THEME

if TYPE_CHECKING:
    from PIL import Image


class CalibrationDialog(QDialog):
    """打印机 1:1 物理尺寸实测微调校准对话框。"""

    def __init__(self, cal_x: float, cal_y: float, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("打印机 1:1 物理微调校准")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        tip = QLabel(
            "如果打印出来的 100.0 mm 校验标尺经钢尺实测略有偏差\n"
            "（例如激光打印机热定影导致纸张微缩），请输入实测长度，\n"
            "程序将自动换算补偿系数，确保真实 1:1 精度。"
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)

        form = QFormLayout()
        self.spin_meas_x = QDoubleSpinBox()
        self.spin_meas_x.setRange(80.0, 120.0)
        self.spin_meas_x.setDecimals(2)
        self.spin_meas_x.setSingleStep(0.1)
        self.spin_meas_x.setSuffix(" mm")
        self.spin_meas_x.setValue(round(100.0 / max(0.5, cal_x), 2))
        form.addRow("水平方向 100mm 实测值：", self.spin_meas_x)

        self.spin_meas_y = QDoubleSpinBox()
        self.spin_meas_y.setRange(80.0, 120.0)
        self.spin_meas_y.setDecimals(2)
        self.spin_meas_y.setSingleStep(0.1)
        self.spin_meas_y.setSuffix(" mm")
        self.spin_meas_y.setValue(round(100.0 / max(0.5, cal_y), 2))
        form.addRow("垂直方向 100mm 实测值：", self.spin_meas_y)

        self.lbl_factor = QLabel("")
        self.lbl_factor.setObjectName("MutedLabel")
        form.addRow("计算补偿系数：", self.lbl_factor)
        layout.addLayout(form)

        btn_reset = QPushButton("恢复默认 (100.00 mm / 1.0000)")
        btn_reset.clicked.connect(self._reset)
        layout.addWidget(btn_reset)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.spin_meas_x.valueChanged.connect(self._update_preview)
        self.spin_meas_y.valueChanged.connect(self._update_preview)
        self._update_preview()

    def _reset(self) -> None:
        self.spin_meas_x.setValue(100.0)
        self.spin_meas_y.setValue(100.0)

    def _update_preview(self) -> None:
        cx, cy = self.get_factors()
        self.lbl_factor.setText(f"X = {cx:.4f} ({cx * 100:.2f}%)  |  Y = {cy:.4f} ({cy * 100:.2f}%)")

    def get_factors(self) -> Tuple[float, float]:
        return (100.0 / self.spin_meas_x.value(), 100.0 / self.spin_meas_y.value())


class MainWindow(QMainWindow):
    """PDF智能分割主窗口。"""

    APP_TITLE = APP_DISPLAY_TITLE

    def __init__(self, initial_pdf: Optional[str] = None) -> None:
        super().__init__()
        self.setWindowTitle(self.APP_TITLE)
        icon_path = get_resource_path("assets/app_icon.ico")
        if not icon_path.is_file():
            icon_path = get_resource_path("assets/app_icon.png")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1340, 840)
        self.setMinimumSize(1020, 660)
        # 窗口任意位置均支持拖曳导入 PDF
        self.setAcceptDrops(True)

        self.config = TileConfig()
        prefs = load_preferences()
        apply_preferences_to_config(self.config, prefs)
        self._dark_mode = bool(prefs.get("dark_mode", False))

        self._pdf_path: Optional[Path] = None
        self._page_count: int = 0
        self._page_sizes_mm: List[Tuple[float, float]] = []
        self._current_page: int = 0
        self._current_pil: Optional[Image.Image] = None
        self._plan: Optional[TilingPlan] = None
        self._syncing_ui: bool = False

        # 撤销/重做栈（记录 offset / custom splits / disabled_tiles 快照）
        self._undo_stack: List[dict] = []
        self._redo_stack: List[dict] = []

        self._build_toolbar()
        self._build_body()
        self._build_statusbar()
        self._apply_theme()
        self._sync_ui_from_config()
        self._update_action_states()

        if initial_pdf and Path(initial_pdf).is_file():
            QTimer.singleShot(120, lambda: self.load_pdf(initial_pdf))

    # ---------------- 顶部工具栏 ----------------
    def _build_toolbar(self) -> None:
        tb = QToolBar("主工具栏", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)

        self.act_open = QAction("打开 PDF", self)
        self.act_open.setShortcut(QKeySequence.StandardKey.Open)
        self.act_open.triggered.connect(self.open_pdf_dialog)
        tb.addAction(self.act_open)

        tb.addSeparator()

        self.btn_prev_page = QPushButton("◀ 上一页")
        self.btn_prev_page.clicked.connect(lambda: self.goto_page(self._current_page - 1))
        tb.addWidget(self.btn_prev_page)

        self.spin_page = QSpinBox()
        self.spin_page.setMinimum(1)
        self.spin_page.setMaximum(1)
        self.spin_page.setPrefix("第 ")
        self.spin_page.setSuffix(" 页")
        self.spin_page.valueChanged.connect(self._on_page_spin_changed)
        tb.addWidget(self.spin_page)

        self.lbl_page_total = QLabel(" / 0 ")
        self.lbl_page_total.setObjectName("MutedLabel")
        tb.addWidget(self.lbl_page_total)

        self.btn_next_page = QPushButton("下一页 ▶")
        self.btn_next_page.clicked.connect(lambda: self.goto_page(self._current_page + 1))
        tb.addWidget(self.btn_next_page)

        tb.addSeparator()

        act_zoom_out = QAction("缩小", self)
        act_zoom_out.setShortcut(QKeySequence.StandardKey.ZoomOut)
        act_zoom_out.triggered.connect(lambda: self.canvas.zoom_by(1.0 / 1.2))
        tb.addAction(act_zoom_out)

        act_zoom_fit = QAction("适应窗口", self)
        act_zoom_fit.setShortcut("Ctrl+0")
        act_zoom_fit.triggered.connect(lambda: self.canvas.fit_to_window())
        tb.addAction(act_zoom_fit)

        act_zoom_in = QAction("放大", self)
        act_zoom_in.setShortcut(QKeySequence.StandardKey.ZoomIn)
        act_zoom_in.triggered.connect(lambda: self.canvas.zoom_by(1.2))
        tb.addAction(act_zoom_in)

        tb.addSeparator()

        self.act_undo = QAction("撤销", self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_undo.triggered.connect(self.undo)
        tb.addAction(self.act_undo)

        self.act_redo = QAction("重做", self)
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.act_redo.triggered.connect(self.redo)
        tb.addAction(self.act_redo)

        tb.addSeparator()

        self.act_theme = QAction("切换深色/浅色", self)
        self.act_theme.triggered.connect(self.toggle_theme)
        tb.addAction(self.act_theme)

        # 右侧导出与打印快捷入口
        spacer = QWidget()
        from PySide6.QtWidgets import QSizePolicy

        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        self.act_export = QAction("导出 1:1 拼接 PDF", self)
        self.act_export.setShortcut(QKeySequence.StandardKey.Save)
        self.act_export.triggered.connect(self.export_pdf_dialog)
        tb.addAction(self.act_export)

        self.act_print = QAction("直接打印 (100%)", self)
        self.act_print.setShortcut(QKeySequence.StandardKey.Print)
        self.act_print.triggered.connect(self.print_tiled_pdf)
        tb.addAction(self.act_print)

    # ---------------- 主体布局 ----------------
    def _build_body(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(2)

        # 左侧参数控制面板（可滚动）
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(346)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        panel = QWidget()
        p_layout = QVBoxLayout(panel)
        p_layout.setContentsMargins(12, 10, 12, 14)
        p_layout.setSpacing(10)

        # 1. 图纸信息卡片
        grp_info = QGroupBox("图纸信息")
        info_lay = QVBoxLayout(grp_info)
        self.lbl_file_name = QLabel("未导入 PDF（可直接拖曳文件至窗口任意位置）")
        self.lbl_file_name.setWordWrap(True)
        self.lbl_doc_size = QLabel("原图尺寸：—")
        self.lbl_doc_size.setObjectName("MutedLabel")
        self.lbl_plan_badge = QLabel("等待导入图纸...")
        self.lbl_plan_badge.setObjectName("BadgeInfo")
        self.lbl_plan_badge.setWordWrap(True)
        info_lay.addWidget(self.lbl_file_name)
        info_lay.addWidget(self.lbl_doc_size)
        info_lay.addWidget(self.lbl_plan_badge)
        p_layout.addWidget(grp_info)

        # 2. 纸张与 1:1 比例设置
        grp_paper = QGroupBox("纸张与 1:1 比例")
        paper_form = QFormLayout(grp_paper)
        paper_form.setSpacing(8)

        self.combo_paper = QComboBox()
        for name in PAPER_PRESETS_MM.keys():
            self.combo_paper.addItem(name)
        self.combo_paper.currentTextChanged.connect(self._on_paper_changed)
        paper_form.addRow("输出纸张：", self.combo_paper)

        # 自定义纸张尺寸（仅选中自定义时显示）
        self.custom_paper_row = QWidget()
        cp_lay = QHBoxLayout(self.custom_paper_row)
        cp_lay.setContentsMargins(0, 0, 0, 0)
        self.spin_custom_w = QDoubleSpinBox()
        self.spin_custom_w.setRange(50.0, 1500.0)
        self.spin_custom_w.setSuffix(" mm")
        self.spin_custom_w.valueChanged.connect(self._on_config_control_changed)
        self.spin_custom_h = QDoubleSpinBox()
        self.spin_custom_h.setRange(50.0, 1500.0)
        self.spin_custom_h.setSuffix(" mm")
        self.spin_custom_h.valueChanged.connect(self._on_config_control_changed)
        cp_lay.addWidget(self.spin_custom_w)
        cp_lay.addWidget(QLabel("×"))
        cp_lay.addWidget(self.spin_custom_h)
        paper_form.addRow("自定义尺寸：", self.custom_paper_row)

        # 纸张方向分段按钮
        orient_box = QWidget()
        o_lay = QHBoxLayout(orient_box)
        o_lay.setContentsMargins(0, 0, 0, 0)
        o_lay.setSpacing(4)
        self.orient_group = QButtonGroup(self)
        self.btn_ori_auto = self._make_seg_btn("自动最优")
        self.btn_ori_port = self._make_seg_btn("纵向")
        self.btn_ori_land = self._make_seg_btn("横向")
        self.orient_group.addButton(self.btn_ori_auto, 0)
        self.orient_group.addButton(self.btn_ori_port, 1)
        self.orient_group.addButton(self.btn_ori_land, 2)
        self.orient_group.idClicked.connect(self._on_orientation_clicked)
        o_lay.addWidget(self.btn_ori_auto)
        o_lay.addWidget(self.btn_ori_port)
        o_lay.addWidget(self.btn_ori_land)
        paper_form.addRow("纸张方向：", orient_box)

        # 比例控制（默认严格 100.0% = 1:1）
        scale_row = QWidget()
        s_lay = QHBoxLayout(scale_row)
        s_lay.setContentsMargins(0, 0, 0, 0)
        s_lay.setSpacing(6)
        self.spin_scale = QDoubleSpinBox()
        self.spin_scale.setRange(10.0, 500.0)
        self.spin_scale.setDecimals(1)
        self.spin_scale.setSingleStep(5.0)
        self.spin_scale.setSuffix(" %")
        self.spin_scale.valueChanged.connect(self._on_config_control_changed)
        btn_1to1 = QPushButton("1:1")
        btn_1to1.setFixedWidth(48)
        btn_1to1.setToolTip("一键恢复严格 1:1 原比例 (100.0%)")
        btn_1to1.clicked.connect(lambda: self.spin_scale.setValue(100.0))
        s_lay.addWidget(self.spin_scale)
        s_lay.addWidget(btn_1to1)
        paper_form.addRow("打印比例：", scale_row)

        self.btn_calibrate = QPushButton("打印机 1:1 物理微调校准...")
        self.btn_calibrate.clicked.connect(self.open_calibration_dialog)
        paper_form.addRow("", self.btn_calibrate)
        p_layout.addWidget(grp_paper)

        # 3. 可视化分割模式与边距/重叠
        grp_split = QGroupBox("分割方式与可视化操作")
        sp_lay = QVBoxLayout(grp_split)
        sp_lay.setSpacing(8)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(4)
        self.mode_group = QButtonGroup(self)
        self.btn_mode_grid = self._make_seg_btn("1:1 智能网格")
        self.btn_mode_custom = self._make_seg_btn("自由拖动分割线")
        self.mode_group.addButton(self.btn_mode_grid, 0)
        self.mode_group.addButton(self.btn_mode_custom, 1)
        self.mode_group.idClicked.connect(self._on_mode_clicked)
        mode_row.addWidget(self.btn_mode_grid)
        mode_row.addWidget(self.btn_mode_custom)
        sp_lay.addLayout(mode_row)

        self.lbl_mode_hint = QLabel("")
        self.lbl_mode_hint.setObjectName("MutedLabel")
        self.lbl_mode_hint.setWordWrap(True)
        sp_lay.addWidget(self.lbl_mode_hint)

        # 网格模式专属按钮
        self.grid_tools = QWidget()
        gt_lay = QHBoxLayout(self.grid_tools)
        gt_lay.setContentsMargins(0, 0, 0, 0)
        gt_lay.setSpacing(6)
        btn_center = QPushButton("居中对齐")
        btn_center.clicked.connect(self.center_grid)
        btn_tl = QPushButton("左上对齐")
        btn_tl.clicked.connect(self.align_top_left)
        gt_lay.addWidget(btn_center)
        gt_lay.addWidget(btn_tl)
        sp_lay.addWidget(self.grid_tools)

        # 自由分割线专属按钮
        self.custom_tools = QWidget()
        ct_lay = QVBoxLayout(self.custom_tools)
        ct_lay.setContentsMargins(0, 0, 0, 0)
        ct_lay.setSpacing(6)
        ct_row1 = QHBoxLayout()
        btn_add_v = QPushButton("+ 垂直分割线")
        btn_add_v.clicked.connect(lambda: self.insert_split_line("x"))
        btn_add_h = QPushButton("+ 水平分割线")
        btn_add_h.clicked.connect(lambda: self.insert_split_line("y"))
        ct_row1.addWidget(btn_add_v)
        ct_row1.addWidget(btn_add_h)
        ct_lay.addLayout(ct_row1)

        ct_row2 = QHBoxLayout()
        btn_from_grid = QPushButton("按 1:1 自动生成分割线")
        btn_from_grid.clicked.connect(self.seed_custom_lines_from_grid)
        btn_clear_lines = QPushButton("清空")
        btn_clear_lines.setFixedWidth(64)
        btn_clear_lines.clicked.connect(self.clear_custom_lines)
        ct_row2.addWidget(btn_from_grid)
        ct_row2.addWidget(btn_clear_lines)
        ct_lay.addLayout(ct_row2)
        sp_lay.addWidget(self.custom_tools)

        # 边距与拼接重叠
        mo_form = QFormLayout()
        mo_form.setSpacing(6)
        self.spin_margin = QDoubleSpinBox()
        self.spin_margin.setRange(0.0, 30.0)
        self.spin_margin.setDecimals(1)
        self.spin_margin.setSingleStep(1.0)
        self.spin_margin.setSuffix(" mm")
        self.spin_margin.valueChanged.connect(self._on_config_control_changed)
        mo_form.addRow("打印页边距：", self.spin_margin)

        self.spin_overlap = QDoubleSpinBox()
        self.spin_overlap.setRange(0.0, 50.0)
        self.spin_overlap.setDecimals(1)
        self.spin_overlap.setSingleStep(2.0)
        self.spin_overlap.setSuffix(" mm")
        self.spin_overlap.setToolTip("相邻两张纸的重叠粘贴宽度，建议 8~15 mm；设为 0 可无缝拼贴")
        self.spin_overlap.valueChanged.connect(self._on_config_control_changed)
        mo_form.addRow("拼接重叠区：", self.spin_overlap)
        sp_lay.addLayout(mo_form)

        # 切片选择管理
        tile_row = QHBoxLayout()
        btn_skip_blank = QPushButton("自动跳过空白页")
        btn_skip_blank.clicked.connect(self.auto_skip_blank_tiles)
        btn_enable_all = QPushButton("全部启用")
        btn_enable_all.setFixedWidth(86)
        btn_enable_all.clicked.connect(self.enable_all_tiles)
        tile_row.addWidget(btn_skip_blank)
        tile_row.addWidget(btn_enable_all)
        sp_lay.addLayout(tile_row)
        p_layout.addWidget(grp_split)

        # 4. 拼接辅助标记
        grp_marks = QGroupBox("平铺拼接辅助标记")
        m_lay = QVBoxLayout(grp_marks)
        m_lay.setSpacing(6)
        self.chk_cut = QCheckBox("打印裁剪虚线框与重叠中线")
        self.chk_reg = QCheckBox("打印四角十字对位校准靶标（强烈推荐）")
        self.chk_shade = QCheckBox("重叠粘贴区浅蓝底纹提示")
        self.chk_labels = QCheckBox("页眉打印切片编号 (R1-C1) 与相邻指引")
        self.chk_ruler = QCheckBox("第 1 页附带 100mm 1:1 实测校验标尺")
        self.chk_overview = QCheckBox("首页附带「拼接总览索引图」")
        for chk in (
            self.chk_cut,
            self.chk_reg,
            self.chk_shade,
            self.chk_labels,
            self.chk_ruler,
            self.chk_overview,
        ):
            chk.toggled.connect(self._on_config_control_changed)
            m_lay.addWidget(chk)
        p_layout.addWidget(grp_marks)

        # 5. 底部核心输出按钮
        self.btn_export_main = QPushButton("导出矢量 1:1 拼接 PDF")
        self.btn_export_main.setObjectName("PrimaryBtn")
        self.btn_export_main.clicked.connect(self.export_pdf_dialog)
        p_layout.addWidget(self.btn_export_main)

        self.btn_print_main = QPushButton("直接打印（强制 100% 实际大小）")
        self.btn_print_main.setObjectName("SuccessBtn")
        self.btn_print_main.clicked.connect(self.print_tiled_pdf)
        p_layout.addWidget(self.btn_print_main)

        p_layout.addStretch()
        scroll.setWidget(panel)

        # 右侧可视化交互画布
        self.canvas = TileCanvasView(self)
        self.canvas.pdf_dropped.connect(self.load_pdf)
        self.canvas.offset_changed.connect(self._on_canvas_offset_changed)
        self.canvas.custom_splits_changed.connect(self._on_canvas_custom_splits_changed)
        self.canvas.tile_toggled.connect(self._on_canvas_tile_toggled)
        self.canvas.cursor_mm_moved.connect(self._on_cursor_mm_moved)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.request_center_grid.connect(self.center_grid)
        self.canvas.request_fit_view.connect(self.canvas.fit_to_window)

        splitter.addWidget(scroll)
        splitter.addWidget(self.canvas)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        self.setCentralWidget(splitter)

    def _make_seg_btn(self, text: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("SegmentedBtn")
        btn.setCheckable(True)
        return btn

    def _build_statusbar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        self.lbl_status_coord = QLabel("坐标：—")
        self.lbl_status_zoom = QLabel("视图缩放：—")
        self.lbl_status_ver = QLabel(f"v{APP_VERSION}")
        self.lbl_status_tip = QLabel("提示：滚轮缩放 · 中键或空格+左键平移 · 左键拖动分割网格/分割线 · 轻点切片启用/跳过")
        sb.addWidget(self.lbl_status_tip, 1)
        sb.addPermanentWidget(self.lbl_status_coord)
        sb.addPermanentWidget(self.lbl_status_zoom)
        sb.addPermanentWidget(self.lbl_status_ver)

    def _apply_theme(self) -> None:
        self.setStyleSheet(DARK_THEME if self._dark_mode else LIGHT_THEME)
        self.canvas.set_dark_mode(self._dark_mode)

    def toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        self._apply_theme()
        save_preferences(self.config, {"dark_mode": self._dark_mode})

    # ---------------- 窗口全局拖曳导入 ----------------
    def _extract_pdf_path(self, mime) -> Optional[str]:
        if mime and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                    return url.toLocalFile()
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_pdf_path(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        pdf_path = self._extract_pdf_path(event.mimeData())
        if pdf_path:
            event.acceptProposedAction()
            self.load_pdf(pdf_path)
        else:
            event.ignore()

    # ---------------- PDF 加载与翻页 ----------------
    def open_pdf_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择需要 1:1 分割打印的 PDF 图纸",
            str(self._pdf_path.parent) if self._pdf_path else "",
            "PDF 文件 (*.pdf);;所有文件 (*.*)",
        )
        if path:
            self.load_pdf(path)

    def load_pdf(self, path_str: str) -> None:
        path = Path(path_str)
        if not path.is_file():
            QMessageBox.warning(self, "文件不存在", f"找不到文件：\n{path}")
            return

        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            count, sizes = get_pdf_info(path)
            if count <= 0:
                raise ValueError("该 PDF 不包含任何页面。")
            self._pdf_path = path
            self._page_count = count
            self._page_sizes_mm = sizes
            self._current_page = 0
            self._undo_stack.clear()
            self._redo_stack.clear()

            # 重置针对单页的偏移与禁用切片
            self.config.offset_x_mm = 0.0
            self.config.offset_y_mm = 0.0
            self.config.custom_x_splits.clear()
            self.config.custom_y_splits.clear()
            self.config.disabled_tiles.clear()

            self._syncing_ui = True
            self.spin_page.setMaximum(count)
            self.spin_page.setValue(1)
            self.lbl_page_total.setText(f" / {count} ")
            self._syncing_ui = False

            self._load_current_page_view()
            self.setWindowTitle(f"{path.name} — {self.APP_TITLE}")
        except Exception as exc:
            QMessageBox.critical(self, "PDF 导入失败", f"无法读取该 PDF 文件：\n{exc}")
        finally:
            QApplication.restoreOverrideCursor()
            self._update_action_states()

    def goto_page(self, page_index: int) -> None:
        if not self._pdf_path or page_index < 0 or page_index >= self._page_count:
            return
        self._current_page = page_index
        self._syncing_ui = True
        self.spin_page.setValue(page_index + 1)
        self._syncing_ui = False
        self.config.disabled_tiles.clear()
        self.config.custom_x_splits.clear()
        self.config.custom_y_splits.clear()
        self._load_current_page_view()
        self._update_action_states()

    def _on_page_spin_changed(self, value: int) -> None:
        if self._syncing_ui:
            return
        self.goto_page(value - 1)

    def _load_current_page_view(self) -> None:
        if not self._pdf_path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            w_mm, h_mm = self._page_sizes_mm[self._current_page]
            self._current_pil = render_page_to_pil(self._pdf_path, self._current_page, max_side_px=2600)
            self.canvas.set_document_page(self._current_pil, w_mm, h_mm)

            # 默认居中对齐网格，视觉最舒服
            ox, oy = compute_centered_offset(w_mm, h_mm, self.config)
            self.config.offset_x_mm = round(ox, 1)
            self.config.offset_y_mm = round(oy, 1)
            self._push_undo_snapshot()
            self._recompute_and_refresh()
        finally:
            QApplication.restoreOverrideCursor()

    # ---------------- 撤销 / 重做 ----------------
    def _snapshot(self) -> dict:
        return {
            "offset_x_mm": self.config.offset_x_mm,
            "offset_y_mm": self.config.offset_y_mm,
            "custom_x_splits": list(self.config.custom_x_splits),
            "custom_y_splits": list(self.config.custom_y_splits),
            "disabled_tiles": set(self.config.disabled_tiles),
        }

    def _restore_snapshot(self, snap: dict) -> None:
        self.config.offset_x_mm = snap["offset_x_mm"]
        self.config.offset_y_mm = snap["offset_y_mm"]
        self.config.custom_x_splits = list(snap["custom_x_splits"])
        self.config.custom_y_splits = list(snap["custom_y_splits"])
        self.config.disabled_tiles = set(snap["disabled_tiles"])
        self._recompute_and_refresh()
        self._update_action_states()

    def _push_undo_snapshot(self) -> None:
        snap = self._snapshot()
        if self._undo_stack and self._undo_stack[-1] == snap:
            return
        self._undo_stack.append(snap)
        if len(self._undo_stack) > 50:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._update_action_states()

    def undo(self) -> None:
        if len(self._undo_stack) <= 1:
            return
        cur = self._undo_stack.pop()
        self._redo_stack.append(cur)
        self._restore_snapshot(self._undo_stack[-1])

    def redo(self) -> None:
        if not self._redo_stack:
            return
        nxt = self._redo_stack.pop()
        self._undo_stack.append(nxt)
        self._restore_snapshot(nxt)

    # ---------------- UI 与配置同步 ----------------
    def _sync_ui_from_config(self) -> None:
        self._syncing_ui = True
        idx = self.combo_paper.findText(self.config.paper_name)
        if idx >= 0:
            self.combo_paper.setCurrentIndex(idx)
        self.spin_custom_w.setValue(self.config.custom_paper_w_mm)
        self.spin_custom_h.setValue(self.config.custom_paper_h_mm)
        self.custom_paper_row.setVisible(self.config.paper_name == "自定义")

        if self.config.orientation == PaperOrientation.AUTO:
            self.btn_ori_auto.setChecked(True)
        elif self.config.orientation == PaperOrientation.PORTRAIT:
            self.btn_ori_port.setChecked(True)
        else:
            self.btn_ori_land.setChecked(True)

        self.spin_scale.setValue(round(self.config.scale * 100.0, 1))
        self.spin_margin.setValue(self.config.margin_mm)
        self.spin_overlap.setValue(self.config.overlap_mm)

        is_grid = self.config.split_mode == SplitMode.GRID
        self.btn_mode_grid.setChecked(is_grid)
        self.btn_mode_custom.setChecked(not is_grid)
        self.grid_tools.setVisible(is_grid)
        self.custom_tools.setVisible(not is_grid)
        self.lbl_mode_hint.setText(
            "操作提示：在画布上按住左键拖动即可微调 1:1 网格位置，避开重要尺寸线；轻点切片可跳过空白页。"
            if is_grid
            else "操作提示：拖动橙色分割线可自由调整切分位置；画布右键可增删分割线，超纸张区域会自动标红预警。"
        )

        self.chk_cut.setChecked(self.config.show_cut_marks)
        self.chk_reg.setChecked(self.config.show_reg_marks)
        self.chk_shade.setChecked(self.config.show_overlap_shading)
        self.chk_labels.setChecked(self.config.show_tile_labels)
        self.chk_ruler.setChecked(self.config.show_calibration_ruler)
        self.chk_overview.setChecked(self.config.include_overview_page)

        cal_active = abs(self.config.calibration_x - 1.0) > 1e-4 or abs(self.config.calibration_y - 1.0) > 1e-4
        self.btn_calibrate.setText(
            f"打印机校准已启用 (X:{self.config.calibration_x:.3f}, Y:{self.config.calibration_y:.3f})"
            if cal_active
            else "打印机 1:1 物理微调校准..."
        )
        self._syncing_ui = False

    def _on_paper_changed(self, text: str) -> None:
        if self._syncing_ui:
            return
        self.config.paper_name = text
        self.custom_paper_row.setVisible(text == "自定义")
        self._on_config_control_changed()

    def _on_orientation_clicked(self, btn_id: int) -> None:
        if self._syncing_ui:
            return
        mapping = {
            0: PaperOrientation.AUTO,
            1: PaperOrientation.PORTRAIT,
            2: PaperOrientation.LANDSCAPE,
        }
        self.config.orientation = mapping[btn_id]
        self._on_config_control_changed()

    def _on_mode_clicked(self, btn_id: int) -> None:
        if self._syncing_ui:
            return
        new_mode = SplitMode.GRID if btn_id == 0 else SplitMode.CUSTOM
        self.config.split_mode = new_mode
        if (
            new_mode == SplitMode.CUSTOM
            and not self.config.custom_x_splits
            and not self.config.custom_y_splits
            and self._plan is not None
        ):
            # 首次切换到自由分割线模式时，自动继承当前 1:1 网格分割线作为起点
            self.config.custom_x_splits = [round(x, 1) for x in self._plan.x_lines_mm]
            self.config.custom_y_splits = [round(y, 1) for y in self._plan.y_lines_mm]
        self._sync_ui_from_config()
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def _on_config_control_changed(self) -> None:
        if self._syncing_ui:
            return
        self.config.custom_paper_w_mm = self.spin_custom_w.value()
        self.config.custom_paper_h_mm = self.spin_custom_h.value()
        self.config.scale = self.spin_scale.value() / 100.0
        self.config.margin_mm = self.spin_margin.value()
        self.config.overlap_mm = self.spin_overlap.value()
        self.config.show_cut_marks = self.chk_cut.isChecked()
        self.config.show_reg_marks = self.chk_reg.isChecked()
        self.config.show_overlap_shading = self.chk_shade.isChecked()
        self.config.show_tile_labels = self.chk_labels.isChecked()
        self.config.show_calibration_ruler = self.chk_ruler.isChecked()
        self.config.include_overview_page = self.chk_overview.isChecked()

        save_preferences(self.config, {"dark_mode": self._dark_mode})
        self._recompute_and_refresh()

    def open_calibration_dialog(self) -> None:
        dlg = CalibrationDialog(self.config.calibration_x, self.config.calibration_y, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            cx, cy = dlg.get_factors()
            self.config.calibration_x = cx
            self.config.calibration_y = cy
            self._sync_ui_from_config()
            save_preferences(self.config, {"dark_mode": self._dark_mode})
            self._recompute_and_refresh()

    # ---------------- 网格/分割线交互回调 ----------------
    def center_grid(self) -> None:
        if not self._pdf_path:
            return
        w_mm, h_mm = self._page_sizes_mm[self._current_page]
        ox, oy = compute_centered_offset(w_mm, h_mm, self.config)
        self.config.offset_x_mm = round(ox, 1)
        self.config.offset_y_mm = round(oy, 1)
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def align_top_left(self) -> None:
        if not self._pdf_path:
            return
        self.config.offset_x_mm = 0.0
        self.config.offset_y_mm = 0.0
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def insert_split_line(self, axis: str) -> None:
        if not self._pdf_path:
            return
        w_mm, h_mm = self._page_sizes_mm[self._current_page]
        if axis == "x":
            bounds = [0.0] + sorted(self.config.custom_x_splits) + [w_mm]
            # 在最宽区间的中点插入一条分割线
            best_i = max(range(len(bounds) - 1), key=lambda i: bounds[i + 1] - bounds[i])
            mid = round((bounds[best_i] + bounds[best_i + 1]) * 0.5, 1)
            self.config.custom_x_splits = sorted(self.config.custom_x_splits + [mid])
        else:
            bounds = [0.0] + sorted(self.config.custom_y_splits) + [h_mm]
            best_i = max(range(len(bounds) - 1), key=lambda i: bounds[i + 1] - bounds[i])
            mid = round((bounds[best_i] + bounds[best_i + 1]) * 0.5, 1)
            self.config.custom_y_splits = sorted(self.config.custom_y_splits + [mid])
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def seed_custom_lines_from_grid(self) -> None:
        if not self._pdf_path:
            return
        w_mm, h_mm = self._page_sizes_mm[self._current_page]
        tmp = copy.deepcopy(self.config)
        tmp.split_mode = SplitMode.GRID
        grid_plan = compute_tiling_plan(w_mm, h_mm, tmp)
        self.config.custom_x_splits = [round(x, 1) for x in grid_plan.x_lines_mm]
        self.config.custom_y_splits = [round(y, 1) for y in grid_plan.y_lines_mm]
        self.config.disabled_tiles.clear()
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def clear_custom_lines(self) -> None:
        self.config.custom_x_splits.clear()
        self.config.custom_y_splits.clear()
        self.config.disabled_tiles.clear()
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def auto_skip_blank_tiles(self) -> None:
        if not self._current_pil or not self._plan:
            return
        blanks = detect_blank_tiles(self._current_pil, self._plan)
        if not blanks:
            self.statusBar().showMessage("未检测到纯空白切片，所有切片均包含有效内容。", 3500)
            return
        self.config.disabled_tiles = set(blanks)
        self._push_undo_snapshot()
        self._recompute_and_refresh()
        self.statusBar().showMessage(f"已自动跳过 {len(blanks)} 个纯空白切片，节省纸张！", 4000)

    def enable_all_tiles(self) -> None:
        self.config.disabled_tiles.clear()
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def _on_canvas_offset_changed(self, ox: float, oy: float, finished: bool) -> None:
        self.config.offset_x_mm = ox
        self.config.offset_y_mm = oy
        if finished:
            self._push_undo_snapshot()
        self._recompute_and_refresh()

    def _on_canvas_custom_splits_changed(self, xs: list, ys: list, finished: bool) -> None:
        self.config.custom_x_splits = xs
        self.config.custom_y_splits = ys
        if finished:
            self._push_undo_snapshot()
        self._recompute_and_refresh()

    def _on_canvas_tile_toggled(self, row: int, col: int) -> None:
        key = (row, col)
        if key in self.config.disabled_tiles:
            self.config.disabled_tiles.remove(key)
        else:
            self.config.disabled_tiles.add(key)
        self._push_undo_snapshot()
        self._recompute_and_refresh()

    def _on_cursor_mm_moved(self, x_mm: float, y_mm: float) -> None:
        self.lbl_status_coord.setText(f"光标：{x_mm:.1f} mm, {y_mm:.1f} mm")

    def _on_zoom_changed(self, m11: float) -> None:
        pct = m11 / 3.7795 * 100.0
        self.lbl_status_zoom.setText(f"视图：{pct:.0f}%")

    # ---------------- 重新计算分页并刷新显示 ----------------
    def _recompute_and_refresh(self) -> None:
        if not self._pdf_path:
            self.canvas.update_plan(self.config, None)
            return

        w_mm, h_mm = self._page_sizes_mm[self._current_page]
        self._plan = compute_tiling_plan(w_mm, h_mm, self.config)
        self.canvas.update_plan(self.config, self._plan)

        size_tag = detect_standard_size_label(w_mm, h_mm)
        self.lbl_file_name.setText(f"文件：{self._pdf_path.name}")
        self.lbl_doc_size.setText(f"原图：{w_mm:.1f} × {h_mm:.1f} mm（{size_tag}）")

        ori_cn = "横向" if self._plan.resolved_orientation == PaperOrientation.LANDSCAPE else "纵向"
        scale_txt = "1:1 原比例" if abs(self.config.scale - 1.0) < 1e-4 else f"{self.config.scale * 100:.1f}%"

        if self._plan.any_exceeds_paper:
            self.lbl_plan_badge.setObjectName("BadgeWarn")
            self.lbl_plan_badge.setText(
                f"⚠ 红色切片超出单张 {self.config.paper_name} ({ori_cn}) 可打印范围，"
                f"请增加分割线或调整线位"
            )
        else:
            self.lbl_plan_badge.setObjectName("BadgeInfo")
            self.lbl_plan_badge.setText(
                f"{self.config.paper_name} {ori_cn} · {scale_txt}\n"
                f"分割：{self._plan.cols} 列 × {self._plan.rows} 行  |  "
                f"有效打印：{self._plan.enabled_count} / {self._plan.total_tiles} 页"
            )
        # 触发样式刷新以切换 BadgeInfo / BadgeWarn
        self.lbl_plan_badge.style().unpolish(self.lbl_plan_badge)
        self.lbl_plan_badge.style().polish(self.lbl_plan_badge)
        self._update_action_states()

    def _update_action_states(self) -> None:
        has_doc = self._pdf_path is not None
        self.btn_prev_page.setEnabled(has_doc and self._current_page > 0)
        self.btn_next_page.setEnabled(has_doc and self._current_page < self._page_count - 1)
        self.spin_page.setEnabled(has_doc and self._page_count > 1)
        self.act_export.setEnabled(has_doc)
        self.act_print.setEnabled(has_doc)
        self.btn_export_main.setEnabled(has_doc)
        self.btn_print_main.setEnabled(has_doc)
        self.act_undo.setEnabled(len(self._undo_stack) > 1)
        self.act_redo.setEnabled(len(self._redo_stack) > 0)

    # ---------------- 导出矢量 1:1 PDF ----------------
    def export_pdf_dialog(self) -> None:
        if not self._pdf_path or not self._plan:
            return
        if self._plan.enabled_count == 0:
            QMessageBox.warning(self, "无有效切片", "所有切片都已被跳过，请至少启用一个切片。")
            return

        default_name = (
            f"{self._pdf_path.stem}_P{self._current_page + 1}_"
            f"{self.config.paper_name}_1to1.pdf"
        )
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 1:1 矢量分割 PDF",
            str(self._pdf_path.parent / default_name),
            "PDF 文件 (*.pdf)",
        )
        if not out_path:
            return

        progress = QProgressDialog("正在生成矢量 1:1 分割 PDF...", "取消", 0, self._plan.enabled_count, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)

        def on_prog(cur: int, total: int) -> None:
            progress.setValue(cur)
            QApplication.processEvents()

        try:
            export_tiled_pdf(
                src_pdf_path=self._pdf_path,
                page_index=self._current_page,
                config=self.config,
                output_pdf_path=out_path,
                progress_callback=on_prog,
            )
            progress.close()
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle("导出成功")
            box.setText(
                f"已成功导出 1:1 矢量分割 PDF：\n{out_path}\n\n"
                "提示：在 PDF 阅读器打印时，请务必选择「实际大小 (100%)」，切勿勾选「适应页面缩放」。"
            )
            btn_open = box.addButton("立即打开 PDF", QMessageBox.ButtonRole.AcceptRole)
            btn_dir = box.addButton("打开所在文件夹", QMessageBox.ButtonRole.ActionRole)
            box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() == btn_open:
                self._open_with_system(out_path)
            elif box.clickedButton() == btn_dir:
                self._open_with_system(str(Path(out_path).parent))
        except Exception as exc:
            progress.close()
            QMessageBox.critical(self, "导出失败", f"导出过程中发生错误：\n{exc}")

    # ---------------- 1:1 直接打印 ----------------
    def print_tiled_pdf(self) -> None:
        if not self._pdf_path or not self._plan:
            return
        if self._plan.enabled_count == 0:
            QMessageBox.warning(self, "无有效切片", "所有切片都已被跳过，请至少启用一个切片。")
            return

        import pypdfium2 as pdfium
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setResolution(300)
        printer.setFullPage(True)

        # 按当前规划配置物理纸张与方向
        page_size = QPageSize(
            QSizeF(self._plan.paper_w_mm, self._plan.paper_h_mm),
            QPageSize.Unit.Millimeter,
            self.config.paper_name,
        )
        layout = QPageLayout(
            page_size,
            QPageLayout.Orientation.Portrait,  # paper_w_mm / paper_h_mm 已体现横向或纵向尺寸
            QMarginsF(0, 0, 0, 0),
            QPageLayout.Unit.Millimeter,
        )
        printer.setPageLayout(layout)

        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("1:1 直接打印（无缩放实际大小）")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        tmp_pdf = Path(tempfile.gettempdir()) / f"pdf_tiler_print_{os.getpid()}.pdf"
        progress = QProgressDialog("正在准备 1:1 高清打印任务...", "取消", 0, self._plan.enabled_count + 2, self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)

        try:
            export_tiled_pdf(self._pdf_path, self._current_page, self.config, tmp_pdf)
            doc = pdfium.PdfDocument(str(tmp_pdf))
            painter = QPainter()
            if not painter.begin(printer):
                raise RuntimeError("无法初始化打印机绘制上下文。")
            try:
                dpi = printer.resolution()
                scale = dpi / 72.0
                target_rect = printer.pageRect(QPrinter.Unit.DevicePixel).toRect()
                total_p = len(doc)
                progress.setMaximum(total_p)
                for i in range(total_p):
                    if progress.wasCanceled():
                        break
                    if i > 0:
                        printer.newPage()
                    bitmap = doc[i].render(scale=scale, rotation=0)
                    pil_img = bitmap.to_pil().convert("RGB")
                    w, h = pil_img.size
                    qimg = QImage(pil_img.tobytes("raw", "RGB"), w, h, w * 3, QImage.Format.Format_RGB888)
                    painter.drawImage(target_rect, qimg)
                    progress.setValue(i + 1)
                    QApplication.processEvents()
            finally:
                painter.end()
                doc.close()
            progress.close()
            self.statusBar().showMessage("1:1 分割打印任务已发送至打印机！", 5000)
        except Exception as exc:
            progress.close()
            QMessageBox.critical(self, "打印失败", f"直接打印时发生错误：\n{exc}")
        finally:
            try:
                if tmp_pdf.exists():
                    tmp_pdf.unlink()
            except Exception:
                pass

    @staticmethod
    def _open_with_system(path: str) -> None:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    def closeEvent(self, event) -> None:
        save_preferences(self.config, {"dark_mode": self._dark_mode})
        super().closeEvent(event)

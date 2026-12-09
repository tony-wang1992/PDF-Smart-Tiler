"""可视化交互画布：支持拖拽导入 PDF、拖动网格偏移、拖动自由分割线、点击启用/跳过切片、滚轮缩放与平移。"""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Tuple

if TYPE_CHECKING:
    from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QMenu,
    QToolTip,
)

from core.models import SplitMode, TileConfig, TileRect, TilingPlan


def pil_to_qpixmap(pil_img: Image.Image) -> QPixmap:
    """将 RGB PIL Image 转为 QPixmap。"""
    rgb = pil_img.convert("RGB")
    w, h = rgb.size
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, w, h, w * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


class TileCanvasView(QGraphicsView):
    """核心可视化分割画布。

    坐标系约定：
    - 场景坐标 (scene_x, scene_y) 直接对应原 PDF 页面的毫米坐标 (mm)，原点在页面左上角！
    - 这样无论缩放多少倍，鼠标位置都能 1:1 精确换算到毫米，网格/分割线定位毫无误差。
    """

    pdf_dropped = Signal(str)
    offset_changed = Signal(float, float, bool)       # (offset_x_mm, offset_y_mm, finished)
    custom_splits_changed = Signal(list, list, bool)  # (x_splits, y_splits, finished)
    tile_toggled = Signal(int, int)                  # (row, col)
    cursor_mm_moved = Signal(float, float)           # (x_mm, y_mm)
    zoom_changed = Signal(float)                     # zoom_ratio
    request_center_grid = Signal()
    request_fit_view = Signal()

    HIT_TOLERANCE_PX = 8.0

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)

        self._dark_mode = False
        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._src_w_mm: float = 0.0
        self._src_h_mm: float = 0.0
        self._config: Optional[TileConfig] = None
        self._plan: Optional[TilingPlan] = None

        # 交互状态
        self._drag_hover_pdf = False
        self._panning = False
        self._pan_start = QPoint()
        self._space_pressed = False

        # 网格拖动 / 自由分割线拖动状态
        self._dragging_grid = False
        self._grid_drag_start_scene = QPointF()
        self._grid_drag_init_offset = (0.0, 0.0)
        self._press_viewport_pos = QPoint()

        self._dragging_line: Optional[Tuple[str, int]] = None  # ("x"|"y", index)
        self._hover_line: Optional[Tuple[str, int]] = None
        self._hover_tile: Optional[Tuple[int, int]] = None

        self._apply_bg()

    def set_dark_mode(self, dark: bool) -> None:
        self._dark_mode = dark
        self._apply_bg()
        self.viewport().update()

    def _apply_bg(self) -> None:
        bg = QColor("#0F172A") if self._dark_mode else QColor("#E2E8F0")
        self.setBackgroundBrush(QBrush(bg))

    def set_document_page(self, pil_img: Image.Image, src_w_mm: float, src_h_mm: float) -> None:
        """加载渲染后的 PDF 页面图像，并将其精确缩放到 [0, src_w_mm] × [0, src_h_mm] 场景坐标。"""
        self._scene.clear()
        self._src_w_mm = max(1.0, src_w_mm)
        self._src_h_mm = max(1.0, src_h_mm)

        pix = pil_to_qpixmap(pil_img)
        item = self._scene.addPixmap(pix)
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        # 将像素坐标映射到真实毫米坐标
        sx = self._src_w_mm / max(1, pix.width())
        sy = self._src_h_mm / max(1, pix.height())
        from PySide6.QtGui import QTransform

        item.setTransform(QTransform.fromScale(sx, sy))
        item.setPos(0.0, 0.0)
        self._pixmap_item = item

        pad = max(self._src_w_mm, self._src_h_mm) * 0.28
        self._scene.setSceneRect(-pad, -pad, self._src_w_mm + 2 * pad, self._src_h_mm + 2 * pad)
        self.fit_to_window()

    def clear_document(self) -> None:
        self._scene.clear()
        self._pixmap_item = None
        self._src_w_mm = 0.0
        self._src_h_mm = 0.0
        self._plan = None
        self.viewport().update()

    def update_plan(self, config: TileConfig, plan: Optional[TilingPlan]) -> None:
        self._config = config
        self._plan = plan
        self.viewport().update()

    def fit_to_window(self) -> None:
        if self._src_w_mm <= 0 or self._src_h_mm <= 0:
            return
        margin = max(self._src_w_mm, self._src_h_mm) * 0.08
        target = QRectF(-margin, -margin, self._src_w_mm + 2 * margin, self._src_h_mm + 2 * margin)
        self.fitInView(target, Qt.AspectRatioMode.KeepAspectRatio)
        self.zoom_changed.emit(self.transform().m11())

    def zoom_by(self, factor: float) -> None:
        cur = self.transform().m11()
        nxt = cur * factor
        if 0.08 <= nxt <= 40.0:
            self.scale(factor, factor)
            self.zoom_changed.emit(self.transform().m11())

    def reset_zoom_100(self) -> None:
        self.resetTransform()
        # 约 3.78 px/mm 对应 96 DPI 屏幕 1:1 视图
        self.scale(3.7795, 3.7795)
        self.centerOn(self._src_w_mm * 0.5, self._src_h_mm * 0.5)
        self.zoom_changed.emit(self.transform().m11())

    # ---------------- 拖曳导入 PDF ----------------
    def _extract_pdf_from_mime(self, mime) -> Optional[str]:
        if mime and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                    return url.toLocalFile()
        return None

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._extract_pdf_from_mime(event.mimeData()):
            self._drag_hover_pdf = True
            event.acceptProposedAction()
            self.viewport().update()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._extract_pdf_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drag_hover_pdf = False
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_hover_pdf = False
        self.viewport().update()
        pdf_path = self._extract_pdf_from_mime(event.mimeData())
        if pdf_path:
            event.acceptProposedAction()
            self.pdf_dropped.emit(pdf_path)
        else:
            event.ignore()

    # ---------------- 命中检测 ----------------
    def _mm_per_px(self) -> float:
        scale = max(0.01, self.transform().m11())
        return 1.0 / scale

    def _hit_test_custom_line(self, scene_pt: QPointF) -> Optional[Tuple[str, int]]:
        if not self._config or self._config.split_mode != SplitMode.CUSTOM:
            return None
        tol_mm = self.HIT_TOLERANCE_PX * self._mm_per_px()
        # 检查垂直分割线
        if -tol_mm <= scene_pt.y() <= self._src_h_mm + tol_mm:
            for idx, x in enumerate(self._config.custom_x_splits):
                if abs(scene_pt.x() - x) <= tol_mm:
                    return ("x", idx)
        # 检查水平分割线
        if -tol_mm <= scene_pt.x() <= self._src_w_mm + tol_mm:
            for idx, y in enumerate(self._config.custom_y_splits):
                if abs(scene_pt.y() - y) <= tol_mm:
                    return ("y", idx)
        return None

    def _hit_test_tile(self, scene_pt: QPointF) -> Optional[TileRect]:
        if not self._plan:
            return None
        # 优先选择中心最接近鼠标的切片（处理重叠区）
        candidates: List[Tuple[float, TileRect]] = []
        for t in self._plan.tiles:
            if (
                t.src_x_mm <= scene_pt.x() <= t.src_x_mm + t.src_w_mm
                and t.src_y_mm <= scene_pt.y() <= t.src_y_mm + t.src_h_mm
            ):
                cx = t.src_x_mm + t.src_w_mm * 0.5
                cy = t.src_y_mm + t.src_h_mm * 0.5
                dist = (scene_pt.x() - cx) ** 2 + (scene_pt.y() - cy) ** 2
                candidates.append((dist, t))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    # ---------------- 鼠标与键盘事件 ----------------
    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space:
            self._space_pressed = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space:
            self._space_pressed = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().keyReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._src_w_mm <= 0:
            return
        delta = event.angleDelta().y()
        if delta != 0:
            factor = 1.15 if delta > 0 else 1.0 / 1.15
            self.zoom_by(factor)
            event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._src_w_mm <= 0:
            return super().mousePressEvent(event)

        scene_pt = self.mapToScene(event.position().toPoint())
        self._press_viewport_pos = event.position().toPoint()

        # 中键或空格+左键：平移画布
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pressed
        ):
            self._panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        # 右键菜单
        if event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint(), scene_pt)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._config and self._plan:
            # 自由分割线模式：先检测是否点中分割线
            if self._config.split_mode == SplitMode.CUSTOM:
                hit = self._hit_test_custom_line(scene_pt)
                if hit is not None:
                    self._dragging_line = hit
                    event.accept()
                    return
            # 网格模式：开始拖动整体网格偏移（如果移动距离很小则视为点击切换切片）
            elif self._config.split_mode == SplitMode.GRID:
                self._dragging_grid = True
                self._grid_drag_start_scene = scene_pt
                self._grid_drag_init_offset = (self._config.offset_x_mm, self._config.offset_y_mm)
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._src_w_mm <= 0:
            return super().mouseMoveEvent(event)

        vp_pt = event.position().toPoint()
        scene_pt = self.mapToScene(vp_pt)
        self.cursor_mm_moved.emit(scene_pt.x(), scene_pt.y())

        # 画布平移
        if self._panning:
            delta = vp_pt - self._pan_start
            self._pan_start = vp_pt
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        # 拖动自由分割线
        if self._dragging_line is not None and self._config is not None:
            axis, idx = self._dragging_line
            xs = list(self._config.custom_x_splits)
            ys = list(self._config.custom_y_splits)
            if axis == "x" and 0 <= idx < len(xs):
                new_x = max(5.0, min(self._src_w_mm - 5.0, round(scene_pt.x(), 1)))
                xs[idx] = new_x
                QToolTip.showText(event.globalPosition().toPoint(), f"垂直分割线 X = {new_x:.1f} mm")
                self.custom_splits_changed.emit(xs, ys, False)
            elif axis == "y" and 0 <= idx < len(ys):
                new_y = max(5.0, min(self._src_h_mm - 5.0, round(scene_pt.y(), 1)))
                ys[idx] = new_y
                QToolTip.showText(event.globalPosition().toPoint(), f"水平分割线 Y = {new_y:.1f} mm")
                self.custom_splits_changed.emit(xs, ys, False)
            event.accept()
            return

        # 拖动 1:1 网格整体偏移
        if self._dragging_grid and self._config is not None:
            dx = scene_pt.x() - self._grid_drag_start_scene.x()
            dy = scene_pt.y() - self._grid_drag_start_scene.y()
            if (vp_pt - self._press_viewport_pos).manhattanLength() >= 4:
                nx = round(self._grid_drag_init_offset[0] + dx, 1)
                ny = round(self._grid_drag_init_offset[1] + dy, 1)
                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"1:1 网格偏移  X: {nx:+.1f} mm  Y: {ny:+.1f} mm",
                )
                self.offset_changed.emit(nx, ny, False)
            event.accept()
            return

        # 悬停高亮与光标反馈
        if self._config and self._config.split_mode == SplitMode.CUSTOM:
            hit = self._hit_test_custom_line(scene_pt)
            if hit != self._hover_line:
                self._hover_line = hit
                self.viewport().update()
            if hit is not None:
                self.setCursor(
                    Qt.CursorShape.SplitHCursor if hit[0] == "x" else Qt.CursorShape.SplitVCursor
                )
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self._hover_line = None
            if not self._space_pressed:
                self.setCursor(Qt.CursorShape.ArrowCursor)

        tile = self._hit_test_tile(scene_pt)
        new_hover_tile = (tile.row, tile.col) if tile else None
        if new_hover_tile != self._hover_tile:
            self._hover_tile = new_hover_tile
            self.viewport().update()

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            self._panning = False
            self.setCursor(
                Qt.CursorShape.OpenHandCursor if self._space_pressed else Qt.CursorShape.ArrowCursor
            )
            event.accept()
            return

        vp_pt = event.position().toPoint()
        moved = (vp_pt - self._press_viewport_pos).manhattanLength()
        scene_pt = self.mapToScene(vp_pt)

        if self._dragging_line is not None and self._config is not None:
            self._dragging_line = None
            xs = sorted(self._config.custom_x_splits)
            ys = sorted(self._config.custom_y_splits)
            self.custom_splits_changed.emit(xs, ys, True)
            event.accept()
            return

        if self._dragging_grid and self._config is not None:
            self._dragging_grid = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if moved < 4:
                # 轻点切片：切换启用/跳过
                tile = self._hit_test_tile(scene_pt)
                if tile is not None:
                    self.tile_toggled.emit(tile.row, tile.col)
            else:
                self.offset_changed.emit(self._config.offset_x_mm, self._config.offset_y_mm, True)
            event.accept()
            return

        # 自由分割线模式下轻点空白区域切换切片
        if (
            event.button() == Qt.MouseButton.LeftButton
            and moved < 4
            and self._config
            and self._config.split_mode == SplitMode.CUSTOM
        ):
            tile = self._hit_test_tile(scene_pt)
            if tile is not None:
                self.tile_toggled.emit(tile.row, tile.col)
                event.accept()
                return

        super().mouseReleaseEvent(event)

    def _show_context_menu(self, global_pos: QPoint, scene_pt: QPointF) -> None:
        menu = QMenu(self)
        if self._config and self._config.split_mode == SplitMode.CUSTOM:
            hit = self._hit_test_custom_line(scene_pt)
            if hit is not None:
                axis, idx = hit
                act_del = menu.addAction(f"删除该{'垂直' if axis == 'x' else '水平'}分割线")
                act_del.triggered.connect(lambda: self._delete_custom_line(axis, idx))
            else:
                if 5.0 < scene_pt.x() < self._src_w_mm - 5.0:
                    act_add_x = menu.addAction(f"在此添加垂直分割线 (X={scene_pt.x():.1f}mm)")
                    act_add_x.triggered.connect(lambda: self._add_custom_line("x", round(scene_pt.x(), 1)))
                if 5.0 < scene_pt.y() < self._src_h_mm - 5.0:
                    act_add_y = menu.addAction(f"在此添加水平分割线 (Y={scene_pt.y():.1f}mm)")
                    act_add_y.triggered.connect(lambda: self._add_custom_line("y", round(scene_pt.y(), 1)))
            menu.addSeparator()

        tile = self._hit_test_tile(scene_pt)
        if tile is not None:
            label = f"跳过切片 {tile.label}" if tile.enabled else f"启用切片 {tile.label}"
            act_tog = menu.addAction(label)
            act_tog.triggered.connect(lambda: self.tile_toggled.emit(tile.row, tile.col))
            menu.addSeparator()

        if self._config and self._config.split_mode == SplitMode.GRID:
            act_center = menu.addAction("网格居中对齐原图")
            act_center.triggered.connect(self.request_center_grid.emit)

        act_fit = menu.addAction("适应窗口大小")
        act_fit.triggered.connect(self.request_fit_view.emit)
        menu.exec(global_pos)

    def _add_custom_line(self, axis: str, pos_mm: float) -> None:
        if not self._config:
            return
        xs = list(self._config.custom_x_splits)
        ys = list(self._config.custom_y_splits)
        if axis == "x":
            xs = sorted(xs + [pos_mm])
        else:
            ys = sorted(ys + [pos_mm])
        self.custom_splits_changed.emit(xs, ys, True)

    def _delete_custom_line(self, axis: str, idx: int) -> None:
        if not self._config:
            return
        xs = list(self._config.custom_x_splits)
        ys = list(self._config.custom_y_splits)
        if axis == "x" and 0 <= idx < len(xs):
            xs.pop(idx)
        elif axis == "y" and 0 <= idx < len(ys):
            ys.pop(idx)
        self.custom_splits_changed.emit(xs, ys, True)

    # ---------------- 前景可视化绘制 ----------------
    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawForeground(painter, rect)
        if self._src_w_mm > 0 and self._src_h_mm > 0:
            self._draw_page_border(painter)
            if self._plan and self._config:
                self._draw_tiling_overlay(painter)

        # 绘制空状态欢迎引导 / 拖拽悬浮高亮提示（在视口坐标系中绘制）
        painter.save()
        painter.resetTransform()
        vp = self.viewport().rect()
        if self._src_w_mm <= 0 and not self._drag_hover_pdf:
            self._draw_empty_welcome(painter, vp)
        if self._drag_hover_pdf:
            self._draw_drop_overlay(painter, vp)
        painter.restore()

    def _draw_page_border(self, painter: QPainter) -> None:
        painter.save()
        pen = QPen(QColor("#0F172A" if not self._dark_mode else "#CBD5E1"), 1.5)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0.0, 0.0, self._src_w_mm, self._src_h_mm))
        painter.restore()

    def _draw_tiling_overlay(self, painter: QPainter) -> None:
        assert self._plan is not None and self._config is not None
        painter.save()

        # 1. 绘制每个切片区域
        for tile in self._plan.tiles:
            r = QRectF(tile.src_x_mm, tile.src_y_mm, tile.src_w_mm, tile.src_h_mm)
            is_hover = self._hover_tile == (tile.row, tile.col)

            if not tile.enabled:
                fill = QColor(148, 163, 184, 120)
                border = QColor("#64748B")
                pen = QPen(border, 1.2, Qt.PenStyle.DashLine)
            elif tile.exceeds_paper:
                fill = QColor(239, 68, 68, 55 if is_hover else 38)
                border = QColor("#DC2626")
                pen = QPen(border, 2.0)
            else:
                fill = QColor(37, 99, 235, 34 if is_hover else 14)
                border = QColor("#2563EB")
                pen = QPen(border, 1.5 if is_hover else 1.2)

            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QBrush(fill))
            painter.drawRect(r)

            # 绘制重叠区域半透明色带（直观呈现拼接粘贴边）
            if tile.enabled and self._config.overlap_mm > 0.5:
                ov_color = QColor(14, 165, 233, 42)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(ov_color))
                sx = max(0.05, self._config.scale * self._config.calibration_x)
                sy = max(0.05, self._config.scale * self._config.calibration_y)
                if tile.overlap_right_mm > 0.1:
                    ow = tile.overlap_right_mm / sx
                    painter.drawRect(QRectF(tile.src_x_mm + tile.src_w_mm - ow, tile.src_y_mm, ow, tile.src_h_mm))
                if tile.overlap_bottom_mm > 0.1:
                    oh = tile.overlap_bottom_mm / sy
                    painter.drawRect(QRectF(tile.src_x_mm, tile.src_y_mm + tile.src_h_mm - oh, tile.src_w_mm, oh))

        # 2. 自由分割线模式下绘制醒目的可拖动分割线与手柄
        if self._config.split_mode == SplitMode.CUSTOM:
            for idx, x in enumerate(self._config.custom_x_splits):
                active = self._dragging_line == ("x", idx) or self._hover_line == ("x", idx)
                pen = QPen(QColor("#EA580C" if active else "#F97316"), 2.8 if active else 2.0)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawLine(QPointF(x, -8.0), QPointF(x, self._src_h_mm + 8.0))

            for idx, y in enumerate(self._config.custom_y_splits):
                active = self._dragging_line == ("y", idx) or self._hover_line == ("y", idx)
                pen = QPen(QColor("#EA580C" if active else "#F97316"), 2.8 if active else 2.0)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawLine(QPointF(-8.0, y), QPointF(self._src_w_mm + 8.0, y))

        # 3. 绘制每个切片中心的清晰标签徽章（使用视口像素字号，保证缩小时不糊、放大时不巨型）
        painter.restore()
        painter.save()
        painter.resetTransform()
        font_bold = QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold)
        font_sub = QFont("Microsoft YaHei UI", 8)

        for tile in self._plan.tiles:
            center_scene = QPointF(
                tile.src_x_mm + tile.src_w_mm * 0.5,
                tile.src_y_mm + tile.src_h_mm * 0.5,
            )
            center_vp = self.mapFromScene(center_scene)
            top_left_vp = self.mapFromScene(QPointF(tile.src_x_mm, tile.src_y_mm))
            bot_right_vp = self.mapFromScene(
                QPointF(tile.src_x_mm + tile.src_w_mm, tile.src_y_mm + tile.src_h_mm)
            )
            tile_px_w = bot_right_vp.x() - top_left_vp.x()
            tile_px_h = bot_right_vp.y() - top_left_vp.y()
            if tile_px_w < 38 or tile_px_h < 24:
                continue

            badge_w = min(tile_px_w - 8, 104)
            badge_h = 38 if tile_px_h >= 54 else 22
            badge_rect = QRectF(
                center_vp.x() - badge_w * 0.5,
                center_vp.y() - badge_h * 0.5,
                badge_w,
                badge_h,
            )

            if not tile.enabled:
                bg = QColor(71, 85, 105, 210)
                fg = QColor("#F8FAFC")
                sub_text = "已跳过"
            elif tile.exceeds_paper:
                bg = QColor(185, 28, 28, 225)
                fg = QColor("#FFFFFF")
                sub_text = f"超纸张 {tile.dst_w_mm:.0f}×{tile.dst_h_mm:.0f}"
            else:
                bg = QColor(15, 23, 42, 195)
                fg = QColor("#FFFFFF")
                sub_text = f"{tile.dst_w_mm:.0f}×{tile.dst_h_mm:.0f}mm"

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bg))
            painter.drawRoundedRect(badge_rect, 6, 6)

            painter.setPen(fg)
            painter.setFont(font_bold)
            if badge_h >= 34:
                painter.drawText(
                    QRectF(badge_rect.left(), badge_rect.top() + 3, badge_w, 18),
                    Qt.AlignmentFlag.AlignCenter,
                    tile.label,
                )
                painter.setFont(font_sub)
                painter.setPen(QColor("#CBD5E1") if not tile.exceeds_paper else QColor("#FECACA"))
                painter.drawText(
                    QRectF(badge_rect.left(), badge_rect.top() + 20, badge_w, 15),
                    Qt.AlignmentFlag.AlignCenter,
                    sub_text,
                )
            else:
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, tile.label)

        painter.restore()

    def _draw_empty_welcome(self, painter: QPainter, vp) -> None:
        card_w, card_h = min(460, vp.width() - 60), 220
        card = QRectF(
            (vp.width() - card_w) * 0.5,
            (vp.height() - card_h) * 0.5,
            card_w,
            card_h,
        )
        painter.setPen(QPen(QColor("#94A3B8"), 2, Qt.PenStyle.DashLine))
        painter.setBrush(QBrush(QColor("#FFFFFF" if not self._dark_mode else "#1E293B")))
        painter.drawRoundedRect(card, 14, 14)

        painter.setPen(QColor("#0F172A" if not self._dark_mode else "#F8FAFC"))
        painter.setFont(QFont("Microsoft YaHei UI", 15, QFont.Weight.Bold))
        painter.drawText(
            QRectF(card.left(), card.top() + 44, card_w, 34),
            Qt.AlignmentFlag.AlignCenter,
            "拖曳任意 PDF 图纸到窗口即可导入",
        )

        painter.setPen(QColor("#64748B" if not self._dark_mode else "#94A3B8"))
        painter.setFont(QFont("Microsoft YaHei UI", 10))
        painter.drawText(
            QRectF(card.left() + 24, card.top() + 92, card_w - 48, 90),
            Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
            "支持 A0 / A1 / A2 及超长非标幅面 PDF\n"
            "严格 1:1 矢量分割为 A4 / A3 · 十字对位靶标 · 鼠标拖动微调分割位置\n"
            "也可点击左上角「打开 PDF」或按 Ctrl+O 导入文件",
        )

    def _draw_drop_overlay(self, painter: QPainter, vp) -> None:
        painter.setBrush(QBrush(QColor(37, 99, 235, 36)))
        painter.setPen(QPen(QColor("#2563EB"), 3, Qt.PenStyle.DashLine))
        painter.drawRoundedRect(vp.adjusted(14, 14, -14, -14), 12, 12)

        painter.setPen(QColor("#1D4ED8" if not self._dark_mode else "#93C5FD"))
        painter.setFont(QFont("Microsoft YaHei UI", 18, QFont.Weight.Bold))
        painter.drawText(vp, Qt.AlignmentFlag.AlignCenter, "释放鼠标即可导入 PDF 文件")

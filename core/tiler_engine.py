"""纯矢量 1:1 PDF 分割与拼接标记生成引擎。

核心特性：
1. 严格 1:1 物理尺寸换算（1 mm = 72/25.4 pt），支持打印机 X/Y 轴微调校准。
2. 矢量无损裁剪（基于 pypdf Content Stream 裁剪框 + 仿射变换），工程图纸线条与文字绝不模糊。
3. 矢量拼接辅助层（基于 reportlab）：裁剪虚线、十字对位靶标、重叠区阴影、切片坐标、100mm 校验标尺、拼接总览索引页。
4. 支持空白切片自动检测（基于 pypdfium2 低分辨率渲染采样）。
"""

from __future__ import annotations

import copy
import io
import math
from pathlib import Path
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple

if TYPE_CHECKING:
    from PIL import Image
    from pypdf import PageObject, Transformation

from .models import (
    MM_TO_PT,
    PT_TO_MM,
    SplitMode,
    TileConfig,
    TileRect,
    TilingPlan,
)


def get_pdf_info(pdf_path: str | Path) -> Tuple[int, List[Tuple[float, float]]]:
    """读取 PDF 总页数及每页的视觉宽高（已考虑旋转，单位 mm）。"""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    sizes_mm: List[Tuple[float, float]] = []
    for page in reader.pages:
        box = page.cropbox
        w_pt = float(box.width)
        h_pt = float(box.height)
        rot = int(page.get("/Rotate", 0)) % 360
        if rot in (90, 270):
            w_pt, h_pt = h_pt, w_pt
        sizes_mm.append((w_pt * PT_TO_MM, h_pt * PT_TO_MM))
    return len(reader.pages), sizes_mm


def render_page_to_pil(pdf_path: str | Path, page_index: int = 0, max_side_px: int = 2400) -> Image.Image:
    """使用 pypdfium2 将 PDF 指定页渲染为高质量 PIL Image（用于界面预览与空白页检测）。"""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[page_index]
        w_pt, h_pt = page.get_size()
        scale = min(3.0, max_side_px / max(w_pt, h_pt, 1.0))
        scale = max(0.35, scale)
        bitmap = page.render(scale=scale, rotation=0)
        pil_img = bitmap.to_pil()
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")
        return pil_img
    finally:
        doc.close()


def compute_tiling_plan(
    src_w_mm: float,
    src_h_mm: float,
    config: TileConfig,
) -> TilingPlan:
    """根据原图尺寸与当前配置，计算精确的 1:1 切片网格或自由分割方案。"""
    paper_w, paper_h, resolved_orient = config.resolve_paper_mm(src_w_mm, src_h_mm)
    margin = max(0.0, min(config.margin_mm, min(paper_w, paper_h) * 0.35))
    print_w = max(10.0, paper_w - 2.0 * margin)
    print_h = max(10.0, paper_h - 2.0 * margin)
    overlap = max(0.0, min(config.overlap_mm, min(print_w, print_h) * 0.45))

    sx = max(0.05, config.scale * config.calibration_x)
    sy = max(0.05, config.scale * config.calibration_y)

    # 单张纸可容纳的原图尺寸（mm）
    tile_src_w = print_w / sx
    tile_src_h = print_h / sy
    ov_src_x = overlap / sx
    ov_src_y = overlap / sy

    if config.split_mode == SplitMode.CUSTOM:
        return _compute_custom_plan(
            src_w_mm=src_w_mm,
            src_h_mm=src_h_mm,
            paper_w=paper_w,
            paper_h=paper_h,
            resolved_orient=resolved_orient,
            print_w=print_w,
            print_h=print_h,
            overlap=overlap,
            sx=sx,
            sy=sy,
            config=config,
        )

    # --- GRID 模式（1:1 智能平铺 + 支持整体拖动偏移）---
    step_src_x = max(1.0, tile_src_w - ov_src_x)
    step_src_y = max(1.0, tile_src_h - ov_src_y)

    # 偏移限制在 [-step, +step] 范围内，但允许用户自由拖动微调
    ox = config.offset_x_mm
    oy = config.offset_y_mm

    # 计算覆盖 [0, src_w_mm] 所需的列起止索引
    # 第 c 列覆盖 [ox + c * step_src_x, ox + c * step_src_x + tile_src_w]
    col_start = math.floor((0.0 - ox) / step_src_x)
    # 若最左侧一列右边界刚好 <= 0，向右推进
    while ox + col_start * step_src_x + tile_src_w <= 1e-4:
        col_start += 1
    # 若 col_start 的左边界 > 0，需要向左补一列
    while ox + col_start * step_src_x > 1e-4:
        col_start -= 1

    col_end = col_start
    while ox + col_end * step_src_x + tile_src_w < src_w_mm - 1e-4:
        col_end += 1

    row_start = math.floor((0.0 - oy) / step_src_y)
    while oy + row_start * step_src_y + tile_src_h <= 1e-4:
        row_start += 1
    while oy + row_start * step_src_y > 1e-4:
        row_start -= 1

    row_end = row_start
    while oy + row_end * step_src_y + tile_src_h < src_h_mm - 1e-4:
        row_end += 1

    cols = col_end - col_start + 1
    rows = row_end - row_start + 1

    tiles: List[TileRect] = []
    for r_idx, r in enumerate(range(row_start, row_end + 1)):
        for c_idx, c in enumerate(range(col_start, col_end + 1)):
            sx0 = ox + c * step_src_x
            sy0 = oy + r * step_src_y
            tiles.append(
                TileRect(
                    row=r_idx,
                    col=c_idx,
                    src_x_mm=sx0,
                    src_y_mm=sy0,
                    src_w_mm=tile_src_w,
                    src_h_mm=tile_src_h,
                    dst_w_mm=print_w,
                    dst_h_mm=print_h,
                    overlap_left_mm=overlap if c_idx > 0 else 0.0,
                    overlap_right_mm=overlap if c_idx < cols - 1 else 0.0,
                    overlap_top_mm=overlap if r_idx > 0 else 0.0,
                    overlap_bottom_mm=overlap if r_idx < rows - 1 else 0.0,
                    enabled=(r_idx, c_idx) not in config.disabled_tiles,
                    exceeds_paper=False,
                )
            )

    # 计算相邻切片之间的中线位置（用于显示分割线与切线参考）
    x_lines = [
        ox + (col_start + i) * step_src_x + ov_src_x * 0.5
        for i in range(1, cols)
    ]
    y_lines = [
        oy + (row_start + j) * step_src_y + ov_src_y * 0.5
        for j in range(1, rows)
    ]

    return TilingPlan(
        src_w_mm=src_w_mm,
        src_h_mm=src_h_mm,
        paper_w_mm=paper_w,
        paper_h_mm=paper_h,
        resolved_orientation=resolved_orient,
        printable_w_mm=print_w,
        printable_h_mm=print_h,
        rows=rows,
        cols=cols,
        tiles=tiles,
        x_lines_mm=x_lines,
        y_lines_mm=y_lines,
    )


def _compute_custom_plan(
    src_w_mm: float,
    src_h_mm: float,
    paper_w: float,
    paper_h: float,
    resolved_orient,
    print_w: float,
    print_h: float,
    overlap: float,
    sx: float,
    sy: float,
    config: TileConfig,
) -> TilingPlan:
    """自由分割线模式：按用户拖动的 X/Y 分割线切分，每条分割线两侧各扩展 overlap/2。"""
    xs = sorted(x for x in config.custom_x_splits if 1.0 < x < src_w_mm - 1.0)
    ys = sorted(y for y in config.custom_y_splits if 1.0 < y < src_h_mm - 1.0)

    x_bounds = [0.0] + xs + [src_w_mm]
    y_bounds = [0.0] + ys + [src_h_mm]
    cols = len(x_bounds) - 1
    rows = len(y_bounds) - 1

    half_ov_x_src = (overlap * 0.5) / sx
    half_ov_y_src = (overlap * 0.5) / sy

    tiles: List[TileRect] = []
    for r_idx in range(rows):
        for c_idx in range(cols):
            has_left = c_idx > 0
            has_right = c_idx < cols - 1
            has_top = r_idx > 0
            has_bottom = r_idx < rows - 1

            x0 = x_bounds[c_idx] - (half_ov_x_src if has_left else 0.0)
            x1 = x_bounds[c_idx + 1] + (half_ov_x_src if has_right else 0.0)
            y0 = y_bounds[r_idx] - (half_ov_y_src if has_top else 0.0)
            y1 = y_bounds[r_idx + 1] + (half_ov_y_src if has_bottom else 0.0)

            sw = max(0.5, x1 - x0)
            sh = max(0.5, y1 - y0)
            dw = sw * sx
            dh = sh * sy
            exceeds = (dw > print_w + 0.25) or (dh > print_h + 0.25)

            tiles.append(
                TileRect(
                    row=r_idx,
                    col=c_idx,
                    src_x_mm=x0,
                    src_y_mm=y0,
                    src_w_mm=sw,
                    src_h_mm=sh,
                    dst_w_mm=dw,
                    dst_h_mm=dh,
                    overlap_left_mm=overlap * 0.5 if has_left else 0.0,
                    overlap_right_mm=overlap * 0.5 if has_right else 0.0,
                    overlap_top_mm=overlap * 0.5 if has_top else 0.0,
                    overlap_bottom_mm=overlap * 0.5 if has_bottom else 0.0,
                    enabled=(r_idx, c_idx) not in config.disabled_tiles,
                    exceeds_paper=exceeds,
                )
            )

    return TilingPlan(
        src_w_mm=src_w_mm,
        src_h_mm=src_h_mm,
        paper_w_mm=paper_w,
        paper_h_mm=paper_h,
        resolved_orientation=resolved_orient,
        printable_w_mm=print_w,
        printable_h_mm=print_h,
        rows=rows,
        cols=cols,
        tiles=tiles,
        x_lines_mm=xs,
        y_lines_mm=ys,
    )


def compute_centered_offset(src_w_mm: float, src_h_mm: float, config: TileConfig) -> Tuple[float, float]:
    """计算使整个 1:1 网格在原图上水平+垂直居中的最优偏移量。"""
    tmp = copy.deepcopy(config)
    tmp.split_mode = SplitMode.GRID
    tmp.offset_x_mm = 0.0
    tmp.offset_y_mm = 0.0
    plan = compute_tiling_plan(src_w_mm, src_h_mm, tmp)
    if not plan.tiles:
        return (0.0, 0.0)
    grid_w = (plan.tiles[-1].src_x_mm + plan.tiles[-1].src_w_mm) - plan.tiles[0].src_x_mm
    grid_h = (plan.tiles[-1].src_y_mm + plan.tiles[-1].src_h_mm) - plan.tiles[0].src_y_mm
    return (-(grid_w - src_w_mm) * 0.5, -(grid_h - src_h_mm) * 0.5)


def detect_blank_tiles(
    pil_image: Image.Image,
    plan: TilingPlan,
    white_threshold: int = 248,
    min_nonwhite_ratio: float = 0.0004,
) -> List[Tuple[int, int]]:
    """分析预览图像，自动识别几乎纯白的空白切片，返回 (row, col) 列表。"""
    gray = pil_image.convert("L")
    img_w, img_h = gray.size
    blank_coords: List[Tuple[int, int]] = []

    for tile in plan.tiles:
        # 计算切片与原图 [0, src_w_mm] × [0, src_h_mm] 的交集
        ix0 = max(0.0, tile.src_x_mm)
        iy0 = max(0.0, tile.src_y_mm)
        ix1 = min(plan.src_w_mm, tile.src_x_mm + tile.src_w_mm)
        iy1 = min(plan.src_h_mm, tile.src_y_mm + tile.src_h_mm)
        if ix1 <= ix0 + 0.5 or iy1 <= iy0 + 0.5:
            blank_coords.append((tile.row, tile.col))
            continue

        px0 = max(0, int(ix0 / plan.src_w_mm * img_w))
        py0 = max(0, int(iy0 / plan.src_h_mm * img_h))
        px1 = min(img_w, max(px0 + 1, int(ix1 / plan.src_w_mm * img_w)))
        py1 = min(img_h, max(py0 + 1, int(iy1 / plan.src_h_mm * img_h)))

        crop = gray.crop((px0, py0, px1, py1))
        hist = crop.histogram()
        total_px = sum(hist)
        if total_px == 0:
            blank_coords.append((tile.row, tile.col))
            continue
        nonwhite = sum(hist[:white_threshold])
        if (nonwhite / total_px) < min_nonwhite_ratio:
            blank_coords.append((tile.row, tile.col))

    return blank_coords


def _create_marks_overlay_page(
    tile: TileRect,
    plan: TilingPlan,
    config: TileConfig,
    source_filename: str,
    tile_seq_index: int,
    total_enabled: int,
) -> PageObject:
    """使用 reportlab 生成单页矢量拼接标记层（裁剪线、十字靶标、标签、100mm 校验标尺）。"""
    from pypdf import PdfReader
    from reportlab.lib.colors import Color, HexColor
    from reportlab.pdfgen import canvas as rl_canvas

    pw_pt = plan.paper_w_mm * MM_TO_PT
    ph_pt = plan.paper_h_mm * MM_TO_PT
    margin_pt = config.margin_mm * MM_TO_PT

    # 目标打印框在输出页上的坐标（PDF 原点在左下角）
    box_w_pt = min(tile.dst_w_mm, plan.printable_w_mm) * MM_TO_PT
    box_h_pt = min(tile.dst_h_mm, plan.printable_h_mm) * MM_TO_PT
    box_x0 = margin_pt
    box_y1 = ph_pt - margin_pt
    box_y0 = box_y1 - box_h_pt
    box_x1 = box_x0 + box_w_pt

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(pw_pt, ph_pt))

    # 1. 重叠粘贴区淡色提示（放在内容上层但极低透明度，避免遮挡线条）
    if config.show_overlap_shading:
        c.saveState()
        c.setFillColor(Color(0.15, 0.45, 0.85, alpha=0.07))
        if tile.overlap_left_mm > 0.1:
            ov = tile.overlap_left_mm * MM_TO_PT
            c.rect(box_x0, box_y0, ov, box_h_pt, stroke=0, fill=1)
        if tile.overlap_right_mm > 0.1:
            ov = tile.overlap_right_mm * MM_TO_PT
            c.rect(box_x1 - ov, box_y0, ov, box_h_pt, stroke=0, fill=1)
        if tile.overlap_top_mm > 0.1:
            ov = tile.overlap_top_mm * MM_TO_PT
            c.rect(box_x0, box_y1 - ov, box_w_pt, ov, stroke=0, fill=1)
        if tile.overlap_bottom_mm > 0.1:
            ov = tile.overlap_bottom_mm * MM_TO_PT
            c.rect(box_x0, box_y0, box_w_pt, ov, stroke=0, fill=1)
        c.restoreState()

    # 2. 裁剪虚线框（外边界 + 重叠拼接中线）
    if config.show_cut_marks:
        c.saveState()
        c.setStrokeColor(HexColor("#64748B"))
        c.setLineWidth(0.45)
        c.setDash(3.5, 2.5)
        c.rect(box_x0, box_y0, box_w_pt, box_h_pt, stroke=1, fill=0)

        # 若有重叠区，在重叠内边界画细点划线方便精准裁切对齐
        c.setStrokeColor(HexColor("#2563EB"))
        c.setLineWidth(0.35)
        c.setDash(1.5, 2.5)
        if tile.overlap_left_mm > 0.5:
            x = box_x0 + tile.overlap_left_mm * MM_TO_PT * 0.5
            c.line(x, box_y0, x, box_y1)
        if tile.overlap_right_mm > 0.5:
            x = box_x1 - tile.overlap_right_mm * MM_TO_PT * 0.5
            c.line(x, box_y0, x, box_y1)
        if tile.overlap_top_mm > 0.5:
            y = box_y1 - tile.overlap_top_mm * MM_TO_PT * 0.5
            c.line(box_x0, y, box_x1, y)
        if tile.overlap_bottom_mm > 0.5:
            y = box_y0 + tile.overlap_bottom_mm * MM_TO_PT * 0.5
            c.line(box_x0, y, box_x1, y)
        c.restoreState()

    # 3. 十字对位校准靶标（位于拼接交点四角，精准叠合两张纸）
    if config.show_reg_marks:
        c.saveState()
        c.setStrokeColor(HexColor("#0F172A"))
        c.setLineWidth(0.5)
        rx_left = box_x0 + (tile.overlap_left_mm * MM_TO_PT * 0.5 if tile.overlap_left_mm > 0.5 else 0.0)
        rx_right = box_x1 - (tile.overlap_right_mm * MM_TO_PT * 0.5 if tile.overlap_right_mm > 0.5 else 0.0)
        ry_top = box_y1 - (tile.overlap_top_mm * MM_TO_PT * 0.5 if tile.overlap_top_mm > 0.5 else 0.0)
        ry_bot = box_y0 + (tile.overlap_bottom_mm * MM_TO_PT * 0.5 if tile.overlap_bottom_mm > 0.5 else 0.0)

        corners = [
            (rx_left, ry_top),
            (rx_right, ry_top),
            (rx_left, ry_bot),
            (rx_right, ry_bot),
        ]
        arm = 4.5 * MM_TO_PT
        rad = 1.6 * MM_TO_PT
        for cx, cy in corners:
            c.line(cx - arm, cy, cx + arm, cy)
            c.line(cx, cy - arm, cx, cy + arm)
            c.circle(cx, cy, rad, stroke=1, fill=0)
        c.restoreState()

    # 4. 页眉切片坐标标签（纯 ASCII 保证无字体依赖，始终清晰）
    if config.show_tile_labels:
        c.saveState()
        c.setFillColor(HexColor("#334155"))
        c.setFont("Helvetica-Bold", 7.5)
        scale_pct = config.scale * 100.0
        header_y = ph_pt - max(2.8 * MM_TO_PT, margin_pt * 0.55)
        safe_name = source_filename.encode("ascii", errors="ignore").decode("ascii").strip()
        if not safe_name:
            safe_name = "PDF_Tile"
        if len(safe_name) > 36:
            safe_name = safe_name[:33] + "..."
        left_text = (
            f"TILE {tile.label}  ({tile_seq_index}/{total_enabled})  |  "
            f"Scale {scale_pct:.1f}%  |  Overlap {config.overlap_mm:.1f}mm"
        )
        # 避让四角十字靶标，左右各缩进 9mm
        inset = 9.0 * MM_TO_PT
        neighbors = []
        if tile.col > 0:
            neighbors.append(f"L:R{tile.row + 1}-C{tile.col}")
        if tile.col < plan.cols - 1:
            neighbors.append(f"R:R{tile.row + 1}-C{tile.col + 2}")
        if tile.row > 0:
            neighbors.append(f"T:R{tile.row}-C{tile.col + 1}")
        if tile.row < plan.rows - 1:
            neighbors.append(f"B:R{tile.row + 2}-C{tile.col + 1}")
        nb_str = ("  [" + " ".join(neighbors) + "]") if neighbors else ""
        c.drawString(box_x0 + inset, header_y, left_text + nb_str)
        c.setFont("Helvetica", 6.8)
        c.drawRightString(box_x1 - inset, header_y, safe_name)
        c.restoreState()

    # 5. 100mm 实测 1:1 校验标尺（印在第一页底边距，方便钢尺核验打印比例）
    if config.show_calibration_ruler and tile_seq_index == 1 and plan.printable_w_mm >= 115.0:
        c.saveState()
        ruler_y = max(2.0 * MM_TO_PT, margin_pt * 0.45)
        ruler_x0 = box_x0
        ruler_len_pt = 100.0 * MM_TO_PT * config.calibration_x
        c.setStrokeColor(HexColor("#0F172A"))
        c.setFillColor(HexColor("#0F172A"))
        c.setLineWidth(0.5)
        c.line(ruler_x0, ruler_y, ruler_x0 + ruler_len_pt, ruler_y)
        for mm in range(0, 101, 5):
            tx = ruler_x0 + mm * MM_TO_PT * config.calibration_x
            tick_h = 2.4 * MM_TO_PT if mm % 10 == 0 else 1.3 * MM_TO_PT
            c.line(tx, ruler_y, tx, ruler_y + tick_h)
        c.setFont("Helvetica", 6.0)
        c.drawString(ruler_x0 + ruler_len_pt + 3.0, ruler_y + 0.5, "100mm 1:1 Check")
        c.restoreState()

    c.showPage()
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def _create_overview_page(
    plan: TilingPlan,
    config: TileConfig,
    source_filename: str,
) -> PageObject:
    """生成首页“拼接总览索引图”，展示网格排布与各页编号。"""
    from pypdf import PdfReader
    from reportlab.lib.colors import Color, HexColor
    from reportlab.pdfgen import canvas as rl_canvas

    pw_pt = plan.paper_w_mm * MM_TO_PT
    ph_pt = plan.paper_h_mm * MM_TO_PT

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(pw_pt, ph_pt))

    pad = 16.0 * MM_TO_PT
    # 标题
    c.setFillColor(HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 13)
    c.drawString(pad, ph_pt - pad, "ASSEMBLY MAP  /  1:1 TILED PRINT INDEX")

    c.setFont("Helvetica", 8.5)
    c.setFillColor(HexColor("#475569"))
    info_line = (
        f"Original: {plan.src_w_mm:.1f} x {plan.src_h_mm:.1f} mm  |  "
        f"Paper: {config.paper_name} ({plan.paper_w_mm:.0f} x {plan.paper_h_mm:.0f} mm)  |  "
        f"Scale: {config.scale * 100:.1f}%  |  "
        f"Grid: {plan.cols} cols x {plan.rows} rows ({plan.enabled_count}/{plan.total_tiles} active)"
    )
    c.drawString(pad, ph_pt - pad - 15, info_line)

    # 计算总览示意图的包围盒
    all_x0 = min([0.0] + [t.src_x_mm for t in plan.tiles])
    all_y0 = min([0.0] + [t.src_y_mm for t in plan.tiles])
    all_x1 = max([plan.src_w_mm] + [t.src_x_mm + t.src_w_mm for t in plan.tiles])
    all_y1 = max([plan.src_h_mm] + [t.src_y_mm + t.src_h_mm for t in plan.tiles])
    span_w = max(1.0, all_x1 - all_x0)
    span_h = max(1.0, all_y1 - all_y0)

    avail_w = pw_pt - 2 * pad
    avail_h = ph_pt - 2 * pad - 45
    fit_scale = min(avail_w / span_w, avail_h / span_h)

    draw_w = span_w * fit_scale
    draw_h = span_h * fit_scale
    ox = pad + (avail_w - draw_w) * 0.5
    oy_top = ph_pt - pad - 36 - (avail_h - draw_h) * 0.5

    def to_pt(xmm: float, ymm: float) -> Tuple[float, float]:
        return (ox + (xmm - all_x0) * fit_scale, oy_top - (ymm - all_y0) * fit_scale)

    # 绘制原图轮廓底框
    dx0, dy_top = to_pt(0.0, 0.0)
    dx1, dy_bot = to_pt(plan.src_w_mm, plan.src_h_mm)
    c.setFillColor(HexColor("#F8FAFC"))
    c.setStrokeColor(HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.rect(dx0, dy_bot, dx1 - dx0, dy_top - dy_bot, stroke=1, fill=1)

    # 绘制每个切片格子与编号
    seq = 0
    for tile in plan.tiles:
        tx0, ty_top = to_pt(tile.src_x_mm, tile.src_y_mm)
        tx1, ty_bot = to_pt(tile.src_x_mm + tile.src_w_mm, tile.src_y_mm + tile.src_h_mm)
        w = tx1 - tx0
        h = ty_top - ty_bot

        if tile.enabled:
            seq += 1
            c.setFillColor(Color(0.15, 0.39, 0.92, alpha=0.10))
            c.setStrokeColor(HexColor("#2563EB"))
            c.setLineWidth(0.8)
            c.rect(tx0, ty_bot, w, h, stroke=1, fill=1)

            c.setFillColor(HexColor("#1E3A8A"))
            c.setFont("Helvetica-Bold", max(7.0, min(11.0, min(w, h) * 0.22)))
            c.drawCentredString((tx0 + tx1) * 0.5, (ty_bot + ty_top) * 0.5 + 2, tile.label)
            c.setFont("Helvetica", max(6.0, min(8.5, min(w, h) * 0.16)))
            c.drawCentredString((tx0 + tx1) * 0.5, (ty_bot + ty_top) * 0.5 - 9, f"Page #{seq}")
        else:
            c.setFillColor(Color(0.58, 0.64, 0.72, alpha=0.18))
            c.setStrokeColor(HexColor("#94A3B8"))
            c.setDash(3, 3)
            c.rect(tx0, ty_bot, w, h, stroke=1, fill=1)
            c.setDash()
            c.setFillColor(HexColor("#94A3B8"))
            c.setFont("Helvetica", 7.5)
            c.drawCentredString((tx0 + tx1) * 0.5, (ty_bot + ty_top) * 0.5 - 2, f"{tile.label} (Skip)")

    c.setFillColor(HexColor("#64748B"))
    c.setFont("Helvetica", 7.5)
    c.drawString(pad, pad * 0.6, "Tip: Print all pages at 'Actual Size (100%)' / Do NOT use 'Fit to Page'.")
    c.showPage()
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def _apply_vector_clip_and_merge(
    out_page: PageObject,
    src_page_template: PageObject,
    clip_x0: float,
    clip_y0: float,
    clip_w: float,
    clip_h: float,
    transform: Transformation,
) -> None:
    """将原页矢量内容经仿射变换后精确裁剪到目标矩形，避免内容溢出到页边距。"""
    from pypdf.generic import ContentStream, NameObject, NumberObject

    tile_src = copy.deepcopy(src_page_template)
    # 合并变换后的原页内容
    out_page.merge_transformed_page(tile_src, transform, over=False)

    # 在输出页内容流最外层包裹严格矩形裁剪路径 (q x y w h re W n ... Q)
    # 这样无论原图多大，超出打印框的部分都会被矢量硬裁剪，页边距绝对干净
    existing_stream = ContentStream(out_page.get_contents(), out_page.pdf)
    prefix_ops = [
        ([], b"q"),
        (
            [
                NumberObject(round(clip_x0, 4)),
                NumberObject(round(clip_y0, 4)),
                NumberObject(round(clip_w, 4)),
                NumberObject(round(clip_h, 4)),
            ],
            b"re",
        ),
        ([], b"W"),
        ([], b"n"),
    ]
    suffix_ops = [([], b"Q")]
    existing_stream.operations = prefix_ops + existing_stream.operations + suffix_ops
    out_page[NameObject("/Contents")] = existing_stream


def export_tiled_pdf(
    src_pdf_path: str | Path,
    page_index: int,
    config: TileConfig,
    output_pdf_path: str | Path,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> TilingPlan:
    """将指定 PDF 页按严格 1:1 比例矢量分割导出为多页 A4/A3 可拼接 PDF。"""
    from pypdf import PageObject, PdfReader, PdfWriter, Transformation
    from pypdf.generic import RectangleObject

    src_path = Path(src_pdf_path)
    reader = PdfReader(str(src_path))
    if page_index < 0 or page_index >= len(reader.pages):
        raise IndexError(f"页码超出范围: {page_index + 1} / {len(reader.pages)}")

    raw_page = copy.deepcopy(reader.pages[page_index])
    # 将页面 /Rotate 规范化到内容流中，使坐标系与视觉方向 100% 一致
    if int(raw_page.get("/Rotate", 0)) % 360 != 0:
        raw_page.transfer_rotation_to_content()

    crop = raw_page.cropbox
    crop_x0 = float(crop.left)
    crop_y0 = float(crop.bottom)
    crop_x1 = float(crop.right)
    crop_y1 = float(crop.top)
    src_w_mm = (crop_x1 - crop_x0) * PT_TO_MM
    src_h_mm = (crop_y1 - crop_y0) * PT_TO_MM

    plan = compute_tiling_plan(src_w_mm, src_h_mm, config)
    enabled = plan.enabled_tiles
    if not enabled:
        raise ValueError("没有可打印的切片（所有切片均已被禁用）。")

    writer = PdfWriter()
    pw_pt = plan.paper_w_mm * MM_TO_PT
    ph_pt = plan.paper_h_mm * MM_TO_PT
    margin_pt = config.margin_mm * MM_TO_PT

    sx = max(0.05, config.scale * config.calibration_x)
    sy = max(0.05, config.scale * config.calibration_y)

    if config.include_overview_page:
        overview_page = _create_overview_page(plan, config, src_path.name)
        writer.add_page(overview_page)

    total_steps = len(enabled)
    for idx, tile in enumerate(enabled, start=1):
        out_page = PageObject.create_blank_page(width=pw_pt, height=ph_pt)

        # 计算源区域左下角与右上角（PDF 坐标系：左下角原点）
        src_x0_pt = crop_x0 + tile.src_x_mm * MM_TO_PT
        src_y_bot_pt = crop_y1 - (tile.src_y_mm + tile.src_h_mm) * MM_TO_PT
        src_h_pt = tile.src_h_mm * MM_TO_PT

        # 目标区域宽高（受单页可打印区上限约束）
        clip_w_pt = min(tile.dst_w_mm, plan.printable_w_mm) * MM_TO_PT
        clip_h_pt = min(tile.dst_h_mm, plan.printable_h_mm) * MM_TO_PT
        clip_x0_pt = margin_pt
        clip_y1_pt = ph_pt - margin_pt
        clip_y0_pt = clip_y1_pt - clip_h_pt

        # 仿射变换：先平移源区域左下角到原点 -> 缩放 -> 平移使源区域顶边对齐 clip_y1_pt
        ty2 = clip_y1_pt - src_h_pt * sy
        transform = (
            Transformation()
            .translate(tx=-src_x0_pt, ty=-src_y_bot_pt)
            .scale(sx=sx, sy=sy)
            .translate(tx=clip_x0_pt, ty=ty2)
        )

        # 额外将原页裁剪到原图有效范围，防止越界伪影
        _apply_vector_clip_and_merge(
            out_page=out_page,
            src_page_template=raw_page,
            clip_x0=clip_x0_pt,
            clip_y0=clip_y0_pt,
            clip_w=clip_w_pt,
            clip_h=clip_h_pt,
            transform=transform,
        )

        # 叠加矢量拼接标记层（裁剪虚线、十字靶标、页眉坐标、100mm 标尺）
        marks_page = _create_marks_overlay_page(
            tile=tile,
            plan=plan,
            config=config,
            source_filename=src_path.name,
            tile_seq_index=idx,
            total_enabled=total_steps,
        )
        out_page.merge_page(marks_page)

        # 显式规范 MediaBox / CropBox
        box = RectangleObject([0.0, 0.0, pw_pt, ph_pt])
        out_page.mediabox = box
        out_page.cropbox = box
        writer.add_page(out_page)

        if progress_callback:
            progress_callback(idx, total_steps)

    out_path = Path(output_pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as f:
        writer.write(f)

    return plan

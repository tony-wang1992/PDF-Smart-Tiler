"""核心引擎自动化测试：生成 A1 工程图纸 PDF，验证 1:1 分割到 A4/A3、自由分割线与空白检测。"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas as rl_canvas

# 确保可以从项目根目录导入
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import MM_TO_PT, PT_TO_MM, PaperOrientation, SplitMode, TileConfig
from core.tiler_engine import (
    compute_centered_offset,
    compute_tiling_plan,
    detect_blank_tiles,
    export_tiled_pdf,
    get_pdf_info,
    render_page_to_pil,
)


def create_sample_a1_drawing(out_path: Path) -> None:
    """生成一张标准 A1 (841×594 mm) 工程图样式的矢量测试 PDF（带 100mm 刻度网与图形）。"""
    w_mm, h_mm = 841.0, 594.0
    w_pt, h_pt = w_mm * MM_TO_PT, h_mm * MM_TO_PT
    c = rl_canvas.Canvas(str(out_path), pagesize=(w_pt, h_pt))

    # 图框
    c.setStrokeColor(HexColor("#0F172A"))
    c.setLineWidth(2.0)
    c.rect(15 * MM_TO_PT, 15 * MM_TO_PT, (w_mm - 30) * MM_TO_PT, (h_mm - 30) * MM_TO_PT)

    # 100mm 参考网格线（用于验证 1:1 比例与拼接对齐）
    c.setStrokeColor(HexColor("#CBD5E1"))
    c.setLineWidth(0.6)
    for x in range(100, int(w_mm), 100):
        c.line(x * MM_TO_PT, 15 * MM_TO_PT, x * MM_TO_PT, (h_mm - 15) * MM_TO_PT)
        c.setFillColor(HexColor("#475569"))
        c.setFont("Helvetica", 10)
        c.drawString(x * MM_TO_PT + 3, (h_mm - 24) * MM_TO_PT, f"X={x}mm")
    for y in range(100, int(h_mm), 100):
        c.line(15 * MM_TO_PT, y * MM_TO_PT, (w_mm - 15) * MM_TO_PT, y * MM_TO_PT)
        c.drawString(20 * MM_TO_PT, y * MM_TO_PT + 3, f"Y={y}mm")

    # 中心大圆形机械零件示意（直径 320mm，跨多张 A4 纸拼接）
    cx, cy = 420.5 * MM_TO_PT, 300.0 * MM_TO_PT
    c.setStrokeColor(HexColor("#1D4ED8"))
    c.setLineWidth(2.2)
    c.circle(cx, cy, 160 * MM_TO_PT)
    c.circle(cx, cy, 95 * MM_TO_PT)
    c.setStrokeColor(HexColor("#DC2626"))
    c.setLineWidth(1.2)
    c.line(cx - 220 * MM_TO_PT, cy, cx + 220 * MM_TO_PT, cy)
    c.line(cx, cy - 200 * MM_TO_PT, cx, cy + 200 * MM_TO_PT)

    # 标题栏（右下角）
    c.setStrokeColor(HexColor("#0F172A"))
    c.setLineWidth(1.5)
    c.rect((w_mm - 195) * MM_TO_PT, 15 * MM_TO_PT, 180 * MM_TO_PT, 55 * MM_TO_PT)
    c.setFillColor(HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 16)
    c.drawString((w_mm - 185) * MM_TO_PT, 48 * MM_TO_PT, "A1 1:1 ENGINEERING TEST")
    c.setFont("Helvetica", 11)
    c.drawString((w_mm - 185) * MM_TO_PT, 30 * MM_TO_PT, "841 x 594 mm  |  SCALE 1:1")

    c.showPage()
    c.save()


def run_tests(preview_dir: Path | None = None) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        src_pdf = tmp_dir / "sample_a1.pdf"
        create_sample_a1_drawing(src_pdf)

        # 1. 验证尺寸读取
        num_pages, sizes = get_pdf_info(src_pdf)
        assert num_pages == 1
        w_mm, h_mm = sizes[0]
        assert abs(w_mm - 841.0) < 0.2 and abs(h_mm - 594.0) < 0.2, f"Unexpected size: {sizes[0]}"
        print(f"[PASS] get_pdf_info: {w_mm:.2f} x {h_mm:.2f} mm")

        # 2. 验证 A4 1:1 智能网格平铺 + 居中偏移
        cfg_a4 = TileConfig(
            paper_name="A4",
            orientation=PaperOrientation.AUTO,
            scale=1.0,
            margin_mm=6.0,
            overlap_mm=10.0,
            split_mode=SplitMode.GRID,
            show_overlap_shading=True,
            include_overview_page=True,
        )
        ox, oy = compute_centered_offset(w_mm, h_mm, cfg_a4)
        cfg_a4.offset_x_mm = ox
        cfg_a4.offset_y_mm = oy

        out_a4 = tmp_dir / "tiled_a4.pdf"
        plan_a4 = export_tiled_pdf(src_pdf, 0, cfg_a4, out_a4)
        reader_a4 = PdfReader(str(out_a4))
        assert len(reader_a4.pages) == plan_a4.enabled_count + 1  # +1 拼接总览页
        p0 = reader_a4.pages[1]
        pw_mm = float(p0.mediabox.width) * PT_TO_MM
        ph_mm = float(p0.mediabox.height) * PT_TO_MM
        assert (abs(pw_mm - 297.0) < 0.2 and abs(ph_mm - 210.0) < 0.2) or (
            abs(pw_mm - 210.0) < 0.2 and abs(ph_mm - 297.0) < 0.2
        )
        print(
            f"[PASS] A4 1:1 tiling: {plan_a4.cols}x{plan_a4.rows}={plan_a4.total_tiles} tiles, "
            f"paper={pw_mm:.1f}x{ph_mm:.1f}mm"
        )

        # 3. 验证 A3 1:1 分割
        cfg_a3 = TileConfig(
            paper_name="A3",
            orientation=PaperOrientation.LANDSCAPE,
            scale=1.0,
            margin_mm=5.0,
            overlap_mm=10.0,
            include_overview_page=False,
        )
        out_a3 = tmp_dir / "tiled_a3.pdf"
        plan_a3 = export_tiled_pdf(src_pdf, 0, cfg_a3, out_a3)
        reader_a3 = PdfReader(str(out_a3))
        assert len(reader_a3.pages) == plan_a3.enabled_count
        print(f"[PASS] A3 1:1 tiling: {plan_a3.cols}x{plan_a3.rows}={plan_a3.total_tiles} tiles")

        # 4. 验证自由分割线模式（含超纸张预警检测）
        cfg_custom = TileConfig(
            paper_name="A3",
            orientation=PaperOrientation.LANDSCAPE,
            scale=1.0,
            margin_mm=6.0,
            overlap_mm=10.0,
            split_mode=SplitMode.CUSTOM,
            custom_x_splits=[350.0, 700.0],
            custom_y_splits=[260.0, 500.0],
        )
        plan_custom = compute_tiling_plan(w_mm, h_mm, cfg_custom)
        assert plan_custom.cols == 3 and plan_custom.rows == 3
        assert not plan_custom.any_exceeds_paper
        out_custom = tmp_dir / "tiled_custom.pdf"
        export_tiled_pdf(src_pdf, 0, cfg_custom, out_custom)
        print(f"[PASS] Custom split lines: {plan_custom.cols}x{plan_custom.rows}, exceeds={plan_custom.any_exceeds_paper}")

        # 5. 验证空白切片检测
        pil_img = render_page_to_pil(src_pdf, 0, max_side_px=1200)
        blanks = detect_blank_tiles(pil_img, plan_a4)
        print(f"[PASS] Blank tile detection ran cleanly, detected {len(blanks)} blank tiles")

        # 可选保存渲染预览图用于视觉检查
        if preview_dir is not None:
            preview_dir.mkdir(parents=True, exist_ok=True)
            for idx in (0, 1, min(5, len(reader_a4.pages) - 1)):
                img = render_page_to_pil(out_a4, idx, max_side_px=1400)
                p_out = preview_dir / f"verify_a4_page_{idx}.png"
                img.save(p_out)
                print(f"PREVIEW_PNG: {p_out.resolve()}")


if __name__ == "__main__":
    p_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    run_tests(p_dir)
    print("ALL ENGINE TESTS PASSED!")

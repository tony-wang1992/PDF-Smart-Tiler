"""数据模型与常量定义（毫米与 PDF 点换算、纸张规格、切片配置）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Set, Tuple

# 1 inch = 25.4 mm = 72 PDF points (1:1 精确换算基准)
MM_PER_INCH: float = 25.4
PT_PER_INCH: float = 72.0
MM_TO_PT: float = PT_PER_INCH / MM_PER_INCH  # 2.834645669291339
PT_TO_MM: float = MM_PER_INCH / PT_PER_INCH  # 0.35277777777777775


class PaperOrientation(str, Enum):
    AUTO = "auto"            # 自动选择最少页数的方向
    PORTRAIT = "portrait"    # 纵向
    LANDSCAPE = "landscape"  # 横向


class SplitMode(str, Enum):
    GRID = "grid"      # 1:1 智能网格平铺（可整体拖动偏移）
    CUSTOM = "custom"  # 可视化自由分割线（可逐条拖动、增删）


# 常用标准纸张（短边 × 长边，单位 mm）
PAPER_PRESETS_MM: Dict[str, Tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "A5": (148.0, 210.0),
    "B4 (JIS)": (257.0, 364.0),
    "B5 (JIS)": (182.0, 257.0),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
    "Tabloid (11×17)": (279.4, 431.8),
    "自定义": (210.0, 297.0),
}

# 标准图纸尺寸识别参考（短边 × 长边，单位 mm）
STANDARD_DRAWING_SIZES: List[Tuple[str, float, float]] = [
    ("A0", 841.0, 1189.0),
    ("A1", 594.0, 841.0),
    ("A2", 420.0, 594.0),
    ("A3", 297.0, 420.0),
    ("A4", 210.0, 297.0),
    ("A5", 148.0, 210.0),
    ("B0", 1000.0, 1414.0),
    ("B1", 707.0, 1000.0),
    ("B2", 500.0, 707.0),
    ("B3", 353.0, 500.0),
    ("B4", 257.0, 364.0),
]


def detect_standard_size_label(width_mm: float, height_mm: float, tol_mm: float = 6.0) -> str:
    """根据页面物理尺寸自动识别标准图纸幅面名称。"""
    short_s, long_s = sorted((width_mm, height_mm))
    orient = "横向" if width_mm >= height_mm else "纵向"
    for name, std_short, std_long in STANDARD_DRAWING_SIZES:
        if abs(short_s - std_short) <= tol_mm and abs(long_s - std_long) <= tol_mm:
            return f"{name} {orient}"
    return f"非标大幅面 ({orient})"


@dataclass
class TileConfig:
    """分割与打印配置参数。"""

    paper_name: str = "A4"
    custom_paper_w_mm: float = 210.0
    custom_paper_h_mm: float = 297.0
    orientation: PaperOrientation = PaperOrientation.AUTO

    # 比例控制：1.0 = 严格 1:1 原比例
    scale: float = 1.0
    # 打印机物理微调校准系数（默认 1.000，例如 0.998 或 1.002）
    calibration_x: float = 1.0
    calibration_y: float = 1.0

    # 边距与拼接重叠（单位 mm）
    margin_mm: float = 6.0
    overlap_mm: float = 10.0

    # 分割模式
    split_mode: SplitMode = SplitMode.GRID

    # 网格模式下的整体偏移（单位：原图 mm，可正可负）
    offset_x_mm: float = 0.0
    offset_y_mm: float = 0.0

    # 自由分割线模式下的分割线位置（单位：原图 mm，不含 0 和页面总宽/高）
    custom_x_splits: List[float] = field(default_factory=list)
    custom_y_splits: List[float] = field(default_factory=list)

    # 被用户点击禁用的切片集合 {(row, col), ...}，从 0 开始
    disabled_tiles: Set[Tuple[int, int]] = field(default_factory=set)

    # 拼接辅助标记
    show_cut_marks: bool = True          # 裁剪虚线框
    show_reg_marks: bool = True          # 十字对位校准靶标
    show_overlap_shading: bool = False   # 重叠粘贴区浅灰斜线提示
    show_tile_labels: bool = True        # 页眉/页脚切片坐标 (R1-C1)
    show_calibration_ruler: bool = True  # 100mm 1:1 实测校验标尺
    include_overview_page: bool = True   # 首页附带拼接总览索引图

    def get_base_paper_mm(self) -> Tuple[float, float]:
        """返回所选纸张的 (短边, 长边) mm。"""
        if self.paper_name == "自定义" or self.paper_name not in PAPER_PRESETS_MM:
            return (max(50.0, self.custom_paper_w_mm), max(50.0, self.custom_paper_h_mm))
        return PAPER_PRESETS_MM[self.paper_name]

    def resolve_paper_mm(self, src_w_mm: float, src_h_mm: float) -> Tuple[float, float, PaperOrientation]:
        """返回最终生效的 (纸宽, 纸高, 实际方向)。"""
        p_short, p_long = self.get_base_paper_mm()
        if self.orientation == PaperOrientation.PORTRAIT:
            return (p_short, p_long, PaperOrientation.PORTRAIT)
        if self.orientation == PaperOrientation.LANDSCAPE:
            return (p_long, p_short, PaperOrientation.LANDSCAPE)

        # AUTO：比较纵向与横向所需总页数，选页数更少（若相同选更贴合长宽比）的方向
        c_p = self._estimate_grid_count(src_w_mm, src_h_mm, p_short, p_long)
        c_l = self._estimate_grid_count(src_w_mm, src_h_mm, p_long, p_short)
        if c_l < c_p:
            return (p_long, p_short, PaperOrientation.LANDSCAPE)
        if c_p < c_l:
            return (p_short, p_long, PaperOrientation.PORTRAIT)
        # 页数相同时，宽图优先横向，竖图优先纵向
        if src_w_mm >= src_h_mm:
            return (p_long, p_short, PaperOrientation.LANDSCAPE)
        return (p_short, p_long, PaperOrientation.PORTRAIT)

    def _estimate_grid_count(self, src_w: float, src_h: float, pw: float, ph: float) -> int:
        import math

        sx = max(0.05, self.scale * self.calibration_x)
        sy = max(0.05, self.scale * self.calibration_y)
        print_w = max(10.0, pw - 2.0 * self.margin_mm)
        print_h = max(10.0, ph - 2.0 * self.margin_mm)
        overlap = min(self.overlap_mm, print_w * 0.45, print_h * 0.45)
        step_w = max(5.0, print_w - overlap)
        step_h = max(5.0, print_h - overlap)

        eff_w = src_w * sx
        eff_h = src_h * sy
        cols = 1 if eff_w <= print_w + 1e-4 else 1 + math.ceil((eff_w - print_w) / step_w - 1e-6)
        rows = 1 if eff_h <= print_h + 1e-4 else 1 + math.ceil((eff_h - print_h) / step_h - 1e-6)
        return cols * rows


@dataclass
class TileRect:
    """单个输出切片在原图坐标系（左上角原点，mm）及输出纸张上的映射信息。"""

    row: int
    col: int
    # 在原图上的截取区域（左上角原点，单位 mm；可能超出 [0, src_w/h]，绘制时自动留白）
    src_x_mm: float
    src_y_mm: float
    src_w_mm: float
    src_h_mm: float
    # 在输出纸张上实际占用的打印区域宽高（mm）
    dst_w_mm: float
    dst_h_mm: float
    # 与相邻切片的重叠边宽（mm，用于绘制对位靶标与粘贴提示）
    overlap_left_mm: float = 0.0
    overlap_right_mm: float = 0.0
    overlap_top_mm: float = 0.0
    overlap_bottom_mm: float = 0.0
    # 是否启用打印
    enabled: bool = True
    # 是否超出当前纸张单页可打印范围（自由分割线模式下提醒用户）
    exceeds_paper: bool = False

    @property
    def label(self) -> str:
        return f"R{self.row + 1}-C{self.col + 1}"

    @property
    def cn_label(self) -> str:
        return f"第{self.row + 1}行 第{self.col + 1}列"


@dataclass
class TilingPlan:
    """完整的分页计算结果。"""

    src_w_mm: float
    src_h_mm: float
    paper_w_mm: float
    paper_h_mm: float
    resolved_orientation: PaperOrientation
    printable_w_mm: float
    printable_h_mm: float
    rows: int
    cols: int
    tiles: List[TileRect]
    x_lines_mm: List[float]  # 内部分割线 X 坐标（原图 mm）
    y_lines_mm: List[float]  # 内部分割线 Y 坐标（原图 mm）

    @property
    def total_tiles(self) -> int:
        return len(self.tiles)

    @property
    def enabled_tiles(self) -> List[TileRect]:
        return [t for t in self.tiles if t.enabled]

    @property
    def enabled_count(self) -> int:
        return sum(1 for t in self.tiles if t.enabled)

    @property
    def any_exceeds_paper(self) -> bool:
        return any(t.exceeds_paper and t.enabled for t in self.tiles)

"""本地用户偏好配置持久化（JSON）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

from .models import PaperOrientation, SplitMode, TileConfig


def _config_file_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    cfg_dir = Path(base) / "PDFTilerPro"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir / "settings.json"


def load_preferences() -> Dict[str, Any]:
    path = _config_file_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_preferences(config: TileConfig, extra: Dict[str, Any] | None = None) -> None:
    data: Dict[str, Any] = {
        "paper_name": config.paper_name,
        "custom_paper_w_mm": config.custom_paper_w_mm,
        "custom_paper_h_mm": config.custom_paper_h_mm,
        "orientation": config.orientation.value,
        "scale": config.scale,
        "calibration_x": config.calibration_x,
        "calibration_y": config.calibration_y,
        "margin_mm": config.margin_mm,
        "overlap_mm": config.overlap_mm,
        "split_mode": config.split_mode.value,
        "show_cut_marks": config.show_cut_marks,
        "show_reg_marks": config.show_reg_marks,
        "show_overlap_shading": config.show_overlap_shading,
        "show_tile_labels": config.show_tile_labels,
        "show_calibration_ruler": config.show_calibration_ruler,
        "include_overview_page": config.include_overview_page,
    }
    if extra:
        data.update(extra)
    try:
        _config_file_path().write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def apply_preferences_to_config(config: TileConfig, prefs: Dict[str, Any]) -> None:
    if not prefs:
        return
    if "paper_name" in prefs:
        config.paper_name = str(prefs["paper_name"])
    if "custom_paper_w_mm" in prefs:
        config.custom_paper_w_mm = float(prefs["custom_paper_w_mm"])
    if "custom_paper_h_mm" in prefs:
        config.custom_paper_h_mm = float(prefs["custom_paper_h_mm"])
    if "orientation" in prefs:
        try:
            config.orientation = PaperOrientation(prefs["orientation"])
        except ValueError:
            pass
    if "calibration_x" in prefs:
        config.calibration_x = float(prefs["calibration_x"])
    if "calibration_y" in prefs:
        config.calibration_y = float(prefs["calibration_y"])
    if "margin_mm" in prefs:
        config.margin_mm = float(prefs["margin_mm"])
    if "overlap_mm" in prefs:
        config.overlap_mm = float(prefs["overlap_mm"])
    if "show_cut_marks" in prefs:
        config.show_cut_marks = bool(prefs["show_cut_marks"])
    if "show_reg_marks" in prefs:
        config.show_reg_marks = bool(prefs["show_reg_marks"])
    if "show_overlap_shading" in prefs:
        config.show_overlap_shading = bool(prefs["show_overlap_shading"])
    if "show_tile_labels" in prefs:
        config.show_tile_labels = bool(prefs["show_tile_labels"])
    if "show_calibration_ruler" in prefs:
        config.show_calibration_ruler = bool(prefs["show_calibration_ruler"])
    if "include_overview_page" in prefs:
        config.include_overview_page = bool(prefs["include_overview_page"])

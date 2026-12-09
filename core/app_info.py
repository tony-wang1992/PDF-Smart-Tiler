"""应用元信息（名称、版本号、资源路径解析）。"""

from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "PDF智能分割"
APP_VERSION = "1.0.0"
APP_DISPLAY_TITLE = f"{APP_NAME} v{APP_VERSION}"
APP_USER_MODEL_ID = f"PDFSmartTiler.Desktop.{APP_VERSION}"


def get_resource_path(relative_path: str) -> Path:
    """兼容源码运行与 PyInstaller 打包后的资源路径解析。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path

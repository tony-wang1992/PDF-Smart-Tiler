"""PDF智能分割 程序入口。"""

from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from core.app_info import (
    APP_DISPLAY_TITLE,
    APP_NAME,
    APP_USER_MODEL_ID,
    APP_VERSION,
    get_resource_path,
)
from ui.main_window import MainWindow


def main() -> int:
    # 让 Windows 任务栏正确关联自定义应用图标
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass

    # 适配 Windows 高分屏 (125% / 150% / 200% 缩放)
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_TITLE)
    app.setApplicationVersion(APP_VERSION)

    icon_path = get_resource_path("assets/app_icon.ico")
    if not icon_path.is_file():
        icon_path = get_resource_path("assets/app_icon.png")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    # 支持将 PDF 文件直接拖放到 .exe 图标上启动
    initial_pdf = None
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".pdf"):
        cand = Path(sys.argv[1])
        if cand.is_file():
            initial_pdf = str(cand)

    def _excepthook(exc_type, exc_value, exc_tb):
        err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        QMessageBox.critical(None, "程序发生未预期错误", err_msg[-1500:])

    sys.excepthook = _excepthook

    window = MainWindow(initial_pdf=initial_pdf)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

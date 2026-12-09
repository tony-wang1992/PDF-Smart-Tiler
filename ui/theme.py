"""现代简洁风格 QSS 主题（浅色工业工程风 / 深色护眼风）。"""

LIGHT_THEME = """
QMainWindow, QWidget {
    background-color: #F8FAFC;
    color: #0F172A;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}

QToolBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
    spacing: 6px;
    padding: 6px 10px;
}

QToolBar QToolButton, QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 11px;
    font-weight: 500;
}

QToolBar QToolButton:hover, QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}

QToolBar QToolButton:pressed, QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    font-weight: 600;
    padding: 8px 14px;
}

QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #93C5FD;
    border-color: #93C5FD;
}

QPushButton#SuccessBtn {
    background-color: #0F766E;
    color: #FFFFFF;
    border: 1px solid #0D9488;
    font-weight: 600;
    padding: 8px 14px;
}

QPushButton#SuccessBtn:hover {
    background-color: #115E59;
}

QPushButton#SuccessBtn:disabled {
    background-color: #99F6E4;
    border-color: #99F6E4;
    color: #FFFFFF;
}

QPushButton#SegmentedBtn {
    background-color: #F1F5F9;
    color: #475569;
    border: 1px solid #CBD5E1;
    padding: 6px 10px;
}

QPushButton#SegmentedBtn:checked {
    background-color: #2563EB;
    color: #FFFFFF;
    border-color: #1D4ED8;
    font-weight: 600;
}

QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #1E293B;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: #FFFFFF;
    color: #0F172A;
}

QComboBox, QDoubleSpinBox, QSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    padding: 4px 8px;
    min-height: 24px;
}

QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {
    border-color: #2563EB;
}

QCheckBox {
    spacing: 7px;
    color: #1E293B;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QStatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #475569;
    font-size: 12px;
}

QLabel#MutedLabel {
    color: #64748B;
    font-size: 12px;
}

QLabel#BadgeInfo {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 5px;
    padding: 4px 8px;
    font-weight: 600;
}

QLabel#BadgeWarn {
    background-color: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
    border-radius: 5px;
    padding: 4px 8px;
    font-weight: 600;
}
"""

DARK_THEME = """
QMainWindow, QWidget {
    background-color: #0F172A;
    color: #F1F5F9;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}

QToolBar {
    background-color: #1E293B;
    border-bottom: 1px solid #334155;
    spacing: 6px;
    padding: 6px 10px;
}

QToolBar QToolButton, QPushButton {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 5px 11px;
    font-weight: 500;
}

QToolBar QToolButton:hover, QPushButton:hover {
    background-color: #334155;
    border-color: #64748B;
}

QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #3B82F6;
    font-weight: 600;
    padding: 8px 14px;
}

QPushButton#PrimaryBtn:hover {
    background-color: #3B82F6;
}

QPushButton#SuccessBtn {
    background-color: #0D9488;
    color: #FFFFFF;
    border: 1px solid #14B8A6;
    font-weight: 600;
    padding: 8px 14px;
}

QPushButton#SuccessBtn:hover {
    background-color: #14B8A6;
}

QPushButton#SegmentedBtn {
    background-color: #0F172A;
    color: #94A3B8;
    border: 1px solid #475569;
    padding: 6px 10px;
}

QPushButton#SegmentedBtn:checked {
    background-color: #2563EB;
    color: #FFFFFF;
    border-color: #3B82F6;
    font-weight: 600;
}

QGroupBox {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #F8FAFC;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    background-color: #1E293B;
    color: #F8FAFC;
}

QComboBox, QDoubleSpinBox, QSpinBox {
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid #475569;
    border-radius: 5px;
    padding: 4px 8px;
    min-height: 24px;
}

QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {
    border-color: #3B82F6;
}

QCheckBox {
    spacing: 7px;
    color: #E2E8F0;
}

QScrollArea {
    border: none;
    background-color: transparent;
}

QStatusBar {
    background-color: #1E293B;
    border-top: 1px solid #334155;
    color: #94A3B8;
    font-size: 12px;
}

QLabel#MutedLabel {
    color: #94A3B8;
    font-size: 12px;
}

QLabel#BadgeInfo {
    background-color: #1E3A8A;
    color: #DBEAFE;
    border: 1px solid #2563EB;
    border-radius: 5px;
    padding: 4px 8px;
    font-weight: 600;
}

QLabel#BadgeWarn {
    background-color: #7F1D1D;
    color: #FEE2E2;
    border: 1px solid #DC2626;
    border-radius: 5px;
    padding: 4px 8px;
    font-weight: 600;
}
"""

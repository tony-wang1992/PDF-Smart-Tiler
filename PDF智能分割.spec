# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [
    ("assets/app_icon.ico", "assets"),
    ("assets/app_icon.png", "assets"),
]
binaries = []
hiddenimports = [
    "PySide6.QtPrintSupport",
    "pypdf",
    "pypdf.generic",
    "PIL.Image",
    "reportlab.lib.colors",
    "reportlab.pdfgen.canvas",
]
hiddenimports += collect_submodules("reportlab.pdfbase")

# 仅收集 pypdfium2（含 pdfium.dll）
tmp_ret = collect_all("pypdfium2")
datas += tmp_ret[0]
binaries += tmp_ret[1]
hiddenimports += tmp_ret[2]

excludes = [
    "PySide6.QtNetwork",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtSql",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.Qt3DCore",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtDBus",
    "tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "test",
    "reportlab.lib.testutils",
    "reportlab.lib.pygments2xpre",
    "reportlab.graphics",
    "reportlab.platypus",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

# 精简未使用的巨型 DLL 与冗余插件，显著减小体积并提升启动速度
_DROP_BINARY_SUBSTRINGS = (
    "opengl32sw.dll",
    "d3dcompiler_47.dll",
    "qt6quick",
    "qt6qml",
    "qt6pdf",
    "qt6opengl",
    "qt6network",
    "qt6svg",
    "qt6virtualkeyboard",
    "qt6shadertools",
    "qt6webengine",
    "qt6multimedia",
    "qdirect2d.dll",
    "qoffscreen.dll",
    "qminimal.dll",
    "qsvg.dll",
    "qsvgicon.dll",
    "qpdf.dll",
    "qwebp.dll",
    "qtiff.dll",
    "qgif.dll",
    "qicns.dll",
    "qtga.dll",
    "qwbmp.dll",
    "_avif",
)

a.binaries = [
    b for b in a.binaries
    if not any(s in b[0].lower() for s in _DROP_BINARY_SUBSTRINGS)
]

# 仅保留中英文 Qt 翻译文件（避免打包数十个无用语种）
a.datas = [
    d for d in a.datas
    if (
        "translations" not in d[0].lower()
        or "zh_cn" in d[0].lower()
        or "qtbase_en" in d[0].lower()
    )
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PDF智能分割",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app_icon.ico",
    version="version_info.txt",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PDF智能分割",
)

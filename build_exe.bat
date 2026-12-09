@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ====================================================
echo   PDF智能分割 v1.0.0 - 快速启动版一键打包
echo ====================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并勾选 "Add Python to PATH"。
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 正在创建打包虚拟环境...
    python -m venv .venv
)

echo [2/3] 正在检查依赖与 PyInstaller...
.venv\Scripts\pip.exe install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
if errorlevel 1 (
    .venv\Scripts\pip.exe install -r requirements.txt
)

echo [3/3] 正在打包极速启动版 EXE（绿色目录模式，秒开免解压）...
.venv\Scripts\pyinstaller.exe --noconfirm --clean "PDF智能分割.spec"

if errorlevel 1 (
    echo [错误] 打包失败，请检查上方错误日志。
    pause
    exit /b 1
)

echo.
echo ====================================================
echo   打包成功！
echo   EXE 位置：%~dp0dist\PDF智能分割\PDF智能分割.exe
echo ====================================================
explorer "%~dp0dist\PDF智能分割"
pause
endlocal

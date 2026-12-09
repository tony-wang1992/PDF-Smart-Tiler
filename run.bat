@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ================================================
echo   PDF 大图 1:1 分割打印助手 - 快速启动
echo ================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10 或更高版本：
    echo        https://www.python.org/downloads/
    echo        安装时请务必勾选 "Add Python to PATH"
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] 首次运行，正在创建独立虚拟环境...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
    echo [2/2] 正在安装依赖库...
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\pip.exe install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn
    if errorlevel 1 (
        echo [提示] 清华源失败，尝试官方源安装...
        .venv\Scripts\pip.exe install -r requirements.txt
    )
)

echo 正在启动程序...
start "" ".venv\Scripts\pythonw.exe" main.py
endlocal

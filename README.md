<p align="center">
  <img src="assets/app_icon.png" width="128" height="128" alt="PDF智能分割图标" />
</p>

<h1 align="center">PDF智能分割 (PDF Smart Tiler)</h1>

<p align="center">
  <strong>专为 A0 / A1 / A2 及超长非标大幅面 PDF 图纸打造的 1:1 纯矢量分割与平铺拼接打印工具</strong>
</p>

<p align="center">
  <a href="https://github.com/tony-wang1992/PDF-Smart-Tiler/releases/latest">
    <img src="https://img.shields.io/badge/Release-v1.0.0-2563EB?style=for-the-badge&logo=github" alt="Release v1.0.0" />
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20(x64)-0EA5E9?style=for-the-badge&logo=windows" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/GUI-PySide6%20(Qt6)-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6" />
  <img src="https://img.shields.io/badge/Engine-1%3A1%20Vector%20Lossless-F97316?style=for-the-badge" alt="1:1 Vector Lossless" />
</p>

<p align="center">
  <a href="#-界面预览">界面预览</a> •
  <a href="#-核心特性">核心特性</a> •
  <a href="#-快速下载与使用">下载成品</a> •
  <a href="#-快捷键与交互操作">快捷键</a> •
  <a href="#-11-精度校准与拼接指南">校准与拼接</a> •
  <a href="#-源码运行与打包">源码构建</a> •
  <a href="#-常见问题-faq">常见问题</a>
</p>

---

## ✨ 项目简介

日常在打印 **建筑平面图、机械 CAD 工程图、服装打版纸样、PCB 1:1 装配图、大型海报** 等大幅面 PDF 文件时，家用或办公常用的 A4 / A3 打印机往往只能强制「缩放适应纸张」，导致尺寸失真或线条模糊。

**PDF智能分割** 基于纯矢量内容流裁剪与仿射变换技术，能够将任意超大 PDF 按 **严格 1:1 物理毫米尺寸** 无损拆分为多张 A4 / A3 等标准纸张，并自动生成 **四角十字对位靶标、裁剪虚线框、重叠粘贴区、拼接总览索引图与 100mm 校验标尺**，打印后即可实现亚毫米级精准平铺拼接。

---

## 🖼️ 界面预览

### 1. 浅色主题 · 1:1 智能网格可视化排版
> 自动识别 `A1 (841.0 × 594.0 mm)` 图纸并智能匹配最优纸张方向，实时预览 `5 列 × 3 行` 切片网格，鼠标左键拖动即可微调网格位置，轻松避开关键尺寸标注或图形中心。

<p align="center">
  <img src="docs/screenshots/main_light.png" alt="浅色主题 - 1:1 智能网格模式" width="96%" />
</p>

### 2. 深色主题 · 自由拖动分割线 & 轻点跳过空白页
> 支持一键切换深色护眼主题；在 **自由分割线模式** 下可直接拖动橙色分割线自定义切分位置（超出单张纸可打印区域自动标红预警），轻点任意切片即可单独跳过打印（如图中 `R1-C1 已跳过`），大幅节省纸张。

<p align="center">
  <img src="docs/screenshots/main_dark_custom.png" alt="深色主题 - 自由分割线与跳过空白页" width="96%" />
</p>

### 3. 导出成品效果 · 拼接总览索引页 + 1:1 矢量切片页
> 左侧为自动生成的 **Assembly Map 拼接总览索引图**，一目了然掌握每张纸的排布坐标；右侧为 **纯矢量 1:1 切片页**，包含页眉相邻页索引 (`[R:R1-C2 B:R2-C1]`)、四角十字对位靶标、裁剪虚线框以及底部 **`100mm 1:1 Check` 实测校验标尺**。

<p align="center">
  <img src="docs/screenshots/exported_preview.png" alt="导出成品预览 - 拼接总览与 1:1 切片标记" width="96%" />
</p>

---

## 🚀 核心特性

| 维度 | 特性说明 |
| :--- | :--- |
| **📐 严格 1:1 矢量无损分割** | 底层基于 `pypdf` 矢量内容流硬裁剪 (`re W n`) 与仿射矩阵变换，**绝不转位图**，工程图纸细线、矢量文字放大 1000% 依然锐利清晰；精确遵循 `1 mm = 72 / 25.4 pt` 物理换算。 |
| **📏 打印机 1:1 物理微调校准** | 针对激光打印机热定影导致的纸张热缩（常见 0.5%~1.5% 误差），首页底部自动附带 **100.0 mm 校验标尺**；用钢尺实测后填入 X/Y 轴实测毫米数，自动计算补偿系数实现真 1:1 精度。 |
| **🖱️ 极简可视化交互画布** | 支持 **1:1 智能网格**（整体拖动偏移、居中/左上对齐）与 **自由分割线**（拖拽橙色分割线、右键随时增删、超幅面实时标红预警）双模式无缝切换。 |
| **📄 智能跳过空白切片** | 基于 `pypdfium2` 渲染采样一键「自动跳过空白页」，也支持在画布上轻点任意切片手动启用/禁用，避免浪费墨粉与纸张。 |
| **🎯 专业平铺拼接辅助层** | 基于 `reportlab` 生成独立矢量标记层：四角 **十字对位校准靶标**、**裁剪虚线框与重叠拼接中线**（重叠区宽度可自由设置，默认 `10 mm`，设为 `0 mm` 即无缝贴合）、**重叠区淡色阴影**、**页眉坐标与上下左右相邻页索引**、**首页拼接总览图**。 |
| **🖨️ 导出矢量 PDF / 直接打印** | 支持一键导出标准多页矢量 PDF（`Ctrl+S`），或直接调用 Windows 打印对话框以 **300 DPI + FullPage 无缩放模式** 强制 1:1 输出（`Ctrl+P`）。 |
| **⚡ 极速启动与轻量体验** | 采用绿色免解压目录架构 + 重型库（`pypdf` / `pypdfium2` / `reportlab` / `PIL` / `QtPrintSupport`）按需懒加载 + 冗余 DLL 精简，**热启动约 0.6 秒秒开**；支持窗口任意位置拖曳导入 PDF 及直接将 PDF 拖到 `.exe` 图标上启动。 |

---

## 📦 快速下载与使用

### 方式一：直接下载免安装成品（推荐）

1. 前往 **[Releases v1.0.0](https://github.com/tony-wang1992/PDF-Smart-Tiler/releases/tag/v1.0.0)** 页面下载 **`PDF智能分割_v1.0.0_Windows_x64.zip`**（约 32 MB）。
2. 将压缩包解压到任意本地目录（例如 `D:\Tools\PDF智能分割`），**请保持目录内的 `_internal` 文件夹与 `PDF智能分割.exe` 同级**。
3. 双击 **`PDF智能分割.exe`** 即可秒开使用（无需安装 Python 或任何运行库）；也可右键发送快捷方式到桌面。

### 方式二：从源码直接运行

见下方 [源码运行与打包](#-源码运行与打包) 章节。

---

## 📋 支持纸张与规格参数

| 纸张类型 | 标准物理尺寸 (mm) | 默认页边距 | 重叠粘贴区 | 典型适用场景 |
| :--- | :---: | :---: | :---: | :--- |
| **A4**（默认） | `210 × 297` | `10 ~ 20 mm` 可调 | `0 ~ 30 mm` 可调 | 普通家用 / 办公激光与喷墨打印机 |
| **A3** | `297 × 420` | `10 ~ 20 mm` 可调 | `0 ~ 30 mm` 可调 | 图文店 / 工程部宽幅打印机（大幅减少拼接缝） |
| **A5** | `148 × 210` | 可自定义 | 可自定义 | 小幅面便携打印与局部样张 |
| **B4 / Letter** | `250 × 353` / `215.9 × 279.4` | 可自定义 | 可自定义 | 日标 / 美标打印机纸张 |
| **自定义纸张** | 任意宽 × 高 (mm) | 可自定义 | 可自定义 | 非标特种纸、卷筒纸裁切输出 |

> **自动最优方向**：开启后程序会自动对比纵向与横向排版所需的总页数与有效面积，优先为您选择最省纸的摆放方向。

---

## ⌨️ 快捷键与交互操作

| 操作 / 快捷键 | 功能说明 |
| :--- | :--- |
| **拖放 PDF 到窗口 / EXE 图标** | 立即打开并自动识别幅面尺寸与多页信息 |
| `Ctrl + O` | 打开本地 PDF 文件 |
| `Ctrl + S` | 导出 1:1 纯矢量分割 PDF |
| `Ctrl + P` | 调起 Windows 打印机执行 1:1 直接打印 |
| `Ctrl + Z` / `Ctrl + Y` | 撤销 / 重做（网格偏移、分割线调整、切片启用状态） |
| **鼠标滚轮** | 以鼠标光标位置为中心平滑缩放图纸视图 |
| **鼠标中键 / `空格 + 左键` 拖动** | 平移浏览大幅面图纸画布 |
| **画布左键拖动** | 智能网格模式下微调网格位置；自由模式下拖动橙色分割线 |
| **画布轻点切片** | 快速切换该切片的「打印 / 跳过」状态 |
| **画布右键菜单** | 自由分割线模式下，在光标处快速添加或删除垂直/水平分割线 |

---

## 📐 1:1 精度校准与拼接指南

想要获得与原图纸误差 `< 0.3 mm` 的高精度实体拼图，推荐按以下 4 步操作：

1. **正确打印设置**：
   - 若使用本软件「直接打印 (`Ctrl+P`)」，程序已自动强制 `FullPage` 100% 无缩放输出。
   - 若使用「导出矢量 PDF (`Ctrl+S`)」并在 Adobe Acrobat / Chrome / Edge 中打印，请在打印弹窗中务必选择 **「实际大小 (100%)」**，**切勿勾选「适应页面 / 缩小过大页面」**。
2. **首次打印机实测校准（仅需一次，自动保存配置）**：
   - 打印第一张切片，用钢尺精确测量页面底部的 **`100mm 1:1 Check`** 标尺实际长度（例如实测为 `99.4 mm`）。
   - 点击左侧面板的 **「打印机 1:1 物理微调校准...」**，输入实测长度 `99.40 mm`，软件会自动换算补偿比例并持久化保存。
3. **裁剪对齐边**：
   - 沿着相邻两张纸中**其中一张**的裁剪虚线（或重叠中线）裁齐边缘。
4. **十字靶标叠合粘贴**：
   - 将裁好的边缘覆盖到相邻页的重叠区上，使两张纸的 **四角十字校准靶标完全重合**，使用美纹纸或透明胶带固定即大功告成！

---

## 🛠️ 源码运行与打包

### 环境要求
- 操作系统：Windows 10 / 11 (64-bit)
- Python 版本：[Python 3.10+](https://www.python.org/downloads/)（安装时请勾选 **Add Python to PATH**）

### 本地开发运行
```bash
# 1. 克隆仓库
git clone https://github.com/tony-wang1992/PDF-Smart-Tiler.git
cd PDF-Smart-Tiler

# 2. 创建并激活虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 启动程序（或直接双击 run.bat）
python main.py
```

### 运行核心引擎自检
```bash
python tests/test_engine.py
```
自检将自动验证：PDF 尺寸与旋转解析、A4 / A3 1:1 网格计算、自由分割线越界检测以及空白切片识别。

### 一键打包极速启动版 EXE
直接双击根目录的 **`build_exe.bat`**，或执行：
```bash
.venv\Scripts\pyinstaller.exe --noconfirm --clean "PDF智能分割.spec"
```
打包完成后将在 `dist\PDF智能分割\PDF智能分割.exe` 生成绿色免安装成品（已内置图标、Windows 版本属性与冗余 DLL 精简规则）。

---

## 🗂️ 项目结构与技术栈

```text
PDF-Smart-Tiler/
├── main.py                  # 程序入口（高分屏适配、任务栏图标、拖放启动、全局异常捕获）
├── PDF智能分割.spec          # PyInstaller 极速启动精简打包配置
├── version_info.txt         # Windows EXE 版本属性元数据 (v1.0.0)
├── build_exe.bat            # Windows 一键打包脚本
├── run.bat                  # Windows 一键源码运行脚本
├── requirements.txt         # Python 依赖清单
├── assets/
│   ├── app_icon.ico         # 多分辨率 Windows 应用图标 (16~256 px)
│   └── app_icon.png         # 高清透明圆角图标
├── core/
│   ├── app_info.py          # 应用名称、版本号与 Frozen 资源路径解析
│   ├── models.py            # 纸张规格预设、切片数据模型与标准图幅识别
│   ├── tiler_engine.py      # 1:1 纯矢量裁剪引擎、标记层生成与空白页检测（按需懒加载）
│   └── config_store.py      # 用户偏好与打印机校准系数本地持久化
├── ui/
│   ├── main_window.py       # 主窗口、参数控制面板、校准弹窗、导出与 1:1 直接打印
│   ├── canvas_widget.py     # QGraphicsView 可视化交互画布（缩放/平移/网格与分割线拖拽）
│   └── theme.py             # 浅色 / 深色双主题 QSS 样式表
├── tests/
│   └── test_engine.py       # 核心分割与空白页检测单元测试
└── docs/
    └── screenshots/         # 软件界面与成品效果图
```

**核心技术栈**：`Python 3.12` · `PySide6 (Qt6)` · `pypdf` · `pypdfium2` · `reportlab` · `Pillow` · `PyInstaller`

---

## ❓ 常见问题 (FAQ)

<details>
<summary><strong>1. 为什么用其他软件打印出来总是小了一圈（例如 100mm 只有 96mm）？</strong></summary>

绝大多数 PDF 阅读器默认勾选了「适应可打印区域 / 缩放至适合纸张」。请务必在打印设置中选择 **「实际大小 (100%)」**，或直接使用本软件右上角的 **「直接打印 (100%)」** 功能。如果选择 100% 后仍有 0.5~1.5 mm 的微小偏差，则属于打印机进纸/定影热缩误差，使用本软件的 **「打印机 1:1 物理微调校准」** 即可彻底消除。
</details>

<details>
<summary><strong>2. 为什么下载的成品是文件夹压缩包，而不是单个 EXE 文件？</strong></summary>

PyInstaller 单文件模式（`--onefile`）每次双击都需要先将上百 MB 的 Qt/PDFium 动态库解压到系统临时目录并经过杀软扫描，导致启动耗时长达 5~10 秒。本软件采用 **绿色免解压目录模式（`--onedir`）+ 核心依赖懒加载**，实测热启动仅需 **0.6 秒左右**，体验更加流畅。日常使用只需将 `PDF智能分割.exe` 右键发送到桌面快捷方式即可。
</details>

<details>
<summary><strong>3. Windows 首次运行弹出「Windows 已保护你的电脑 (SmartScreen)」怎么办？</strong></summary>

这是因为开源免费软件未购买商业 EV 代码签名证书所致。点击弹窗中的 **「更多信息」→「仍要运行」** 即可正常启动；您也可以随时查看本仓库全部源码并自行通过 `build_exe.bat` 本地编译。
</details>

<details>
<summary><strong>4. 支持把 PDF 直接拖到桌面图标上打开吗？</strong></summary>

支持！直接将任意 `.pdf` 文件拖放到 `PDF智能分割.exe` 或其桌面快捷方式图标上即可自动启动并加载该图纸；程序打开后也支持将 PDF 拖放到窗口任意位置即时切换。
</details>

---

<p align="center">
  如果这个工具帮您省下了跑图文店的时间，欢迎点一个 ⭐ <strong>Star</strong> 支持一下！
</p>

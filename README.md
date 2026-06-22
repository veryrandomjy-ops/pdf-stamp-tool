# PDF 合同盖章工具

一款简单易用的桌面应用，支持在 PDF 合同上可视化插入公章图片，所见即所得。

## 功能特性

| 功能 | 说明 |
|------|------|
| **PDF 加载预览** | 打开本地 PDF，实时渲染预览，支持滚动浏览 |
| **导入公章** | 支持 PNG/JPG/BMP/TIFF，透明背景 PNG 优先 |
| **可视化拖拽** | 点击公章选中后可自由拖动位置，所见即所得 |
| **缩放调整** | 工具栏滑块调整公章大小（20%~300%），以中心缩放 |
| **多页盖章** | 切换页面，一键复制公章到多个页面 |
| **撤销/重做** | 支持多步撤销（Ctrl+Z）和重做（Ctrl+Y），最多 50 步 |
| **导出 PDF** | 公章永久嵌入 PDF，保存为新文件，原文件不变 |
| **页面缩放** | 鼠标滚轮或滑块调整预览缩放比例 |

## 使用方式

### 方式一：直接运行（需要 Python 环境）

```bash
# 安装依赖
pip install PyMuPDF Pillow

# 运行
python pdf_stamp_tool.py
```

### 方式二：双击运行（Windows，无需安装 Python）

从 [Releases](../../releases) 页面下载 `PDF盖章工具.exe`，双击即可运行，无需任何额外安装。

## 操作流程

1. 点击 **「打开 PDF」** 加载合同文件
2. 点击 **「导入公章」** 选择公章图片（推荐使用透明背景 PNG）
3. 公章自动出现在页面右下角，**拖拽调整位置**
4. 选中公章后拖动 **「公章大小」** 滑块调整尺寸
5. 点击 **「盖章到其他页」** 可复制到多个页面
6. 调整满意后点击 **「导出 PDF」** 保存盖章后的文件

## 附带测试文件

- `test_contract.pdf` — 3 页测试合同
- `test_stamp.png` — 红色圆形测试公章

## 依赖

- Python 3.8+
- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) — PDF 读写
- [Pillow](https://python-pillow.org/) — 图像处理
- tkinter — GUI（Python 标准库，无需额外安装）

## 打包为 EXE

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "PDF盖章工具" pdf_stamp_tool.py
```

生成的 EXE 位于 `dist/PDF盖章工具.exe`。

## License

MIT

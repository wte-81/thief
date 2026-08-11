# Thief Novel

一个基于 Python 和 PySide6 的轻量级 TXT 小说阅读工具。

当前分支只保留小说功能，不再包含股票、网页、视频、PDF、Electron、Vue 或 macOS Touch Bar。

## 功能

- 打开本地 TXT 小说
- UTF-8 / GB18030 编码读取
- 分页、页码显示、跳页
- 关键词搜索并跳转到对应页面
- 自动翻页
- 可自定义字体、颜色、窗口大小和位置
- 透明、无边框、窗口置顶显示
- 系统托盘菜单
- 全局快捷键：上一页、下一页、老板键、自动翻页
- 可选鼠标左键下一页、双击上一页；鼠标右键切换显示/隐藏

## 运行

建议使用 Python 3.10 或更高版本：

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

首次运行后，在托盘菜单中打开“设置”，选择 TXT 文件。

## 打包

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name ThiefNovel --icon static/icon.png app.py
```

打包结果位于 `dist/ThiefNovel` 或对应平台的可执行文件中。

全局快捷键在 Linux Wayland 环境下可能受桌面权限限制；此时仍可通过托盘菜单操作。

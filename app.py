from __future__ import annotations

import json
import os
import sys
from bisect import bisect_right
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QIcon, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QMenu,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


APP_NAME = "Thief Novel"


def app_data_dir() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    directory = root / APP_NAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


class Settings:
    defaults = {
        "current_page": 1,
        "current_position": 0,
        "page_size": 500,
        "is_gbk": False,
        "line_break": "\n",
        "current_file_path": "",
        "background_color": "rgba(0, 0, 0, 0)",
        "text_color": "#ffffff",
        "font_size": 14,
        "auto_page_seconds": 5,
        "auto_page": False,
        "show_page": True,
        "mouse_page": False,
        "moyu_text": "Hello",
        "key_next": "CmdOrCtrl+Alt+.",
        "key_previous": "CmdOrCtrl+Alt+,",
        "key_boss": "CmdOrCtrl+Alt+M",
        "key_auto": "CmdOrCtrl+Alt+P",
        "window_width": 640,
        "window_height": 64,
        "window_x": None,
        "window_y": None,
    }

    def __init__(self) -> None:
        self.path = app_data_dir() / "settings.json"
        self.values = dict(self.defaults)
        self.load()

    def load(self) -> None:
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.values.update(loaded)
        except (OSError, json.JSONDecodeError):
            self.save()

    def save(self) -> None:
        self.path.write_text(
            json.dumps(self.values, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get(self, key: str):
        return self.values.get(key, self.defaults.get(key))

    def update(self, values: dict) -> None:
        self.values.update(values)
        self.save()


class Novel:
    def __init__(self) -> None:
        self.path = ""
        self.text = ""
        self.page_size = 500
        self.page_count = 1
        self.pages: list[str] = []
        self.page_offsets: list[int] = []
        self.single_line = False

    @staticmethod
    def decode_bytes(raw: bytes) -> str:
        bom_encodings = (
            (b"\xff\xfe\x00\x00", "utf-32"),
            (b"\x00\x00\xfe\xff", "utf-32"),
            (b"\xff\xfe", "utf-16"),
            (b"\xfe\xff", "utf-16"),
            (b"\xef\xbb\xbf", "utf-8-sig"),
        )
        for bom, encoding in bom_encodings:
            if raw.startswith(bom):
                return raw.decode(encoding)

        candidates = ["utf-8"]
        zero_count = raw.count(b"\x00")
        if zero_count and zero_count >= len(raw) // 8:
            if raw[1::2].count(b"\x00") > raw[::2].count(b"\x00"):
                candidates.extend(["utf-16-le", "utf-16-be"])
            else:
                candidates.extend(["utf-16-be", "utf-16-le"])
        candidates.extend(["gb18030", "big5"])

        errors = []
        for encoding in candidates:
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError as exc:
                errors.append(f"{encoding}: {exc}")
        raise ValueError("无法识别文本编码（已尝试 UTF-8、UTF-16、UTF-32、GB18030、Big5）")

    def load(self, path: str, page_size: int, _is_gbk: bool) -> None:
        file_path = Path(path).expanduser()
        raw = file_path.read_bytes()
        text = self.decode_bytes(raw)

        self.path = str(file_path)
        self.text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.page_size = max(1, int(page_size))
        self.pages = [self.text] if self.text else [""]
        self.page_offsets = [0]
        self.page_count = 1

    def paginate(self, width: int, height: int, font: QFont, single_line: bool = False) -> None:
        """Split text at actual visual line boundaries for the current display size."""
        self.single_line = single_line
        if not self.text:
            self.pages = [""]
            self.page_offsets = [0]
            self.page_count = 1
            return

        document = QTextDocument()
        document.setDefaultFont(font)
        layout_text = self.text.replace("\n", " ") if single_line else self.text
        document.setPlainText(layout_text)
        document.setTextWidth(float(max(1, width)))
        document_layout = document.documentLayout()
        lines = []
        block = document.begin()
        while block.isValid():
            block_layout = block.layout()
            block_top = document_layout.blockBoundingRect(block).top()
            if block_layout is not None:
                for line_index in range(block_layout.lineCount()):
                    line = block_layout.lineAt(line_index)
                    start = block.position() + line.textStart()
                    if start >= len(self.text) and len(self.text) > 0:
                        continue
                    top = block_top + line.y()
                    lines.append((start, top, top + line.height()))
            block = block.next()

        if not lines:
            self.pages = [self.text]
            self.page_offsets = [0]
            self.page_count = 1
            return

        pages: list[str] = []
        offsets: list[int] = []
        first_line = 0
        while first_line < len(lines):
            page_top = lines[first_line][1]
            last_line = first_line
            while last_line + 1 < len(lines):
                next_line = lines[last_line + 1]
                if next_line[2] - page_top > max(1, height):
                    break
                last_line += 1

            start = lines[first_line][0]
            end = lines[last_line + 1][0] if last_line + 1 < len(lines) else len(self.text)
            if end <= start:
                end = min(len(self.text), start + 1)
            offsets.append(start)
            pages.append(self.text[start:end])
            first_line = last_line + 1

        self.pages = pages or [self.text]
        self.page_offsets = offsets or [0]
        self.page_count = len(self.pages)

    def page_for_position(self, position: int) -> int:
        if not self.page_offsets:
            return 1
        position = max(0, min(int(position), len(self.text)))
        return max(1, min(bisect_right(self.page_offsets, position), self.page_count))

    def page(self, number: int, show_page: bool, line_break: str) -> str:
        number = max(1, min(number, self.page_count))
        content = self.pages[number - 1] if self.pages else ""
        if self.single_line:
            content = content.replace("\n", " ")
        elif line_break != "\n":
            content = content.replace("\n", line_break)
        if show_page:
            content = f"{content}  {number}/{self.page_count}" if self.single_line else f"{content}\n\n{number}/{self.page_count}"
        return content

    def search(self, query: str) -> list[tuple[int, str]]:
        if not query:
            return []
        results = []
        start = 0
        while True:
            index = self.text.find(query, start)
            if index < 0:
                break
            page = self.page_for_position(index)
            snippet_start = max(0, index - 30)
            snippet_end = min(len(self.text), index + len(query) + 30)
            snippet = self.text[snippet_start:snippet_end].replace("\n", " ")
            results.append((page, snippet))
            start = index + max(1, len(query))
        return results


class HotkeyBridge(QObject):
    triggered = Signal(str)


class GlobalHotkeys:
    def __init__(self, bridge: HotkeyBridge) -> None:
        self.bridge = bridge
        self.listener = None

    @staticmethod
    def normalize(combo: str) -> str:
        parts = [part.strip() for part in combo.split("+") if part.strip()]
        normalized = []
        for part in parts:
            lower = part.lower()
            if lower in {"cmdorctrl", "commandorcontrol"}:
                lower = "cmd" if sys.platform == "darwin" else "ctrl"
            elif lower == "control":
                lower = "ctrl"
            elif lower == "command":
                lower = "cmd"
            if len(lower) > 1:
                lower = f"<{lower}>"
            normalized.append(lower)
        return "+".join(normalized)

    def start(self, settings: Settings) -> None:
        self.stop()
        try:
            from pynput import keyboard

            actions = {
                GlobalHotkeys.normalize(settings.get("key_next")): "next",
                GlobalHotkeys.normalize(settings.get("key_previous")): "previous",
                GlobalHotkeys.normalize(settings.get("key_boss")): "boss",
                GlobalHotkeys.normalize(settings.get("key_auto")): "auto",
            }
            hotkeys = {}
            for combo, action in actions.items():
                if combo:
                    hotkeys[combo] = lambda action=action: self.bridge.triggered.emit(action)
            self.listener = keyboard.GlobalHotKeys(hotkeys)
            self.listener.start()
        except Exception as exc:
            print(f"全局快捷键不可用: {exc}")

    def stop(self) -> None:
        if self.listener is not None:
            self.listener.stop()
            self.listener = None


class SearchDialog(QDialog):
    page_selected = Signal(int)

    def __init__(self, novel: Novel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.novel = novel
        self.setWindowTitle("搜索")
        self.resize(540, 420)

        self.query = QLineEdit()
        self.query.setPlaceholderText("输入要搜索的内容")
        self.search_button = QPushButton("搜索")
        self.results = QListWidget()
        self.search_button.clicked.connect(self.search)
        self.query.returnPressed.connect(self.search)
        self.results.itemDoubleClicked.connect(self.select_page)

        top = QHBoxLayout()
        top.addWidget(self.query)
        top.addWidget(self.search_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.results)

    def search(self) -> None:
        self.results.clear()
        for page, snippet in self.novel.search(self.query.text().strip()):
            item = QListWidgetItem(f"第 {page} 页  {snippet}")
            item.setData(Qt.ItemDataRole.UserRole, page)
            self.results.addItem(item)

    def select_page(self, item: QListWidgetItem) -> None:
        self.page_selected.emit(int(item.data(Qt.ItemDataRole.UserRole)))
        self.accept()


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("设置")
        self.resize(620, 520)

        self.file_path = QLineEdit(settings.get("current_file_path"))
        browse = QPushButton("选择")
        browse.clicked.connect(self.choose_file)
        path_row = QHBoxLayout()
        path_row.addWidget(self.file_path)
        path_row.addWidget(browse)

        self.current_page = self.spin(settings.get("current_page"), 1, 999999999)
        self.font_size = self.spin(settings.get("font_size"), 8, 100)
        self.window_width = self.spin(settings.get("window_width"), 200, 4000)
        self.window_height = self.spin(settings.get("window_height"), 40, 2000)
        self.auto_seconds = self.spin(settings.get("auto_page_seconds"), 1, 3600)
        self.line_break = QLineEdit(settings.get("line_break"))
        self.show_page = QCheckBox("显示页码")
        self.show_page.setChecked(settings.get("show_page"))
        self.mouse_page = QCheckBox("左键单击下一页、双击上一页")
        self.mouse_page.setChecked(settings.get("mouse_page"))
        self.moyu_text = QLineEdit(settings.get("moyu_text"))
        self.background = QLineEdit(settings.get("background_color"))
        self.text_color = QLineEdit(settings.get("text_color"))
        text_color_row = QHBoxLayout()
        text_color_row.addWidget(self.text_color)
        text_color_button = QPushButton("取色")
        text_color_button.clicked.connect(self.choose_text_color)
        text_color_row.addWidget(text_color_button)
        self.key_next = QLineEdit(settings.get("key_next"))
        self.key_previous = QLineEdit(settings.get("key_previous"))
        self.key_boss = QLineEdit(settings.get("key_boss"))
        self.key_auto = QLineEdit(settings.get("key_auto"))

        form = QFormLayout()
        form.addRow("路径", path_row)
        form.addRow("当前页", self.current_page)
        form.addRow("字体大小", self.font_size)
        form.addRow("显示框宽度", self.window_width)
        form.addRow("显示框高度", self.window_height)
        form.addRow("自动翻页间隔（秒）", self.auto_seconds)
        form.addRow("换行显示符号", self.line_break)
        form.addRow("显示", self.show_page)
        form.addRow("鼠标翻页", self.mouse_page)
        form.addRow("老板键显示文字", self.moyu_text)
        form.addRow("背景颜色", self.background)
        form.addRow("文字颜色", text_color_row)
        form.addRow("下一页快捷键", self.key_next)
        form.addRow("上一页快捷键", self.key_previous)
        form.addRow("老板键", self.key_boss)
        form.addRow("自动翻页", self.key_auto)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    @staticmethod
    def spin(value: int, minimum: int, maximum: int) -> QSpinBox:
        control = QSpinBox()
        control.setRange(minimum, maximum)
        control.setValue(int(value))
        return control

    def choose_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择 TXT 文件", self.file_path.text(), "TXT 文件 (*.txt);;所有文件 (*)"
        )
        if file_path:
            self.file_path.setText(file_path)

    def choose_text_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.text_color.text().strip()), self, "选择文字颜色")
        if color.isValid():
            self.text_color.setText(color.name())

    def values(self) -> dict:
        return {
            "current_file_path": self.file_path.text().strip(),
            "current_page": self.current_page.value(),
            "font_size": self.font_size.value(),
            "window_width": self.window_width.value(),
            "window_height": self.window_height.value(),
            "auto_page_seconds": self.auto_seconds.value(),
            "line_break": self.line_break.text(),
            "show_page": self.show_page.isChecked(),
            "mouse_page": self.mouse_page.isChecked(),
            "moyu_text": self.moyu_text.text(),
            "background_color": self.background.text().strip() or "rgba(0, 0, 0, 0)",
            "text_color": self.text_color.text().strip() or "#ffffff",
            "key_next": self.key_next.text().strip(),
            "key_previous": self.key_previous.text().strip(),
            "key_boss": self.key_boss.text().strip(),
            "key_auto": self.key_auto.text().strip(),
        }


class NovelWindow(QMainWindow):
    def __init__(self, settings: Settings, hotkeys: GlobalHotkeys) -> None:
        super().__init__()
        self.settings = settings
        self.hotkeys = hotkeys
        self.novel = Novel()
        self.drag_offset: QPoint | None = None
        self.drag_moved = False
        self.single_click_advanced = False
        self.resize_start: QPoint | None = None
        self.resize_geometry = None
        self.resize_edges: tuple[bool, bool, bool, bool] | None = None
        self.repaginate_timer = QTimer(self)
        self.repaginate_timer.setSingleShot(True)
        self.repaginate_timer.timeout.connect(self.repaginate)

        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(settings.get("window_width"), settings.get("window_height"))
        if settings.get("window_x") is not None and settings.get("window_y") is not None:
            self.move(settings.get("window_x"), settings.get("window_y"))

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setFrameStyle(0)
        self.text.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.text.setMouseTracking(True)
        self.text.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.text_viewport = self.text.viewport()
        self.text_viewport.setMouseTracking(True)
        self.text_viewport.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.text.installEventFilter(self)
        self.text_viewport.installEventFilter(self)
        self.setCentralWidget(self.text)
        self.apply_style()

        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.next_page)
        self.hotkeys.bridge.triggered.connect(self.handle_hotkey)
        self.setup_tray()
        self.reload_novel()

    def apply_style(self) -> None:
        self.text.setStyleSheet(
            f"QTextEdit {{ background: {self.settings.get('background_color')}; "
            f"color: {self.settings.get('text_color')}; border: 0; padding: 10px; }}"
        )
        font = QFont("Microsoft YaHei", int(self.settings.get("font_size")))
        self.text.setFont(font)

    def setup_tray(self) -> None:
        icon_path = Path(__file__).parent / "static" / "icon.png"
        self.tray = QSystemTrayIcon(QIcon(str(icon_path)), self)
        menu = self.tray_menu = self.tray.contextMenu() or self.create_menu()
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.show() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def create_menu(self):
        menu = QMenu()
        show = QAction("显示/隐藏", self)
        show.triggered.connect(self.toggle_visibility)
        menu.addAction(show)
        settings_action = QAction("设置", self)
        settings_action.triggered.connect(self.open_settings)
        menu.addAction(settings_action)
        search_action = QAction("搜索", self)
        search_action.triggered.connect(self.open_search)
        menu.addAction(search_action)
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(quit_action)
        return menu

    def reload_novel(self) -> None:
        path = self.settings.get("current_file_path")
        if not path:
            self.text.setPlainText("请打开托盘菜单中的“设置”，选择 TXT 文件。")
            return
        try:
            self.novel.load(path, self.settings.get("page_size"), self.settings.get("is_gbk"))
            self.repaginate()
        except (OSError, ValueError) as exc:
            self.text.setPlainText(f"无法打开文件：{exc}")

    def repaginate(self) -> None:
        if not self.novel.text:
            return

        font = self.text.font()
        metrics = QFontMetrics(font)
        width = max(1, self.text_viewport.width() - 20)
        if self.settings.get("show_page"):
            width = max(1, width - metrics.horizontalAdvance("  9999/9999"))
        height = max(1, metrics.lineSpacing())
        position = int(self.settings.get("current_position") or 0)
        if position <= 0 and int(self.settings.get("current_page") or 1) > 1:
            position = (int(self.settings.get("current_page")) - 1) * int(
                self.settings.get("page_size") or 500
            )

        self.novel.paginate(width, height, font, single_line=True)
        self.show_page(self.novel.page_for_position(position))

    def show_page(self, page: int) -> None:
        if not self.novel.text:
            return
        page = max(1, min(int(page), self.novel.page_count))
        self.settings.values["current_page"] = page
        self.settings.values["current_position"] = self.novel.page_offsets[page - 1]
        self.settings.save()
        self.text.setPlainText(self.novel.page(page, self.settings.get("show_page"), self.settings.get("line_break")))
        self.text.verticalScrollBar().setValue(0)

    def next_page(self) -> None:
        self.show_page(int(self.settings.get("current_page")) + 1)

    def previous_page(self) -> None:
        self.show_page(int(self.settings.get("current_page")) - 1)

    def toggle_visibility(self) -> None:
        self.setVisible(not self.isVisible())

    def toggle_auto_page(self) -> None:
        enabled = not bool(self.settings.get("auto_page"))
        self.settings.update({"auto_page": enabled})
        if enabled:
            self.auto_timer.start(int(self.settings.get("auto_page_seconds")) * 1000)
        else:
            self.auto_timer.stop()

    def handle_hotkey(self, action: str) -> None:
        if action == "next":
            self.next_page()
        elif action == "previous":
            self.previous_page()
        elif action == "boss":
            self.toggle_visibility()
        elif action == "auto":
            self.toggle_auto_page()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            requested_page = values["current_page"]
            self.settings.update(values)
            self.resize(self.settings.get("window_width"), self.settings.get("window_height"))
            self.apply_style()
            self.reload_novel()
            self.show_page(requested_page)
            self.hotkeys.start(self.settings)

    def open_search(self) -> None:
        if not self.novel.text:
            QMessageBox.information(self, "搜索", "请先选择并打开 TXT 文件。")
            return
        dialog = SearchDialog(self.novel, self)
        dialog.page_selected.connect(self.show_page)
        dialog.exec()

    def resize_edges_at(self, position: QPoint) -> tuple[bool, bool, bool, bool]:
        margin = 10
        return (
            position.x() <= margin,
            position.x() >= self.text.width() - margin,
            position.y() <= margin,
            position.y() >= self.text.height() - margin,
        )

    def update_resize_cursor(self, edges: tuple[bool, bool, bool, bool]) -> None:
        left, right, top, bottom = edges
        if (left or right) and (top or bottom):
            cursor = (
                Qt.CursorShape.SizeFDiagCursor
                if left == top or right == bottom
                else Qt.CursorShape.SizeBDiagCursor
            )
        elif left or right:
            cursor = Qt.CursorShape.SizeHorCursor
        elif top or bottom:
            cursor = Qt.CursorShape.SizeVerCursor
        else:
            cursor = Qt.CursorShape.ArrowCursor
        self.text.setCursor(cursor)
        self.text_viewport.setCursor(cursor)

    def resize_from_mouse(self, global_position: QPoint) -> None:
        if self.resize_start is None or self.resize_geometry is None or self.resize_edges is None:
            return

        left, right, top, bottom = self.resize_edges
        delta = global_position - self.resize_start
        geometry = self.resize_geometry
        minimum_width = 200
        minimum_height = 40
        x, y = geometry.x(), geometry.y()
        width, height = geometry.width(), geometry.height()

        if left:
            width = max(minimum_width, geometry.width() - delta.x())
            x = geometry.x() + geometry.width() - width
        elif right:
            width = max(minimum_width, geometry.width() + delta.x())
        if top:
            height = max(minimum_height, geometry.height() - delta.y())
            y = geometry.y() + geometry.height() - height
        elif bottom:
            height = max(minimum_height, geometry.height() + delta.y())

        self.setGeometry(x, y, width, height)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.text or watched is self.text_viewport:
            if event.type() == QEvent.Type.MouseButtonDblClick:
                if self.settings.get("mouse_page") and event.button() == Qt.MouseButton.LeftButton:
                    self.drag_offset = None
                    self.drag_moved = False
                    steps = 2 if self.single_click_advanced else 1
                    for _ in range(steps):
                        self.previous_page()
                    self.single_click_advanced = False
                    return True
            elif event.type() == QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.LeftButton:
                    edges = self.resize_edges_at(event.position().toPoint())
                    if any(edges):
                        self.resize_start = event.globalPosition().toPoint()
                        self.resize_geometry = self.geometry()
                        self.resize_edges = edges
                        return True
                if event.button() == Qt.MouseButton.LeftButton:
                    self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                    self.drag_moved = False
                    return True
                if event.button() == Qt.MouseButton.RightButton:
                    self.toggle_visibility()
                    return True
            elif event.type() == QEvent.Type.MouseMove:
                if self.resize_start is not None and event.buttons() & Qt.MouseButton.LeftButton:
                    self.resize_from_mouse(event.globalPosition().toPoint())
                    return True
                if self.drag_offset is not None:
                    self.drag_moved = True
                    self.move(event.globalPosition().toPoint() - self.drag_offset)
                    return True
                if not event.buttons():
                    self.update_resize_cursor(self.resize_edges_at(event.position().toPoint()))
            elif event.type() == QEvent.Type.MouseButtonRelease:
                if (
                    event.button() == Qt.MouseButton.LeftButton
                    and self.settings.get("mouse_page")
                    and self.drag_offset is not None
                    and not self.drag_moved
                ):
                    old_page = int(self.settings.get("current_page"))
                    self.next_page()
                    self.single_click_advanced = int(self.settings.get("current_page")) > old_page
                self.resize_start = None
                self.resize_geometry = None
                self.resize_edges = None
                self.drag_offset = None
                self.drag_moved = False
                self.text.setCursor(Qt.CursorShape.ArrowCursor)
                self.text_viewport.setCursor(Qt.CursorShape.ArrowCursor)
        return super().eventFilter(watched, event)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self.settings.update({"window_x": self.x(), "window_y": self.y()})

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.settings.update({"window_width": self.width(), "window_height": self.height()})
        if self.novel.text:
            self.repaginate_timer.start(120)


def main() -> int:
    application = QApplication(sys.argv)
    application.setApplicationName(APP_NAME)
    application.setQuitOnLastWindowClosed(False)

    settings = Settings()
    bridge = HotkeyBridge()
    hotkeys = GlobalHotkeys(bridge)
    window = NovelWindow(settings, hotkeys)
    hotkeys.start(settings)
    window.show()
    if settings.get("auto_page"):
        window.auto_timer.start(int(settings.get("auto_page_seconds")) * 1000)
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())

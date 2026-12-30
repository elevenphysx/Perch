"""Perch — a small, local Twitter video downloader."""
from __future__ import annotations

import json
import stat
import media
from desktop_gif import convert
from pathlib import Path
import sys
import threading
from datetime import datetime

from PySide6.QtCore import Qt, QFile, QSettings, QStandardPaths, QThread, QTimer, Signal, Slot, QUrl, QSize, QRectF
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget, QDialog, QCheckBox, QToolButton,
)

from engine import Engine, Cancelled, UserError, validate_proxy, friendly_error, readable_duration, readable_size

VERSION = "1.2.0-beta.1"

STYLE = """
* { font-family: 'Segoe UI'; font-size: 14px; color: #1c2220; }
QMainWindow, QWidget#Shell, QDialog { background: white; }
QWidget#Sidebar { background: #f6f7f6; border-right: 1px solid #e5e8e6; }
QLabel, QCheckBox { background: transparent; border: none; }
QLabel#Brand { font-size: 21px; font-weight: 600; }
QLabel#Heading { font-size: 24px; font-weight: 600; }
QLabel#Title { font-weight: 600; }
QLabel#Hint, QCheckBox { color: #626d67; font-size: 13px; }
QCheckBox { spacing: 10px; }
QPushButton, QToolButton { background: white; border: 1px solid #dadddb; border-radius: 5px; padding: 6px 13px; font-weight: 500; }
QPushButton:hover, QToolButton:hover { background: #f2f5f3; border-color: #a5b6ab; }
QPushButton:pressed { background: #e2eae5; }
QPushButton:disabled { color: #929a95; }
QPushButton#Thumb { padding: 0; border: none; background: #f1f4f2; font-size: 12px; }
QPushButton#Thumb:focus { border: 1px solid #24593f; }
QPushButton#Primary { background: #24593f; border-color: #24593f; color: white; padding: 7px 16px; font-weight: 600; }
QPushButton#Primary:hover { background: #184831; }
QPushButton#Primary:disabled { background: #e9edea; border-color: #e9edea; color: #78847c; }
QPushButton#Nav { text-align: left; padding: 9px 12px; background: transparent; border: 1px solid transparent; }
QPushButton#Nav:hover { background: #ebeeec; }
QPushButton#Nav:checked { background: #e3ece6; color: #1e5137; font-weight: 600; }
QPushButton#TextButton, QPushButton#Delete, QToolButton { background: transparent; border: 1px solid transparent; padding: 6px 9px; }
QPushButton#TextButton { color: #24593f; font-weight: 600; }
QPushButton#Delete { color: #ab3429; }
QPushButton#Delete:hover { background: #fcefeb; }
QPushButton#TextButton:hover, QToolButton:hover { background: #edf2ef; }
QPushButton#TextButton:disabled, QPushButton#Delete:disabled { color: #89958e; }
QPushButton:focus, QToolButton:focus, QPushButton#Nav:focus, QPushButton#TextButton:focus, QPushButton#Delete:focus { border: 1px solid #769887; }
QLineEdit { background: white; padding: 8px 11px; border: 1px solid #d5dad7; border-radius: 6px; selection-background-color: #24593f; }
QLineEdit:focus { border: 1px solid #56836b; }
QLineEdit:disabled { background: #f7f8f7; color: #7f897e; }
QComboBox { color: #24593f; font-size: 13px; background: transparent; padding: 6px 6px; border: 1px solid transparent; border-radius: 5px; }
QComboBox:hover { background: #f2f6f3; }
QComboBox:focus { border-color: #769887; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: white; selection-background-color: #e3ece6; selection-color: #1c2220; padding: 5px; }
QProgressBar { background: #e2e8e4; border: none; min-height: 3px; max-height: 3px; }
QProgressBar::chunk { background: #24593f; }
QFrame#Rule { background: #e7eae8; border: none; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 7px; margin: 0; }
QScrollBar::handle:vertical { background: #c6cdc8; min-height: 24px; border-radius: 3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QToolTip { background: #252d29; color: white; padding: 6px; border: none; }
"""


def label(text, name=None, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    if name:
        widget.setObjectName(name)
    return widget


def button(text, callback, name=None):
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if name:
        widget.setObjectName(name)
    widget.clicked.connect(callback)
    return widget


def rule():
    widget = QFrame()
    widget.setObjectName("Rule")
    widget.setFixedHeight(1)
    return widget


def app_icon():
    return QIcon(str(Path(__file__).resolve().parent / "Assets" / "Perch App Icon.ico"))


def nav_icon(kind):
    pixmap = QPixmap(20, 20)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#40594c"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    if kind == 0:
        painter.drawLine(10, 3, 10, 13)
        painter.drawLine(6, 9, 10, 13)
        painter.drawLine(14, 9, 10, 13)
        painter.drawLine(4, 17, 16, 17)
    elif kind == 1:
        painter.drawRoundedRect(3, 4, 14, 13, 2, 2)
        painter.drawLine(3, 8, 17, 8)
        painter.drawLine(8, 12, 12, 12)
    else:
        for x, y in ((5, 7), (10, 13), (15, 6)):
            painter.drawLine(x, 3, x, 17)
            painter.setBrush(QColor("#f6f7f6"))
            painter.drawEllipse(x - 2, y - 2, 4, 4)
    painter.end()
    return QIcon(pixmap)


class ElidedLabel(QLabel):
    def __init__(self, text, name="Title"):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setObjectName(name)
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        value = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, value)


class ListRow(QWidget):
    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.check.click()
        else:
            super().mouseReleaseEvent(event)


class CheckBox(QCheckBox):
    def sizeHint(self):
        return QSize(30 + self.fontMetrics().horizontalAdvance(self.text()), 32)

    def hitButton(self, point):
        return self.rect().contains(point)

    def nextCheckState(self):
        self.setChecked(self.checkState() != Qt.CheckState.Checked)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(0, (self.height() - 16) // 2)
        active = self.isChecked()
        color = "#24593f" if active else "#a5b0aa" if self.isEnabled() else "#dce2de"
        painter.setPen(QPen(QColor(color), 1.2))
        painter.setBrush(QColor(color if active else "white"))
        painter.drawRoundedRect(QRectF(1, 1, 14, 14), 3, 3)
        if active:
            painter.setPen(QPen(QColor("white"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            if self.checkState() == Qt.CheckState.PartiallyChecked:
                painter.drawLine(5, 8, 11, 8)
            else:
                painter.drawLine(4, 8, 7, 11)
                painter.drawLine(7, 11, 12, 5)
        if self.hasFocus():
            painter.setPen(QPen(QColor("#24593f"), 1, Qt.PenStyle.DotLine))
            painter.drawLine(1, 18, 15, 18)
        painter.setPen(QColor("#626d67"))
        painter.drawText(26, 13, self.text())


def update_check(box, count, total):
    state = Qt.CheckState
    box.setCheckState(state.Unchecked if not count else state.Checked if count == total else state.PartiallyChecked)
    box.setEnabled(total > 0)


def list_area(layout):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    body = QWidget()
    rows = QVBoxLayout(body)
    rows.setContentsMargins(0, 0, 4, 0)
    rows.setSpacing(0)
    rows.setAlignment(Qt.AlignmentFlag.AlignTop)
    scroll.setWidget(body)
    layout.addWidget(scroll, 1)
    return rows


def clear_rows(rows):
    while rows.count():
        widget = rows.takeAt(0).widget()
        widget.hide()
        widget.deleteLater()


def list_row(rows, title, subtitle, thumbnail=None):
    if rows.count():
        rows.addWidget(rule())
    row = ListRow()
    row.setFixedHeight(72)
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(14)
    row.check = check = CheckBox()
    check.setAccessibleName(title)
    check.setCursor(Qt.CursorShape.PointingHandCursor)
    check.setFixedSize(20, 38)
    line.addWidget(check)
    if thumbnail:
        line.addWidget(thumbnail)
    detail = QVBoxLayout()
    detail.setSpacing(3)
    detail.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    detail.addWidget(ElidedLabel(title))
    meta = ElidedLabel(subtitle, "Hint")
    detail.addWidget(meta)
    line.addLayout(detail, 1)
    rows.addWidget(row)
    return line, check, meta


def fingerprint(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Not a regular file")
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def recycle(path):
    return QFile(str(path)).moveToTrash()


class ChoiceBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#68736a"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x, y = self.width() - 17, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


class Job(QThread):
    saved = Signal(object)
    result = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progress = Signal(object)

    def __init__(self, action, preferences, payload, parent=None):
        super().__init__(parent)
        self.action, self.preferences, self.payload = action, preferences, payload
        self.cancel_event = threading.Event()

    def run(self):
        engine = Engine(self.preferences, self.cancel_event)
        try:
            if self.action == "parse":
                urls, existing = self.payload
                self.result.emit(media.parse_posts(engine, urls, self.progress.emit, existing))
            elif self.action == "zip":
                self.result.emit(media.archive(self.payload, self.preferences["folder"], engine.check_cancel))
            else:
                errors = []
                for pos, (index, video, choice, number) in enumerate(self.payload, 1):
                    engine.check_cancel()
                    self.position = f"{pos}/{len(self.payload)} · " if len(self.payload) > 1 else ""
                    self.progress.emit({"message": self.position + "Downloading…"})
                    try:
                        path = media.save(engine, video, choice, self.preferences["folder"],
                                          self.report_progress, convert, number)
                        self.saved.emit((index, path, video["info"].get("title") or "Media"))
                    except Cancelled:
                        raise
                    except Exception as exc:
                        engine.check_cancel()
                        errors.append(f"#{index + 1} · {friendly_error(exc)}")
                self.result.emit(errors)
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            if self.cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.failed.emit(friendly_error(exc))

    def report_progress(self, data):
        self.progress.emit({"position": self.position, **{key: data.get(key) for key in (
            "status", "downloaded_bytes", "total_bytes", "total_bytes_estimate", "speed", "eta", "message"
        )}})


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("Perch", "Perch")
        default = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)) / "Perch"
        self.preferences = {
            "folder": str(self.settings.value("folder", str(default))),
            "proxy": str(self.settings.value("proxy", "")),
            "cookies": str(self.settings.value("cookies", "")),
        }
        try:
            self.history = json.loads(self.settings.value("history", "[]"))
            if not isinstance(self.history, list):
                self.history = []
            self.history = [row for row in self.history if isinstance(row, dict) and all(k in row for k in ("path", "title", "date", "size"))][:30]
        except (ValueError, TypeError):
            self.history = []
        self.videos = []
        self.chosen, self.completed, self.failed_links = set(), {}, []
        self.checks, self.qualities, self.row_meta, self.thumbnails = [], [], [], []
        self.saved_checks, self.row_open = [], []
        self.unavailable = False
        self.job = None
        self.closing = False
        self.last_file = ""
        self.status_timer = QTimer(self)
        self.status_timer.setSingleShot(True)
        self.status_timer.timeout.connect(lambda: self.set_status(""))
        self.preferences_timer = QTimer(self)
        self.preferences_timer.setSingleShot(True)
        self.preferences_timer.timeout.connect(lambda: self.preferences_status.hide())
        self.setWindowTitle("Perch — Twitter Video Downloader")
        self.setWindowIcon(app_icon())
        self.resize(1000, 640)
        self.setMinimumSize(900, 600)
        shell = QWidget()
        shell.setObjectName("Shell")
        self.setCentralWidget(shell)
        outer = QHBoxLayout(shell)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.build_sidebar())
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)
        self.pages.addWidget(self.build_download_page())
        self.pages.addWidget(self.build_saved_page())
        self.pages.addWidget(self.build_preferences_page())
        self.navigate(0)
        self.url_input.setFocus()

    def build_sidebar(self):
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(184)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 24, 12, 20)
        layout.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(11, 0, 0, 0)
        brand.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(app_icon().pixmap(28, 28))
        brand.addWidget(mark)
        brand.addWidget(label("Perch", "Brand"))
        brand.addStretch()
        layout.addLayout(brand)
        layout.addSpacing(20)
        self.nav_buttons = []
        for index, text in enumerate(("Download", "Saved", "Preferences")):
            if index == 2:
                layout.addStretch()
            nav = button(text, lambda checked=False, i=index: self.navigate(i), "Nav")
            nav.setIcon(nav_icon(index))
            nav.setIconSize(QSize(20, 20))
            nav.setCheckable(True)
            self.nav_buttons.append(nav)
            layout.addWidget(nav)
        return sidebar

    def page(self, title):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 22, 32, 18)
        layout.setSpacing(12)
        layout.addWidget(label(title, "Heading"))
        layout.addSpacing(4)
        return page, layout

    def build_download_page(self):
        page, layout = self.page("Download")
        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setObjectName("PostLink")
        self.url_input.setAccessibleName("X or Twitter post link")
        self.url_input.setPlaceholderText("Paste post links")
        self.url_input.setClearButtonEnabled(True)
        self.url_input.returnPressed.connect(self.parse)
        self.url_input.textEdited.connect(self.invalidate_result)
        self.parse_button = button("Find media", self.parse, "TextButton")
        self.parse_button.setFixedHeight(38)
        self.url_input.setFixedHeight(38)
        input_row.addWidget(self.url_input, 1)
        self.paste_button = button("Paste", self.paste, "TextButton")
        input_row.addWidget(self.paste_button)
        input_row.addWidget(self.parse_button)
        layout.addLayout(input_row)
        state = QHBoxLayout()
        self.status = label("", "Hint", True)
        self.status.hide()
        state.addWidget(self.status, 1)
        self.cancel_button = button("Cancel", self.cancel, "TextButton")
        self.cancel_button.hide()
        state.addWidget(self.cancel_button)
        layout.addLayout(state)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)
        self.content = QStackedWidget()
        self.content.addWidget(QWidget())
        self.content.addWidget(self.build_result())
        layout.addWidget(self.content, 1)
        layout.addWidget(rule())
        folder_row = QHBoxLayout()
        self.folder_hint = ElidedLabel("", "Hint")
        self.update_folder_hint()
        folder_row.addWidget(self.folder_hint, 1)
        folder_row.addWidget(button("Change folder", lambda: self.navigate(2), "TextButton"))
        self.zip_button = button("Save ZIP", self.make_zip, "TextButton")
        self.open_file_button = button("Open file", self.open_last_file, "TextButton")
        self.open_folder_button = button("Open folder", self.open_last_folder, "TextButton")
        self.download_button = button("Download", self.download, "Primary")
        for action in (self.zip_button, self.open_file_button, self.open_folder_button, self.download_button):
            action.hide()
            folder_row.addWidget(action)
        layout.addLayout(folder_row)
        return page

    def build_result(self):
        result = QWidget()
        layout = QVBoxLayout(result)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        head = QHBoxLayout()
        self.select_all = CheckBox("Select all")
        self.select_all.setFixedHeight(38)
        self.select_all.clicked.connect(self.select_downloads)
        head.addWidget(self.select_all)
        head.addStretch()
        column = label("Format", "Hint")
        column.setFixedWidth(186)
        head.addWidget(column)
        layout.addLayout(head)
        layout.addWidget(rule())
        self.media_rows = list_area(layout)
        return result

    def build_saved_page(self):
        page, layout = self.page("Saved")
        head = QHBoxLayout()
        self.saved_all = CheckBox("Select all")
        self.saved_all.setFixedHeight(34)
        self.saved_all.clicked.connect(self.select_saved)
        head.addWidget(self.saved_all)
        self.saved_count = label("", "Hint")
        head.addStretch()
        head.addWidget(self.saved_count)
        layout.addLayout(head)
        layout.addWidget(rule())
        self.history_layout = list_area(layout)
        layout.addWidget(rule())
        actions = QHBoxLayout()
        self.saved_folder = ElidedLabel("", "Hint")
        actions.addWidget(self.saved_folder, 1)
        self.saved_open = button("Open file", self.open_saved, "TextButton")
        self.saved_location = button("Open folder", self.open_saved_folder, "TextButton")
        self.saved_delete = button("Delete", self.delete_saved, "Delete")
        for action in (self.saved_open, self.saved_location, self.saved_delete):
            actions.addWidget(action)
        layout.addLayout(actions)
        self.render_history()
        return page

    def build_preferences_page(self):
        page, layout = self.page("Preferences")
        layout.addWidget(label("Download folder", "Title"))
        row = QHBoxLayout()
        self.folder_input = QLineEdit(self.preferences["folder"])
        self.folder_input.setReadOnly(True)
        row.addWidget(self.folder_input, 1)
        row.addWidget(button("Browse…", self.choose_folder))
        layout.addLayout(row)
        layout.addSpacing(6)
        layout.addWidget(rule())
        self.connection = QToolButton()
        self.connection.setText(" Connection")
        self.connection.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.connection.setArrowType(Qt.ArrowType.RightArrow)
        self.connection.setCheckable(True)
        self.connection.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.connection, 0, Qt.AlignmentFlag.AlignLeft)
        options = QWidget()
        fields = QVBoxLayout(options)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(10)
        fields.addWidget(label("Proxy", "Title"))
        self.proxy_input = QLineEdit(self.preferences["proxy"])
        self.proxy_input.setPlaceholderText("System default")
        self.proxy_input.setToolTip("Optional HTTP or SOCKS5 proxy")
        fields.addWidget(self.proxy_input)
        fields.addSpacing(6)
        fields.addWidget(label("Cookies", "Title"))
        row = QHBoxLayout()
        self.cookie_input = QLineEdit(self.preferences["cookies"])
        self.cookie_input.setReadOnly(True)
        self.cookie_input.setPlaceholderText("None")
        self.cookie_input.setToolTip("Optional Netscape cookies.txt file")
        row.addWidget(self.cookie_input, 1)
        row.addWidget(button("Choose…", self.choose_cookies))
        row.addWidget(button("Clear", self.cookie_input.clear, "TextButton"))
        fields.addLayout(row)
        layout.addWidget(options)
        options.hide()
        self.connection.toggled.connect(options.setVisible)
        self.connection.toggled.connect(lambda on: self.connection.setArrowType(
            Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
        layout.addSpacing(6)
        save_row = QHBoxLayout()
        self.save_preferences_button = button("Save", self.save_preferences, "Primary")
        save_row.addWidget(self.save_preferences_button)
        save_row.addStretch()
        layout.addLayout(save_row)
        self.preferences_status = label("", "Hint", True)
        self.preferences_status.hide()
        layout.addWidget(self.preferences_status)
        layout.addStretch()
        layout.addWidget(rule())
        layout.addWidget(label(f"Perch {VERSION}", "Hint"))
        return page

    def navigate(self, index):
        if hasattr(self, "pages"):
            self.pages.setCurrentIndex(index)
            if index == 1:
                self.render_history()
        for i, nav in enumerate(self.nav_buttons):
            nav.setChecked(i == index)

    def update_folder_hint(self):
        folder = self.preferences["folder"]
        self.folder_hint.setText(folder)
        self.folder_hint.setToolTip(folder)

    def set_status(self, text, error=False, timeout=0):
        self.status_timer.stop()
        self.status.setText(text)
        self.status.setVisible(bool(text))
        self.status.setAccessibleName(text)
        self.status.setStyleSheet("color: #a53e32;" if error else "color: #526b50;")
        if text and timeout:
            self.status_timer.start(timeout)

    def paste(self):
        self.url_input.setText(QApplication.clipboard().text().strip())
        self.invalidate_result()
        self.url_input.setFocus()

    def invalidate_result(self):
        self.last_file = ""
        self.completed.clear()
        self.chosen.clear()
        self.failed_links = []
        self.parse_button.setText("Find media")
        self.videos = []
        self.content.setCurrentIndex(0)
        self.render_media()
        self.set_status("")

    def parse(self):
        if self.job is not None:
            return
        try:
            url = self.failed_links or media.links(self.url_input.text())
        except UserError as exc:
            self.set_status(str(exc), True)
            self.url_input.setFocus()
            return
        if not self.failed_links:
            self.invalidate_result()
        self.set_status("Finding media…")
        self.start_job("parse", (url, tuple(self.videos)))

    def render_media(self):
        clear_rows(self.media_rows)
        self.checks.clear()
        self.qualities.clear()
        self.row_meta.clear()
        self.thumbnails.clear()
        for i, video in enumerate(self.videos):
            info = video["info"]
            title = " ".join((info.get("title") or "Media").split())
            thumb = button("", lambda checked=False, n=i: self.preview_media(n), "Thumb")
            thumb.setFixedSize(76, 48)
            thumb.setAccessibleName("Preview " + title)
            image = QPixmap()
            if image.loadFromData(video.get("thumbnail", b"")):
                scaled = image.scaled(76, 48, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                      Qt.TransformationMode.SmoothTransformation)
                thumb.setIcon(QIcon(scaled.copy((scaled.width()-76)//2, (scaled.height()-48)//2, 76, 48)))
                thumb.setIconSize(QSize(76, 48))
            else:
                thumb.setText("Preview")
                thumb.setEnabled(i in self.completed)
            self.thumbnails.append(thumb)
            line, check, meta = list_row(self.media_rows, title, "", thumb)
            check.clicked.connect(lambda checked, n=i: self.toggle_download(n, checked))
            self.checks.append(check)
            self.row_meta.append(meta)
            quality = ChoiceBox()
            quality.setAccessibleName("Format for " + title)
            quality.setFixedWidth(192)
            for code, name in media.outputs(video):
                quality.addItem(name, code)
            quality.view().setMinimumWidth(max(192, quality.sizeHint().width() + 20))
            quality.setCurrentIndex(quality.findData(video["choice"]))
            quality.currentIndexChanged.connect(lambda _, n=i: self.remember_choice(n))
            quality.setEnabled(quality.count() > 1)
            self.qualities.append(quality)
            line.addWidget(quality)
        self.content.setCurrentIndex(int(bool(self.videos)))
        self.refresh_actions()

    def preview_media(self, index):
        if index in self.completed:
            self.open_path(self.completed[index])
            return
        video = self.videos[index]
        pixmap = QPixmap()
        if not pixmap.loadFromData(video.get("thumbnail", b"")):
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(video["info"].get("title") or "Preview")
        layout = QVBoxLayout(dialog)
        image = QLabel()
        image.setPixmap(pixmap.scaled(int(self.width() * .75), int(self.height() * .75),
                                     Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(image)
        dialog.exec()

    def remember_choice(self, index):
        choice = self.qualities[index].currentData()
        if choice != self.videos[index]["choice"]:
            self.videos[index]["choice"] = choice
            self.completed.pop(index, None)
            self.last_file = next(iter(self.completed.values()), "")
            self.chosen.add(index)
            self.refresh_actions()

    def select_downloads(self, checked):
        self.chosen = set(range(len(self.videos))).difference(self.completed) if checked else set()
        self.refresh_actions()

    def toggle_download(self, index, checked):
        if checked:
            self.chosen.add(index)
        else:
            self.chosen.discard(index)
        self.refresh_actions()

    def refresh_actions(self):
        count = len(self.chosen)
        update_check(self.select_all, count, len(self.videos) - len(self.completed))
        for i, box in enumerate(self.checks):
            info = self.videos[i]["info"]
            author = str(info.get("uploader_id") or info.get("uploader") or "Twitter").lstrip("@")
            kind = self.videos[i].get("kind", "video").replace("animated_gif", "GIF")
            length = readable_duration(info["duration"]) if info.get("duration") else (
                "GIF" if kind.lower() == "gif" else kind.capitalize())
            done = i in self.completed
            box.setChecked(i in self.chosen)
            box.setEnabled(not done)
            thumb = self.thumbnails[i]
            if thumb.icon().isNull():
                thumb.setText("Open" if done else "Preview")
                thumb.setEnabled(done)
            thumb.setToolTip("Open file" if done else "Preview")
            meta = self.row_meta[i]
            meta.setText("Saved" if done else f"@{author}  ·  {length}")
            meta.setToolTip(self.completed.get(i, meta.text()))
            meta.setStyleSheet("color: #24593f;" if done else "")
        self.download_button.setText(f"Download {count}" if count > 1 else "Download")
        self.download_button.setVisible(bool(self.videos) and not self.job and (count > 0 or not self.completed))
        self.download_button.setEnabled(bool(count) and not self.job)
        self.open_file_button.setVisible(not self.job and bool(self.last_file) and not count and
                                         (len(self.completed) == 1 or self.last_file.lower().endswith(".zip")))
        self.open_folder_button.setVisible(not self.job and bool(self.last_file) and not count)
        self.zip_button.setVisible(not self.job and len(self.completed) > 1)

    def make_zip(self):
        paths = [self.completed[i] for i in sorted(self.completed)]
        self.start_job("zip", paths)

    def download(self):
        if self.job is not None or not self.chosen:
            return
        indices = sorted(self.chosen)
        self.set_status("Downloading…")
        self.start_job("download", [(i, self.videos[i], self.videos[i]["choice"],
                                    i + 1 if len(self.videos) > 1 else 0) for i in indices])

    def start_job(self, action, payload):
        self.unavailable = False
        self.job = Job(action, dict(self.preferences), payload, self)
        self.job.saved.connect(self.record_file)
        self.job.result.connect(self.job_result)
        self.job.failed.connect(self.job_failed)
        self.job.cancelled.connect(self.job_cancelled)
        self.job.progress.connect(self.job_progress)
        self.job.finished.connect(self.job_finished)
        self.set_busy(True)
        self.progress_bar.setRange(0, 0)
        self.job.start()

    def set_busy(self, busy):
        for widget in (self.url_input, self.paste_button, self.parse_button, self.download_button,
                       self.content, self.zip_button, self.save_preferences_button, self.saved_delete):
            widget.setEnabled(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText("Cancel")
        self.progress_bar.setVisible(busy)
        if busy:
            self.refresh_actions()
        self.parse_button.setText("Finding…" if busy and self.job.action == "parse" else ("Retry links" if self.failed_links else "Find media"))

    @Slot(object)
    def job_result(self, value):
        if self.job.action == "parse":
            added, failures = value
            self.failed_links = [url for url, _ in failures if url]
            first = not self.videos
            for item in added:
                item["choice"] = media.outputs(item)[0][0]
            self.videos.extend(added)
            if first and added:
                self.chosen.add(0)
            self.render_media()
            self.set_status(f"{len(failures)} failed · {failures[0][1]}" if failures else "", bool(failures))
        elif self.job.action == "zip":
            self.record_file((-1, value, "Perch ZIP"))
            if not self.unavailable:
                self.set_status("ZIP saved", timeout=3000)
        else:
            if self.unavailable:
                value.append("A saved file is no longer available.")
            self.set_status(value[0] if value else "Saved", bool(value), 0 if value else 3000)

    @Slot(object)
    def record_file(self, result):
        index, path, title = result
        try:
            identity = fingerprint(Path(path))
        except (OSError, ValueError):
            self.unavailable = True
            self.set_status("Saved file is no longer available.", True)
            return
        self.last_file = path
        if index >= 0:
            self.completed[index] = path
            self.last_file = self.completed[min(self.completed)]
            self.chosen.discard(index)
            self.refresh_actions()
        self.history.insert(0, {"path": path, "title": title, "identity": identity,
                               "date": datetime.now().strftime("%b %d, %Y · %H:%M"), "size": identity[2]})
        self.history = self.history[:30]
        self.settings.setValue("history", json.dumps(self.history, ensure_ascii=False))
        if self.pages.currentIndex() == 1:
            self.render_history()

    @Slot(str)
    def job_failed(self, message):
        self.set_status(message, True)

    @Slot()
    def job_cancelled(self):
        self.set_status("Cancelled", timeout=3000)

    @Slot(object)
    def job_progress(self, data):
        if self.job.cancel_event.is_set():
            return
        if data.get("message"):
            self.set_status(data.get("position", "") + data["message"])
            return
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        downloaded = data.get("downloaded_bytes") or 0
        if total:
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(min(1000, int(downloaded / total * 1000)))
        text = readable_size(downloaded)
        if total:
            text += " of " + readable_size(total)
        if data.get("speed"):
            text += "  ·  " + readable_size(data["speed"]) + "/s"
        if data.get("eta") is not None:
            text += f"  ·  {int(data['eta'])}s left"
        self.set_status(data.get("position", "") + ("Saving file…" if data.get("status") == "finished" else text))

    @Slot()
    def job_finished(self):
        completed = self.job
        self.set_busy(False)
        self.job = None
        self.refresh_actions()
        completed.deleteLater()
        if self.closing:
            self.close()

    def cancel(self):
        if self.job:
            self.job.cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText("Cancelling…")
            self.set_status("Cancelling…")

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose Download Folder", self.folder_input.text())
        if folder:
            self.folder_input.setText(folder)

    def choose_cookies(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose Your X Cookies File", "", "Cookies (*.txt);;All files (*)")
        if path:
            self.cookie_input.setText(path)

    def save_preferences(self):
        self.preferences_timer.stop()
        try:
            proxy = validate_proxy(self.proxy_input.text())
            cookies = self.cookie_input.text()
            if cookies and not Path(cookies).is_file():
                raise UserError("Select an existing cookies file, or clear the field.")
            folder = self.folder_input.text().strip()
            if not folder:
                raise UserError("Choose a download folder.")
        except UserError as exc:
            self.connection.setChecked(True)
            self.preferences_status.setText(str(exc))
            self.preferences_status.show()
            return
        self.preferences = {"folder": folder, "proxy": proxy, "cookies": cookies}
        for key, value in self.preferences.items():
            self.settings.setValue(key, value)
        self.settings.sync()
        self.update_folder_hint()
        self.preferences_status.setText("Saved")
        self.preferences_status.show()
        self.preferences_timer.start(2500)

    def render_history(self):
        checked = {box.property("path") for box in self.saved_checks if box.isChecked()}
        clear_rows(self.history_layout)
        self.saved_checks.clear()
        self.row_open.clear()
        for item in self.history:
            path = Path(item["path"])
            summary = f"{item['date']}  ·  {readable_size(item['size'])}"
            if not path.is_file():
                summary += "  ·  File moved or removed"
            line, box, meta = list_row(self.history_layout, path.name, summary)
            box.setProperty("path", str(path))
            box.setChecked(str(path) in checked)
            box.clicked.connect(self.saved_actions)
            self.saved_checks.append(box)
            meta.setToolTip(str(path))
            action = button("Open", lambda checked=False, p=str(path): self.open_path(p), "TextButton")
            action.setEnabled(path.is_file())
            self.row_open.append(action)
            line.addWidget(action)
        self.saved_all.setVisible(bool(self.history))
        self.saved_actions()

    def selected_saved(self):
        return [item for item, box in zip(self.history, self.saved_checks) if box.isChecked()]

    def select_saved(self, checked):
        for box in self.saved_checks:
            box.setChecked(checked)
        self.saved_actions()

    def saved_actions(self):
        selected = self.selected_saved()
        count = len(selected)
        update_check(self.saved_all, count, len(self.history))
        self.saved_count.setText(f"{count} selected" if count else ("" if self.history else "No downloads"))
        for action in self.row_open:
            action.setVisible(not count)
        folders = {str(Path(item["path"]).parent) for item in selected}
        folder = next(iter(folders)) if len(folders) == 1 else "" if folders else self.preferences["folder"]
        self.saved_folder.setText(folder)
        self.saved_folder.setToolTip(folder)
        self.saved_open.setVisible(count == 1 and Path(selected[0]["path"]).is_file())
        self.saved_location.setVisible(bool(folder))
        self.saved_delete.setVisible(bool(count))
        self.saved_delete.setEnabled(not self.job)

    def open_saved(self):
        items = self.selected_saved()
        if len(items) == 1:
            self.open_path(items[0]["path"])

    def open_saved_folder(self):
        self.open_path(self.saved_folder.text())

    def delete_saved(self):
        selected = self.selected_saved()
        if self.job or not selected:
            return
        targets = {}
        failed = []
        for item in selected:
            path = Path(item["path"])
            try:
                if not path.is_absolute():
                    raise ValueError()
                current = fingerprint(path)
                if current[2] != item["size"] or current != item.get("identity", current):
                    raise ValueError()
                targets[path] = current
            except FileNotFoundError:
                targets[path] = None
            except (OSError, ValueError):
                failed.append(path.name)
        removed = set()
        if targets:
            prompt = QMessageBox(self)
            prompt.setWindowTitle("Delete from Saved")
            prompt.setTextFormat(Qt.TextFormat.PlainText)
            prompt.setIcon(QMessageBox.Icon.Warning)
            files = sum(value is not None for value in targets.values())
            if files:
                target = next(p.name for p, v in targets.items() if v) if files == 1 else f"{files} files"
                prompt.setText(f"Move {target} to the Recycle Bin?")
                message = "The selected entries will be removed from Saved."
                if any("identity" not in item and targets.get(Path(item["path"])) for item in selected):
                    message += " Older entries only record the path and size. Check the file paths in Details."
                prompt.setInformativeText(message)
            else:
                prompt.setText("Remove missing files from Saved?")
                prompt.setInformativeText("Only the history entries will be removed.")
            prompt.setDetailedText("\n".join(str(p) for p in targets))
            confirm = prompt.addButton("Delete" if files else "Remove", QMessageBox.ButtonRole.DestructiveRole)
            prompt.setDefaultButton(prompt.addButton(QMessageBox.StandardButton.Cancel))
            prompt.exec()
            if prompt.clickedButton() != confirm:
                return
            for path, identity in targets.items():
                try:
                    if identity is not None:
                        if fingerprint(path) != identity or not recycle(path):
                            raise ValueError()
                    removed.add(path)
                except (OSError, ValueError):
                    failed.append(path.name)
        if removed:
            self.history = [item for item in self.history if Path(item["path"]) not in removed]
            self.settings.setValue("history", json.dumps(self.history, ensure_ascii=False))
            self.settings.sync()
            for index, path in list(self.completed.items()):
                if Path(path) in removed:
                    del self.completed[index]
            if self.last_file and Path(self.last_file) in removed:
                self.last_file = next(iter(self.completed.values()), "")
            self.render_history()
            self.refresh_actions()
        if failed:
            QMessageBox.warning(self, "Could Not Delete", "Changed or inaccessible files were kept:\n" + "\n".join(failed))

    def open_path(self, path):
        if not Path(path).exists():
            QMessageBox.information(self, "File Unavailable", "This file or folder has been moved or removed.")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.information(self, "Could Not Open", "Open this location in File Explorer:\n" + path)

    def open_last_file(self):
        if self.last_file:
            self.open_path(self.last_file)

    def open_last_folder(self):
        if self.last_file:
            self.open_path(str(Path(self.last_file).parent))

    def closeEvent(self, event):
        if self.job is not None:
            self.closing = True
            self.cancel()
            self.set_status("Finishing the current request before closing…")
            event.ignore()
        else:
            self.settings.sync()
            event.accept()


def main():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Perch.VideoDownloader.1")
    app = QApplication(sys.argv)
    app.setApplicationName("Perch")
    app.setOrganizationName("Perch")
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

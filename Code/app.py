"""Perch — a small, local Twitter video downloader."""
from __future__ import annotations

import json
import media
from desktop_gif import convert
from pathlib import Path
import sys
import threading
from datetime import datetime

from PySide6.QtCore import Qt, QSettings, QStandardPaths, QThread, QTimer, Signal, Slot, QUrl, QSize, QRectF
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget, QDialog, QCheckBox,
)

from engine import Engine, Cancelled, UserError, normalize_url, validate_proxy, friendly_error, format_label, readable_duration, readable_size

VERSION = "1.1.2"
GREEN = "#245237"

STYLE = """
* { font-family: 'Segoe UI'; font-size: 14px; color: #252d29; }
QMainWindow, QWidget#Shell { background: #faf9f5; }
QWidget#Sidebar { background: #eff0e9; border-right: 1px solid #dde2d8; }
QLabel { background: transparent; border: none; }
QLabel#Brand { font-size: 29px; font-weight: 700; letter-spacing: -1px; }
QLabel#Heading { font-size: 34px; font-weight: 600; letter-spacing: -1px; }
QLabel#Section { font-size: 18px; font-weight: 600; }
QLabel#Muted { color: #68736a; }
QLabel#Eyebrow { color: #68736a; font-size: 11px; font-weight: 600; letter-spacing: 1.5px; }
QLabel#Hint { color: #758076; font-size: 12px; }
QLabel#VideoTitle { font-size: 18px; font-weight: 600; }
QPushButton { background: #ffffff; border: 1px solid #d6ded3; border-radius: 5px; padding: 10px 18px; font-weight: 600; }
QPushButton:hover { background: #eef2ea; border-color: #a5b6a4; }
QPushButton:pressed { background: #e0e8db; }
QPushButton:focus { border: 2px solid #718d6a; }
QPushButton:disabled { color: #8f998e; background: #edf0e9; border-color: #e0e5dc; }
QPushButton#Primary { color: #ffffff; background: #245237; border: 1px solid #245237; }
QPushButton#Primary:hover { background: #264a37; }
QPushButton#Primary:disabled { background: #98ac9c; border-color: #98ac9c; color: #faf9f5; }
QPushButton#Nav { text-align: left; padding: 12px 16px; background: transparent; border: 1px solid transparent; font-weight: 400; }
QPushButton#Nav:checked { background: #dfe9dd; color: #254833; font-weight: 600; }
QPushButton#Nav:hover { background: #e2e8dc; }
QPushButton#TextButton { background: transparent; border: 1px solid transparent; color: #245237; padding: 6px 8px; }
QPushButton#TextButton:hover { background: #e8eee2; }
QLineEdit { background: #ffffff; padding: 12px 14px; border: 1px solid #cbd5c7; border-radius: 5px; selection-background-color: #245237; }
QLineEdit:focus { border: 2px solid #537b54; padding: 11px 13px; }
QLineEdit:disabled { background: #f0f2ed; color: #7f897e; }
QComboBox { background: #ffffff; padding: 9px 12px; border: 1px solid #cbd5c7; border-radius: 4px; min-height: 21px; }
QComboBox:focus { border: 2px solid #537b54; }
QComboBox::drop-down { border: none; width: 30px; }
QComboBox QAbstractItemView { background: white; selection-background-color: #dfe9dd; selection-color: #252d29; padding: 5px; }
QProgressBar { background: #e2e8dc; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }
QProgressBar::chunk { background: #245237; border-radius: 2px; }
QFrame#Rule { background: #dce2d7; max-height: 1px; border: none; }
QFrame#Notice { background: #edf2e8; border: 1px solid #dce5d5; border-radius: 5px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0px; }
QScrollBar::handle:vertical { background: #bdc8b6; min-height: 24px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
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
    painter.setPen(QPen(QColor("#45603f"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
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
            painter.setBrush(QColor("#eff0e9"))
            painter.drawEllipse(x - 2, y - 2, 4, 4)
    painter.end()
    return QIcon(pixmap)


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.pixmap = QPixmap()
        self.setMinimumHeight(180)
        self.setMaximumHeight(250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_image(self, data):
        self.pixmap = QPixmap()
        if data:
            self.pixmap.loadFromData(data)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, 5, 5)
        painter.setClipPath(path)
        painter.fillRect(self.rect(), QColor("#e7ece1"))
        if not self.pixmap.isNull():
            scaled = self.pixmap.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2, scaled)
        else:
            painter.setPen(QPen(QColor("#788d72"), 2))
            painter.drawRoundedRect(QRectF(self.width() / 2 - 29, self.height() / 2 - 21, 58, 42), 4, 4)
            triangle = QPainterPath()
            triangle.moveTo(self.width() / 2 - 5, self.height() / 2 - 9)
            triangle.lineTo(self.width() / 2 + 10, self.height() / 2)
            triangle.lineTo(self.width() / 2 - 5, self.height() / 2 + 9)
            triangle.closeSubpath()
            painter.fillPath(triangle, QColor("#788d72"))


class ChoiceBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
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
        sidebar.setFixedWidth(198)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(20, 35, 20, 24)
        brand = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(app_icon().pixmap(32, 32))
        brand.addWidget(mark)
        brand.addWidget(label("Perch", "Brand"))
        brand.addStretch()
        layout.addLayout(brand)
        layout.addSpacing(32)
        self.nav_buttons = []
        for index, text in enumerate(("Download", "Saved", "Preferences")):
            nav = button(text, lambda checked=False, i=index: self.navigate(i), "Nav")
            nav.setIcon(nav_icon(index))
            nav.setIconSize(QSize(20, 20))
            nav.setCheckable(True)
            self.nav_buttons.append(nav)
            layout.addWidget(nav)
        layout.addStretch()
        return sidebar

    def page(self, title):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 36, 40, 24)
        layout.setSpacing(12)
        layout.addWidget(label(title, "Heading"))
        layout.addSpacing(12)
        return page, layout

    def build_download_page(self):
        page, layout = self.page("Download")
        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setObjectName("PostLink")
        self.url_input.setAccessibleName("X or Twitter post link")
        self.url_input.setPlaceholderText("https://x.com/username/status/…")
        self.url_input.setClearButtonEnabled(True)
        self.url_input.returnPressed.connect(self.parse)
        self.url_input.textEdited.connect(self.invalidate_result)
        self.parse_button = button("Find media  →", self.parse, "Primary")
        self.parse_button.setFixedHeight(46)
        self.url_input.setFixedHeight(46)
        input_row.addWidget(self.url_input, 1)
        self.paste_button = button("Paste", self.paste, "TextButton")
        input_row.addWidget(self.paste_button)
        input_row.addWidget(self.parse_button)
        layout.addLayout(input_row)
        self.status = label("", "Muted", True)
        self.status.setAccessibleName("Download status")
        self.status.hide()
        layout.addWidget(self.status)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)
        cancel_row = QHBoxLayout()
        cancel_row.addStretch()
        self.cancel_button = button("Cancel", self.cancel, "TextButton")
        self.cancel_button.hide()
        cancel_row.addWidget(self.cancel_button)
        layout.addLayout(cancel_row)
        self.content = QStackedWidget()
        self.content.addWidget(QWidget())
        self.content.addWidget(self.build_result())
        layout.addWidget(self.content, 1)
        layout.addWidget(rule())
        folder_row = QHBoxLayout()
        self.folder_hint = label("", "Hint")
        self.folder_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.update_folder_hint()
        folder_row.addWidget(self.folder_hint, 1)
        folder_row.addWidget(button("Change folder", lambda: self.navigate(2), "TextButton"))
        layout.addLayout(folder_row)
        return page

    def build_result(self):
        result = QWidget()
        layout = QVBoxLayout(result)
        layout.setContentsMargins(0, 16, 0, 12)
        layout.setSpacing(10)
        self.video_selector = ChoiceBox()
        self.video_selector.setAccessibleName("Video in this post")
        self.video_selector.currentIndexChanged.connect(self.select_video)
        picker = QHBoxLayout()
        picker.addWidget(self.video_selector, 1)
        self.batch = button("Select…", self.choose_batch, "TextButton")
        picker.addWidget(self.batch)
        layout.addLayout(picker)
        row = QHBoxLayout()
        row.setSpacing(22)
        self.preview = Preview()
        row.addWidget(self.preview, 1)
        detail = QVBoxLayout()
        detail.setSpacing(12)
        self.video_meta = label("", "Eyebrow", True)
        self.video_title = label("", "VideoTitle", True)
        self.video_title.setMaximumHeight(76)
        detail.addWidget(self.video_meta)
        detail.addWidget(self.video_title)
        self.author = label("", "Muted", True)
        detail.addWidget(self.author)
        detail.addStretch()
        detail.addWidget(label("FORMAT & QUALITY", "Eyebrow"))
        self.quality = ChoiceBox()
        self.quality.setAccessibleName("Format and quality")
        detail.addWidget(self.quality)
        self.quality.currentIndexChanged.connect(self.remember_choice)
        self.download_button = button("Download  ↓", self.download, "Primary")
        detail.addWidget(self.download_button)
        row.addLayout(detail, 1)
        layout.addLayout(row, 1)
        self.complete_row = QWidget()
        complete = QHBoxLayout(self.complete_row)
        complete.setContentsMargins(0, 4, 0, 0)
        self.zip_button = button("Save ZIP", self.make_zip, "TextButton")
        complete.addWidget(self.zip_button)
        complete.addStretch()
        self.open_file_button = button("Open file", self.open_last_file, "TextButton")
        self.open_folder_button = button("Open folder", self.open_last_folder, "TextButton")
        complete.addWidget(self.open_file_button)
        complete.addWidget(self.open_folder_button)
        self.complete_row.hide()
        layout.addWidget(self.complete_row)
        return result

    def build_saved_page(self):
        page, layout = self.page("Saved")
        layout.addWidget(rule())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.history_widget = QWidget()
        self.history_layout = QVBoxLayout(self.history_widget)
        self.history_layout.setContentsMargins(0, 8, 4, 0)
        self.history_layout.setSpacing(14)
        scroll.setWidget(self.history_widget)
        layout.addWidget(scroll, 1)
        self.render_history()
        return page

    def build_preferences_page(self):
        page, layout = self.page("Preferences")
        layout.addWidget(label("DOWNLOAD FOLDER", "Eyebrow"))
        row = QHBoxLayout()
        self.folder_input = QLineEdit(self.preferences["folder"])
        self.folder_input.setReadOnly(True)
        row.addWidget(self.folder_input, 1)
        row.addWidget(button("Browse…", self.choose_folder))
        layout.addLayout(row)
        layout.addSpacing(14)
        layout.addWidget(label("PROXY", "Eyebrow"))
        self.proxy_input = QLineEdit(self.preferences["proxy"])
        self.proxy_input.setPlaceholderText("System default")
        self.proxy_input.setToolTip("Optional HTTP or SOCKS5 proxy, for example http://127.0.0.1:7890")
        layout.addWidget(self.proxy_input)
        layout.addSpacing(14)
        layout.addWidget(label("COOKIES", "Eyebrow"))
        row = QHBoxLayout()
        self.cookie_input = QLineEdit(self.preferences["cookies"])
        self.cookie_input.setReadOnly(True)
        self.cookie_input.setPlaceholderText("None")
        self.cookie_input.setToolTip("Optional Netscape cookies.txt file for posts requiring sign-in")
        row.addWidget(self.cookie_input, 1)
        row.addWidget(button("Choose…", self.choose_cookies))
        row.addWidget(button("Clear", self.cookie_input.clear, "TextButton"))
        layout.addLayout(row)
        layout.addSpacing(14)
        save_row = QHBoxLayout()
        self.save_preferences_button = button("Save preferences", self.save_preferences, "Primary")
        save_row.addWidget(self.save_preferences_button)
        save_row.addStretch()
        layout.addLayout(save_row)
        self.preferences_status = label("", "Muted", True)
        self.preferences_status.hide()
        layout.addWidget(self.preferences_status)
        layout.addStretch()
        layout.addWidget(rule())
        layout.addWidget(label(f"Perch {VERSION}", "Hint"))
        return page

    def navigate(self, index):
        if hasattr(self, "pages"):
            self.pages.setCurrentIndex(index)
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
        self.parse_button.setText("Find media  →")
        self.videos = []
        self.content.setCurrentIndex(0)
        self.complete_row.hide()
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
        self.set_status("Finding videos in this post…")
        self.start_job("parse", (url, tuple(self.videos)))

    def remember_choice(self, i):
        index = self.video_selector.currentIndex()
        if 0 <= index < len(self.videos) and i >= 0:
            if self.videos[index]["choice"] != self.quality.currentData():
                self.completed.pop(index, None)
                self.last_file = ""
            self.videos[index]["choice"] = self.quality.currentData()
            self.refresh_actions()

    def choose_batch(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Select media")
        dialog.resize(500, 360)
        layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        rows = QVBoxLayout(body)
        checks = []
        for i, v in enumerate(self.videos):
            box = QCheckBox(f"{i+1} · {dict(media.outputs(v))[v['choice']]} · {v['info']['title'][:32]}")
            box.setChecked(i in self.chosen or (not self.chosen and i == self.video_selector.currentIndex()))
            checks.append(box)
            rows.addWidget(box)
        rows.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll)
        controls = QHBoxLayout()
        for name, state in (("All", True), ("None", False)):
            controls.addWidget(button(name, lambda _, state=state: [c.setChecked(state) for c in checks]))
        controls.addStretch()
        controls.addWidget(button("Apply", dialog.accept, "Primary"))
        layout.addLayout(controls)
        if dialog.exec():
            self.chosen = {i for i, box in enumerate(checks) if box.isChecked()}
            self.refresh_actions()

    def refresh_actions(self):
        if self.job:
            return
        count = len(self.chosen)
        self.download_button.setText(f"Download {count}  ↓" if count else "Download  ↓")
        self.complete_row.setVisible(bool(self.last_file) or len(self.completed) > 1)
        self.open_file_button.setVisible(bool(self.last_file))
        self.open_folder_button.setVisible(bool(self.last_file))
        self.zip_button.setVisible(len(self.completed) > 1)

    def make_zip(self):
        paths = [self.completed[i] for i in sorted(self.completed)]
        self.start_job("zip", paths)

    def download(self):
        if self.job is not None or not self.videos:
            return
        indices = sorted(self.chosen or {self.video_selector.currentIndex()})
        self.chosen = set(indices)
        for index in indices:
            self.completed.pop(index, None)
        self.last_file = ""
        self.complete_row.hide()
        self.set_status("Downloading…")
        self.start_job("download", [(i, self.videos[i], self.videos[i]["choice"],
                                    i + 1 if len(self.videos) > 1 else 0) for i in indices])

    def start_job(self, action, payload):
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
                       self.video_selector, self.quality, self.batch, self.zip_button, self.save_preferences_button):
            widget.setEnabled(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText("Cancel")
        self.progress_bar.setVisible(busy)
        self.parse_button.setText("Finding…" if busy and self.job.action == "parse" else ("Retry links" if self.failed_links else "Find media  →"))
        self.download_button.setText("Downloading…" if busy and self.job.action == "download" else "Download  ↓")

    @Slot(object)
    def job_result(self, value):
        if self.job.action == "parse":
            added, failures = value
            self.failed_links = [url for url, _ in failures if url]
            current = max(0, self.video_selector.currentIndex()) if self.videos else 0
            for item in added:
                item["choice"] = media.outputs(item)[0][0]
            self.videos.extend(added)
            self.video_selector.blockSignals(True)
            self.video_selector.clear()
            for i, video in enumerate(self.videos):
                kind = video.get("kind", "video").replace("animated_gif", "GIF")
                self.video_selector.addItem(f"{i + 1} · {kind} · {video['info']['title'][:40]}")
            self.video_selector.setCurrentIndex(current)
            self.video_selector.blockSignals(False)
            self.video_selector.setVisible(len(self.videos) > 1)
            self.batch.setVisible(len(self.videos) > 1)
            self.select_video(current)
            self.content.setCurrentIndex(1)
            self.set_status(f"{len(failures)} failed · {failures[0][1]}" if failures else "", bool(failures))
        elif self.job.action == "zip":
            self.record_file((-1, value, "Perch ZIP"))
            self.set_status("ZIP saved", timeout=3000)
        else:
            self.last_file = self.completed.get(self.video_selector.currentIndex(), "")
            self.set_status(value[0] if value else "Saved", bool(value), 0 if value else 3000)

    @Slot(object)
    def record_file(self, result):
        index, path, title = result
        self.last_file = path
        if index >= 0:
            self.completed[index] = path
            self.last_file = self.completed.get(self.video_selector.currentIndex(), "")
            self.chosen.discard(index)
        self.history.insert(0, {"path": path, "title": title,
                               "date": datetime.now().strftime("%b %d, %Y · %H:%M"),
                               "size": Path(path).stat().st_size})
        self.history = self.history[:30]
        self.settings.setValue("history", json.dumps(self.history, ensure_ascii=False))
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

    def select_video(self, index):
        if index < 0 or index >= len(self.videos):
            return
        video = self.videos[index]
        self.last_file = self.completed.get(index, "")
        info = video["info"]
        self.preview.set_image(video.get("thumbnail", b""))
        self.video_meta.setText(readable_duration(info.get('duration')) if info.get('duration') else video.get("kind", "video").replace("animated_gif", "GIF"))
        title = info.get("title") or "Twitter video"
        self.video_title.setText(title[:155] + ("…" if len(title) > 155 else ""))
        self.video_title.setToolTip(title)
        self.author.setText("@" + str(info.get("uploader_id") or info.get("uploader") or "Twitter").lstrip("@"))
        self.quality.blockSignals(True)
        self.quality.clear()
        for code, name in media.outputs(video):
            self.quality.addItem(name, code)
        self.quality.setCurrentIndex(self.quality.findData(video["choice"]))
        self.quality.blockSignals(False)
        self.refresh_actions()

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
        while self.history_layout.count():
            item = self.history_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.history:
            self.history_layout.addWidget(label("No downloads", "Muted"))
        for item in self.history:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 8, 0, 8)
            text = QVBoxLayout()
            title = item["title"]
            title_label = label(title[:100] + ("…" if len(title) > 100 else ""), wrap=True)
            title_label.setToolTip(item["path"])
            text.addWidget(title_label)
            exists = Path(item["path"]).is_file()
            text.addWidget(label(f"{item['date']}  ·  {readable_size(item['size'])}" + ("  ·  File moved or removed" if not exists else ""), "Hint", True))
            layout.addLayout(text, 1)
            open_button = button("Open", lambda checked=False, p=item["path"]: self.open_path(p), "TextButton")
            open_button.setEnabled(exists)
            layout.addWidget(open_button)
            folder_button = button("Folder", lambda checked=False, p=item["path"]: self.open_path(str(Path(p).parent)), "TextButton")
            layout.addWidget(folder_button)
            self.history_layout.addWidget(row)
            self.history_layout.addWidget(rule())
        self.history_layout.addStretch()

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

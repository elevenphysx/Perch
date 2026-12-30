"""Run the shipping Qt window against synthetic posts and real HTTP media."""
import os
from copy import deepcopy
import zipfile
import sys
import time
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from app import MainWindow, STYLE
from test_media import MediaTests, FIXTURES
from engine import Engine
import media

app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
app.setFont(QFont("Segoe UI", 10))
captures = tempfile.TemporaryDirectory(prefix="Perch UI checks ")
out = Path(captures.name)
MediaTests.setUpClass()
case = MediaTests('test_mixed_batch')
case.setUp()
settings = QSettings(str(Path(case.folder) / 'Settings.ini'), QSettings.IniFormat)
settings.setValue("folder", case.folder)
window = MainWindow(settings)
window.folder_hint.setText("Downloads\\Perch")
window.show()
QTest.qWait(200)

def capture(name):
    app.processEvents()
    assert window.grab().save(str(out / f"Windows {name}.png"))

def wait():
    deadline = time.monotonic() + 30
    while window.job and time.monotonic() < deadline:
        QTest.qWait(30)
    assert window.job is None, window.status.text()
    QTest.qWait(80)

def check_all():
    dialog = app.activeModalWidget()
    for box in dialog.findChildren(QCheckBox):
        box.setChecked(True)
    dialog.grab().save(str(out / "Windows Picker.png"))
    dialog.accept()

variable = deepcopy(case.items[0])
variable["info"].update(id="14", duration=4.55)
fmt = variable["formats"][0]
fmt.update(url=fmt["url"].replace("Motion.mp4", "Variable.mp4"), width=256, height=256)
with patch.object(Engine, 'parse', side_effect=[case.items[:2],case.items[2:]+[variable]]), \
     patch.object(Engine, 'thumbnail', return_value=(FIXTURES/'Still.png').read_bytes()):
    window.url_input.setText("https://x.com/Perch/status/100\nhttps://x.com/Perch/status/101")
    window.parse_button.click()
    wait()
    assert len(window.videos)==5, window.status.text()
    QTimer.singleShot(100, check_all)
    window.batch.click()
    assert len(window.chosen)==5
    capture("Batch")
    fmt = case.items[1]["formats"][0]
    original = fmt["url"]
    fmt["url"] = original.replace("Motion.mp4","Still.png")
    window.download_button.click()
    wait()
    assert window.chosen == {1}, (window.status.text(),window.chosen)
    old = dict(window.completed)
    fmt["url"] = original
    window.download_button.click()
    wait()
    assert len(window.completed)==5 and not window.chosen
    assert all(window.completed[k]==v for k,v in old.items())
    assert len(window.history)==5
    ordered = [Path(window.completed[i]) for i in range(5)]
    assert len(set(ordered)) == 5
    assert not list(Path(case.folder).glob("*.zip"))
    assert media.inspect_gif(ordered[0]) == (18,120,0)
    assert media.inspect_gif(ordered[4]) == (68,455,0)
    for index, expected in enumerate(["Motion.mp4","Still.png","Original.gif"],1):
        assert ordered[index].read_bytes() == (FIXTURES/expected).read_bytes()
    window.video_selector.setCurrentIndex(4)
    assert window.last_file == str(ordered[4])
    window.video_selector.setCurrentIndex(0)
    assert window.last_file == str(ordered[0])
    capture("Saved")
    window.zip_button.click()
    wait()
    assert window.last_file.endswith(".zip")
    with zipfile.ZipFile(window.last_file) as z:
        assert z.namelist() == [p.name for p in ordered]
        assert all(z.read(p.name) == p.read_bytes() for p in ordered)
    assert len(MainWindow(settings).history)==6
    print("Qt window, five individual files, failed-only retry, selected file, optional ordered ZIP and history passed.")
    from PySide6.QtGui import QMovie
    movie = QMovie(window.completed[0])
    movie.start()
    QTest.qWait(280)
    assert movie.currentFrameNumber() > 0
    print('Qt playback frame', movie.currentFrameNumber(), 'GIF:', media.inspect_gif(window.completed[0]))
    movie.stop()
    del movie
    window.close()

case.doCleanups()
MediaTests.tearDownClass()
captures.cleanup()

from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app as perch
from engine import Cancelled, UserError


class FakeEngine:
    """Keep UI tests deterministic while engine tests use an actual HTTP server."""
    def __init__(self, preferences, cancel):
        self.cancel = cancel

    def check_cancel(self):
        if self.cancel.is_set():
            raise Cancelled()

    def parse(self, url):
        time.sleep(0.08)
        self.check_cancel()
        return [{"info": {"id": str(i), "title": f"Test video {i}", "uploader_id": "Test", "duration": 5},
                 "formats": [{"format_id": "mp4", "width": 640, "height": 360}]} for i in range(2)]

    def thumbnail(self, info):
        return b""

    def download(self, video, format_id, folder, progress):
        time.sleep(0.08)
        self.check_cancel()
        file = Path(folder) / "Saved.mp4"
        file.write_bytes(b"UI test")
        return str(file)


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(perch.STYLE)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="Perch UI Tests ")
        self.settings = QSettings(str(Path(self.temp.name) / "Settings.ini"), QSettings.Format.IniFormat)
        self.settings.setValue("folder", self.temp.name)
        self.window = perch.MainWindow(self.settings)
        self.window.show()
        self.patcher = patch.object(perch, "Engine", FakeEngine)
        self.patcher.start()
        self.app.processEvents()

    def tearDown(self):
        self.wait_job()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.patcher.stop()
        self.settings.sync()
        self.temp.cleanup()

    def wait_job(self):
        deadline = time.monotonic() + 5
        while self.window.job is not None and time.monotonic() < deadline:
            QTest.qWait(20)
        self.assertIsNone(self.window.job)

    def parse(self):
        self.window.url_input.setText("https://x.com/test/status/123")
        QTest.mouseClick(self.window.parse_button, Qt.MouseButton.LeftButton)
        self.wait_job()

    def test_invalid_link_stays_editable(self):
        self.window.url_input.setText("https://example.com")
        QTest.mouseClick(self.window.parse_button, Qt.MouseButton.LeftButton)
        self.assertIsNone(self.window.job)
        self.assertIn("Paste a post link", self.window.status.text())
        self.assertTrue(self.window.url_input.isEnabled())

    def test_parse_select_download_and_persist_history(self):
        self.parse()
        self.assertEqual(self.window.content.currentIndex(), 1)
        self.assertEqual(self.window.video_selector.count(), 2)
        self.window.video_selector.setCurrentIndex(1)
        self.assertIn("Test video 1", self.window.video_title.text())
        QTest.mouseClick(self.window.download_button, Qt.MouseButton.LeftButton)
        self.assertFalse(self.window.parse_button.isEnabled())
        self.wait_job()
        self.assertTrue(Path(self.window.last_file).exists())
        self.assertEqual(len(self.window.history), 1)
        self.assertIn("Test video 1", self.settings.value("history"))
        self.assertFalse(self.window.complete_row.isHidden())

    def test_cancel_then_retry(self):
        self.window.url_input.setText("https://x.com/test/status/123")
        self.window.parse()
        self.window.cancel()
        self.wait_job()
        self.assertIn("Cancelled", self.window.status.text())
        self.assertTrue(self.window.parse_button.isEnabled())
        self.parse()
        self.assertEqual(len(self.window.videos), 2)

    def test_retry_preserves_existing_item_and_quality_change_detaches_result(self):
        window = self.window
        window.url_input.setText("x.com/a/status/1 x.com/b/status/2")
        parse = FakeEngine.parse
        def partial(engine, url):
            if url.endswith("/2"):
                raise UserError("Temporarily unavailable")
            return parse(engine, url)
        with patch.object(FakeEngine, "parse", partial):
            window.parse_button.click()
            self.wait_job()
            self.assertEqual(window.failed_links, ["https://x.com/i/status/2"])
            window.video_selector.setCurrentIndex(1)
            window.download_button.click()
            self.wait_job()
            saved = window.completed[1]
            window.parse_button.click()
            self.wait_job()
            self.assertEqual(window.completed, {1: saved})
            self.assertEqual(window.video_selector.currentIndex(), 1)
            self.assertEqual(window.last_file, saved)
        window.parse_button.click()
        self.wait_job()
        self.assertEqual(window.failed_links, [])
        self.assertEqual(len(window.videos), 2)
        self.assertEqual(window.completed, {1: saved})
        window.quality.setCurrentIndex(1)
        self.assertFalse(window.last_file)
        self.assertFalse(window.completed)
        self.assertTrue(Path(saved).exists())
        self.assertEqual(len(window.history), 1)

    def test_cancel_between_items_then_resume_remaining(self):
        self.parse()
        window = self.window
        window.chosen = {0, 1}
        calls = []
        def download(engine, item, choice, folder, progress):
            index = item["info"]["id"]
            calls.append(index)
            if len(calls) == 2:
                engine.cancel.set()
                engine.check_cancel()
            path = Path(folder) / f"{index}.mp4"
            path.write_bytes((Path(__file__).with_name("Fixtures") / "Motion.mp4").read_bytes())
            return str(path)
        with patch.object(FakeEngine, "download", download):
            window.download_button.click()
            self.wait_job()
            self.assertIn("Cancelled", window.status.text())
            self.assertEqual(window.chosen, {1})
            first = window.completed[0]
            window.download_button.click()
            self.wait_job()
        self.assertEqual(calls, ["0", "1", "1"])
        self.assertEqual(first, window.completed[0])
        self.assertEqual(window.last_file, first)
        self.assertEqual(len(window.history), 2)
        self.assertFalse(window.chosen)

    def test_close_waits_for_worker_and_then_closes(self):
        self.window.url_input.setText("https://x.com/test/status/123")
        self.window.parse()
        self.window.close()
        self.wait_job()
        self.assertFalse(self.window.isVisible())

    def test_preferences_validate_before_saving(self):
        self.window.proxy_input.setText("not a proxy")
        self.window.save_preferences()
        self.assertEqual(self.window.preferences["proxy"], "")
        self.window.proxy_input.setText("http://127.0.0.1:7890")
        self.window.save_preferences()
        self.assertEqual(self.settings.value("proxy"), "http://127.0.0.1:7890")


if __name__ == "__main__":
    unittest.main()

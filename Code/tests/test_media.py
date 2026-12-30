import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
import zipfile
from unittest.mock import patch
from PySide6.QtGui import QImageReader
from engine import Engine, TwitterIE, UserError
from media import links, save, inspect_gif, outputs, archive, video_duration
from desktop_gif import convert

FIXTURES = Path(__file__).with_name("Fixtures")


def status():
    def movie(kind, key):
        return dict(type=kind, id_str=key, video_info=dict(duration_millis=1200,
            variants=[dict(url=f"https://video.twimg.com/240x144/{key}.mp4", content_type="video/mp4")]))
    return dict(user={"screen_name": "Perch"}, text="Color study",
        extended_entities={"media": [movie("animated_gif", "10"), movie("video", "11"),
            dict(type="photo", id_str="12", media_url_https="https://pbs.twimg.com/still.png"),
            dict(type="animated_gif", id_str="13", media_url_https="https://pbs.twimg.com/motion.gif")]})


class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(FIXTURES)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        self.engine = Engine()
        with patch.object(TwitterIE, "_extract_status", return_value=status()):
            self.items = self.engine.parse("https://x.com/test/status/23")
        for item, file in zip(self.items, ["Motion.mp4", "Motion.mp4", "Still.png", "Original.gif"]):
            item["formats"][0].update(url=f"http://127.0.0.1:{self.server.server_port}/{file}",protocol="http")

    def test_mixed_batch(self):
        self.assertEqual(len(links("x.com/a/status/1\nhttps://twitter.com/b/status/2/photo/1 x.com/b/status/2")), 2)
        self.assertEqual([outputs(x)[0][0] for x in self.items], ["standard", "mp4-0", "image", "image"])
        paths = [save(self.engine, item, outputs(item)[0][0], self.folder, lambda _: None, convert, i)
                 for i, item in enumerate(self.items, 1)]
        for path, name in zip(paths[1:], ["Motion.mp4", "Still.png", "Original.gif"]):
            self.assertEqual(Path(path).read_bytes(), (FIXTURES/name).read_bytes())
        frames, delay, loop = inspect_gif(paths[0])
        self.assertEqual((frames, loop), (18, 0))
        self.assertLessEqual(abs(delay - 120), 1)
        reader = QImageReader(paths[0])
        images = [reader.read() for _ in range(frames)]
        self.assertTrue(all(not image.isNull() and image.width() == 240 for image in images))
        self.assertNotEqual(images[0], images[-1])
        with zipfile.ZipFile(archive(paths, self.folder, self.engine.check_cancel)) as z:
            self.assertEqual(z.namelist(), [Path(p).name for p in paths])
            self.assertIsNone(z.testzip())

    def test_static_explicit(self):
        path = save(self.engine, self.items[2], "static", self.folder, lambda _: None, convert)
        self.assertEqual(inspect_gif(path, False)[0], 1)
        with self.assertRaises(UserError):
            inspect_gif(path)

    def test_invalid_payload(self):
        self.items[0]["formats"][0]["url"] = self.items[2]["formats"][0]["url"]
        with self.assertRaises(UserError):
            save(self.engine, self.items[0], "standard", self.folder, lambda _: None, convert)
        self.assertEqual(list(Path(self.folder).iterdir()), [])

    def test_reordered_variable_timestamps(self):
        source = FIXTURES / "Variable.mp4"
        self.assertEqual(video_duration(source), 4550)
        target = Path(self.folder) / "variable.gif"
        convert(source, target, 480, 15, self.engine, lambda _: None)
        self.assertEqual(inspect_gif(target), (68, 455, 0))

    def test_frozen_movie_is_not_a_success(self):
        item = self.items[0]
        item["formats"][0]["url"] = item["formats"][0]["url"].replace("Motion.mp4", "Frozen.mp4")
        with self.assertRaises(UserError):
            save(self.engine, item, "standard", self.folder, lambda _: None, convert)
        self.assertEqual(list(Path(self.folder).iterdir()), [])

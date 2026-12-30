"""Exercise the Android Python entry point and serial saves without any devices."""
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from engine import Cancelled, Engine, TwitterIE, UserError, publish_file
import media
from tests.test_gif_check import frame, screen
from tests.test_media import FIXTURES
from tests.test_media_probe import jpeg

spec = spec_from_file_location("mobile", FIXTURES.parents[2] / "Android/app/src/main/python/mobile.py")
mobile = module_from_spec(spec)
spec.loader.exec_module(mobile)


class Callback:
    cancelled = False

    def isCancelled(self):
        return self.cancelled

    def onStage(self, message):
        pass

    def onProgress(self, done, total):
        pass

    def encode(self, *args):
        raise AssertionError("Unexpected conversion")


class ReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.temp.name)
        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        cls.server = HTTPServer(("127.0.0.1", 0), partial(Handler, directory=cls.temp.name))
        cls.prefix = f"http://127.0.0.1:{cls.server.server_port}/"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.cb = Callback()
        self.files = {}
        mobile._videos = []
        self.addCleanup(setattr, mobile, "_videos", [])
        for mock in (patch.object(Engine, "parse", side_effect=self.parse_post),
                     patch.object(Engine, "thumbnail", return_value=b"")):
            mock.start()
            self.addCleanup(mock.stop)

    def parse_post(self, url):
        value = self.files[url.split("/")[-1]]
        if isinstance(value, Exception):
            raise value
        return value

    def item(self, filename, data, kind="gif", ident="same"):
        (self.folder / filename).write_bytes(data)
        fmt = dict(format_id="v", url=self.prefix + filename, ext="mp4", protocol="http")
        return dict(info=dict(id=ident, title="Fixture", formats=[fmt]), kind=kind, formats=[fmt])

    def parse(self, text, retry=False):
        return json.loads(mobile.parse(text, "", "", self.cb, retry))

    def save(self, index, row, choice="image"):
        return json.loads(mobile.download(index, choice, str(self.out), "", "", self.cb, row["key"]))

    def test_independent_originals_retry_and_replacement(self):
        one = screen() + frame([0, 1], transparent=0) + frame([1, 0], transparent=0) + b";"
        two = screen() + frame([1, 0]) + frame([0, 1]) + frame([1, 0]) + b";"
        a, b = self.item("a.mp4", one), self.item("b.png", two)
        self.files.update({"1": [a, a], "2": UserError("Offline")})
        result = self.parse("x.com/u/status/1, twitter.com/i/status/1 x.com/bad x.com/u/status/2")
        self.assertIn("2 failed", result["error"])
        self.assertEqual(result["retry"], "https://x.com/i/status/2")
        first, = result["videos"]
        path_a = Path(self.save(0, first)["path"])
        self.files["2"] = [a, b]
        self.cb.cancelled = True
        self.assertTrue(self.parse(result["retry"], retry=True)["cancelled"])
        self.cb.cancelled = False
        second, = self.parse(result["retry"], retry=True)["videos"]
        self.assertIn("error", self.save(1, first))
        path_b = Path(self.save(1, second)["path"])
        self.assertEqual(path_b.name, "002 - Perch - same.gif")
        self.assertEqual(set(self.out.iterdir()), {path_a, path_b})
        for path, data, count in ((path_a, one, 2), (path_b, two, 3)):
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(media.inspect_gif(path), (count, 10 * count, None))
        self.files["2"] = [b]
        new, = self.parse("retry: https://x.com/u/status/2")["videos"]
        self.assertEqual(len(mobile._videos), 1)
        self.assertIn("error", self.save(0, first))
        duplicate = Path(self.save(0, new)["path"])
        self.assertEqual(duplicate.name, "Perch - same (1).gif")
        self.assertEqual(duplicate.read_bytes(), two)
        self.assertEqual(path_a.read_bytes(), one)

    def test_mixed_save_invalid_frozen_and_cancelled(self):
        self.files["1"] = [
            self.item("frozen.gif", screen() + frame([0, 1]) * 2 + b";"),
            self.item("unavailable.gif", b"<html>Retry later</html>"),
            self.item("photo.gif", jpeg(), "photo"),
            self.item("preview.gif", (FIXTURES / "Still.png").read_bytes()),
            self.item("truncated.gif", (FIXTURES / "Original.gif").read_bytes()[:-1])]
        rows = self.parse("x.com/u/status/1")["videos"]
        for i in (0, 1, 3, 4):
            self.assertIn("error", self.save(i, rows[i]))
        self.cb.cancelled = True
        self.assertTrue(self.save(2, rows[2])["cancelled"])
        self.assertEqual(list(self.out.iterdir()), [])
        self.cb.cancelled = False
        path = Path(self.save(2, rows[2])["path"])
        self.assertEqual(path.suffix, ".jpg")
        self.assertEqual(path.read_bytes(), jpeg())

    def test_mp4_advertised_as_gif_and_reverse(self):
        source = (FIXTURES / "Motion.mp4").read_bytes()
        original = (FIXTURES / "Original.gif").read_bytes()
        self.files["1"] = [self.item("silent.gif", source), self.item("actual.mp4", original, "animated_gif")]
        a, b = self.parse("x.com/u/status/1")["videos"]
        observed = []
        def incomplete(src, dest, edge, fps, limit, duration):
            observed.append((Path(src).read_bytes() == source, edge, fps, limit, duration))
            Path(dest).write_bytes(screen() + b"!\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"
                                   + frame([0, 1]) + frame([1, 0]) + b";")
        self.cb.encode = incomplete
        self.assertIn("timing", self.save(0, a)["error"])
        self.assertEqual(observed, [(True, 480, 15, 30, 1200)])
        self.assertIn("error", self.save(1, b, "v"))
        self.assertEqual(list(self.out.iterdir()), [])
        path = Path(self.save(1, b, "standard")["path"])
        self.assertEqual(path.suffix, ".gif")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(len(observed), 1)

    def test_serial_parse_budget_and_length(self):
        for i in range(100):
            self.files[str(i)] = [self.item(f"{i}.bin", b"", "animated_gif", str(i))]
        with patch.object(Engine, "thumbnail", return_value=b"x" * 64) as thumbs, patch.object(media, "PREVIEW_BYTES", 128):
            result = self.parse("\n".join(f"x.com/u/status/{i}" for i in range(100)))
        self.assertEqual([r["id"] for r in result["videos"]], list(map(str, range(100))))
        self.assertEqual(thumbs.call_count, 2)
        mobile._videos[0]["info"]["duration"] = 30.01
        with patch.object(Engine, "download") as download:
            self.assertIn("30 seconds", self.save(0, result["videos"][0], "standard")["error"])
            download.assert_not_called()

    def test_fallback_and_zip_cleanup(self):
        one = self.folder / "Same.gif"
        one.write_bytes(b"x" * 70000)
        calls = 0
        def stop():
            nonlocal calls
            calls += 1
            if calls == 3:
                raise Cancelled()
        with patch("engine.os.link", side_effect=OSError), self.assertRaises(Cancelled):
            publish_file(one, self.out, stop)
        calls = 0
        with self.assertRaises(Cancelled):
            media.archive([one], self.out, stop)
        self.assertEqual(list(self.out.iterdir()), [])
        two = self.out / "Same.gif"
        two.write_bytes(b"second")
        with zipfile.ZipFile(media.archive([one, two, one], self.out, lambda: None)) as z:
            self.assertEqual(z.namelist(), ["Same.gif", "Same (1).gif"])
            self.assertEqual(z.read("Same.gif"), one.read_bytes())
            self.assertEqual(z.read("Same (1).gif"), two.read_bytes())
        two.write_bytes(b"")
        with self.assertRaises(UserError):
            media.archive([two], self.out, lambda: None)
        self.assertEqual(len(list(self.out.glob("*.zip"))), 1)


class MetadataTests(unittest.TestCase):
    def test_public_only_and_deduplication(self):
        with patch.object(TwitterIE, "_extract_status", return_value={"user": {"protected": True}}) as extract:
            with self.assertRaisesRegex(UserError, "private"):
                Engine().parse("x.com/u/status/1")
            extract.assert_called_once()
        def post(*names):
            return dict(extended_entities=dict(media=[
                dict(type="photo", media_url_https="https://pbs.twimg.com/media/" + name) for name in names]))
        first = media.attachments(post("one?name=orig", "two"), "https://x.com/i/status/1")
        second = media.attachments(post("one?name=small"), "https://x.com/i/status/2")
        self.assertEqual(len(first), 2)
        self.assertEqual(media.media_key(first[0]), media.media_key(second[0]))
        self.assertNotEqual(media.media_key(first[0]), media.media_key(first[1]))
        self.assertFalse(media.trusted("https://pbs.twimg.com@unrelated.example/x"))
        self.assertFalse(media.trusted("https://bad.example/thing.gif"))
        self.assertFalse(media.trusted("https://user@pbs.twimg.com/a"))
        self.assertFalse(media.trusted("https://pbs.twimg.com:8888/a"))
        self.assertEqual(media.attachments(dict(quoted_status=dict(post("three"), user={"protected": True})), "url"), [])

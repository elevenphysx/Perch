import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest

from engine import Cancelled, Engine, UserError, available_formats, normalize_url, publish_file, validate_proxy


class EngineTests(unittest.TestCase):
    def test_shared_post_links_normalize(self):
        for link in ("https://twitter.com/user/status/12345?s=20", "x.com/user/status/12345/video/2",
                     "https://mobile.twitter.com/user/status/12345", "https://x.com/i/web/status/12345"):
            self.assertEqual(normalize_url(link), "https://x.com/i/status/12345")

    def test_reject_non_post_or_lookalike_hosts(self):
        for link in ("", "https://x.com", "https://x.com.evil.test/user/status/123",
                     "https://x.com@evil.test/user/status/123", "https://x.com:bad/user/status/123",
                     "https://example.com/user/status/123", "file:///etc/passwd", "https://x.com/home"):
            with self.subTest(link=link), self.assertRaises(UserError):
                normalize_url(link)

    def test_proxy_validation(self):
        self.assertEqual(validate_proxy("http://127.0.0.1:7890"), "http://127.0.0.1:7890")
        for proxy in ("127.0.0.1:7890", "file:///tmp/proxy", "https://user:secret@example.com:80", "http://localhost:999999"):
            with self.assertRaises(UserError):
                validate_proxy(proxy)

    def test_quality_keeps_highest_bitrate_and_excludes_audio_and_hls(self):
        base = {"ext": "mp4", "protocol": "https", "vcodec": "h264", "url": "https://video.twimg.com/a.mp4"}
        formats = [{**base, "format_id": "low", "width": 1280, "height": 720, "tbr": 200},
                   {**base, "format_id": "high", "width": 1280, "height": 720, "tbr": 800},
                   {**base, "format_id": "audio", "vcodec": "none"},
                   {**base, "format_id": "hls", "protocol": "m3u8_native"}]
        self.assertEqual([f["format_id"] for f in available_formats({"formats": formats})], ["high"])

    def test_atomic_publish_never_replaces_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)
            source = dest / "incoming" / "Video.mp4"
            source.parent.mkdir()
            source.write_bytes(b"new content")
            (dest / "Video.mp4").write_bytes(b"user content")
            result = publish_file(source, dest)
            self.assertEqual(result.name, "Video (1).mp4")
            self.assertEqual((dest / "Video.mp4").read_bytes(), b"user content")
            self.assertEqual(result.read_bytes(), b"new content")


class DownloadIntegrationTests(unittest.TestCase):
    """Exercise real yt-dlp HTTP downloads against a controlled local server."""
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="Perch Tests ")
        cls.root = Path(cls.temp.name)
        cls.payload = (Path(__file__).with_name("Fixtures") / "Motion.mp4").read_bytes()
        (cls.root / "source.mp4").write_bytes(cls.payload)

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def copyfile(self, source, outputfile):
                try:
                    super().copyfile(source, outputfile)
                except (ConnectionResetError, BrokenPipeError):
                    pass  # Expected when the cancellation test closes its socket.

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(cls.root)))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        fmt = {"format_id": "mp4", "ext": "mp4", "protocol": "http", "vcodec": "h264", "acodec": "aac",
               "width": 320, "height": 180, "url": f"http://127.0.0.1:{cls.server.server_port}/source.mp4"}
        cls.video = {"info": {"id": "test123", "title": "Local test", "uploader_id": "Test", "formats": [fmt],
                              "extractor": "twitter", "extractor_key": "Twitter"}, "formats": [fmt]}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def test_real_download_and_duplicate_preservation(self):
        folder = self.root / "downloads"
        engine = Engine({"proxy": ""})
        progress = []
        first = Path(engine.download(self.video, "mp4", str(folder), progress.append))
        second = Path(engine.download(self.video, "mp4", str(folder)))
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), self.payload)
        self.assertEqual(second.read_bytes(), self.payload)
        self.assertTrue(any(p["status"] == "finished" for p in progress))
        self.assertEqual(len(list(folder.iterdir())), 2)

    def test_cancellation_removes_owned_partial_files(self):
        cancel = threading.Event()
        folder = self.root / "cancelled"
        engine = Engine(cancel=cancel)

        def on_progress(data):
            cancel.set()

        with self.assertRaises(Cancelled):
            engine.download(self.video, "mp4", str(folder), on_progress)
        self.assertEqual(list(folder.iterdir()), [])

    def test_invalid_quality_does_not_download(self):
        with self.assertRaises(UserError):
            Engine().download(self.video, "missing", str(self.root / "invalid"))

    def test_selected_quality_supersedes_extractor_choice(self):
        other = (Path(__file__).with_name("Fixtures") / "Variable.mp4").read_bytes()
        (self.root / "other.dat").write_bytes(other)
        first = self.video["formats"][0]
        second = {**first, "format_id": "other", "height": 256, "width": 256,
                  "url": first["url"].replace("source.mp4", "other.dat")}
        info = {**self.video["info"], "requested_formats": [first], "url": first["url"],
                "format_id": first["format_id"], "ext": "mp4", "formats": [first, second]}
        video = {"info": info, "formats": [first, second]}
        result = Engine().download(video, "other", str(self.root / "quality"))
        self.assertEqual(Path(result).read_bytes(), other)
        self.assertEqual(info["requested_formats"], [first])
        with self.assertRaises(UserError):
            Engine().download({**video, "formats": [second, second]}, "other", str(self.root / "quality"))

    def test_ftyp_alone_cannot_pass_as_video(self):
        bad = self.root / "fake.mp4"
        bad.write_bytes(b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 4096)
        fmt = dict(self.video["formats"][0])
        fmt["url"] = fmt["url"].replace("source.mp4", "fake.mp4")
        folder = self.root / "reject"
        with self.assertRaises(UserError):
            Engine().download({**self.video, "formats": [fmt]}, "mp4", str(folder))
        self.assertEqual(list(folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

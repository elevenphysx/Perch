"""Android instrumentation only. Feed synthetic platform responses to the real downloader."""
from pathlib import Path
import threading
import functools
import http.server
from unittest.mock import patch
import engine
import media


def replay(root):
    """Optional local replay of a public response supplied only to the test APK."""
    import json
    import hashlib
    import traceback
    folder = Path(root)
    serve(folder)
    item = json.loads((folder / 'parsed.json').read_text())
    item['formats'][0].update(url=f'http://127.0.0.1:{server.server_port}/Post.mp4', protocol='http')
    item['info']['formats'] = item['formats']
    download = engine.Engine.download
    save = media.save

    def checked(*args, **kwargs):
        path = download(*args, **kwargs)
        print("MEDIA SHA256", hashlib.sha256(Path(path).read_bytes()).hexdigest(), flush=True)
        return path

    def traced(*args, **kwargs):
        try:
            return save(*args, **kwargs)
        except Exception:
            traceback.print_exc()
            raise
    for target, name, func in [(engine.Engine, 'parse', lambda self, url: [item]),
                               (engine.Engine, 'thumbnail', lambda self, info: (folder/'Thumb.jpg').read_bytes()),
                               (engine.Engine, 'download', checked), (media, 'save', traced)]:
        p = patch.object(target, name, func)
        patches.append(p)
        p.start()

def serve(folder):
    global server, patches
    patches = []
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0),
        functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()

def start(root):
    global patches
    folder = Path(root)
    serve(folder)
    original = media.attachments

    def status(post_id):
        def movie(kind, key):
            dims = "256x256" if key == "11" else "240x144"
            return dict(type=kind, id_str=key, video_info=dict(duration_millis=4550 if key == "11" else 1200,
                variants=[dict(url=f"https://video.twimg.com/{dims}/{key}.mp4", content_type="video/mp4")]))
        files = [movie('animated_gif', '10'), movie('animated_gif', '11')] if post_id == '100' else [
            dict(type='photo', id_str='12', media_url_https='https://pbs.twimg.com/Still.png'),
            movie('video', '13'), dict(type='animated_gif', id_str='14', media_url_https='https://pbs.twimg.com/Original.gif')]
        return dict(user={'screen_name':'Perch'}, text='Color study', extended_entities={'media':files})

    def attachments(post, url):
        items = original(post, url)
        for item in items:
            name = {'11':'Retry.mp4','12':'Still.png','14':'Original.gif'}.get(item['info']['id'],'Motion.mp4')
            item['formats'][0].update(url=f'http://127.0.0.1:{server.server_port}/{name}', protocol='http')
        return items

    patches = [patch.object(engine.TwitterIE, '_extract_status', side_effect=status),
               patch.object(media, 'attachments', attachments),
               patch.object(engine.Engine, 'thumbnail', return_value=(folder/'Still.png').read_bytes())]
    for mock in patches:
        mock.start()

def stop():
    for mock in reversed(patches):
        mock.stop()
    server.shutdown()
    server.server_close()

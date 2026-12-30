"""Exercise the local conversion bridge on small files. Host codecs replace Android services."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from PySide6.QtGui import QImage, QColor, QPainter

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root/'Code'), str(root/'Android/app/src/main/python')]
import local_media as local
from tests.test_gif_check import screen, frame
from media import video_duration

limits = ['-XX:ActiveProcessorCount=1', '-XX:+UseSerialGC', '-Xms16m', '-Xmx96m']
sdk_root = os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT')
sdk = (Path(sdk_root) if sdk_root else Path(os.environ['LOCALAPPDATA'])/'Android/Sdk')/'platforms/android-35/android.jar'
java = root/'Android/app/src/main/java/app/perch/video'
fixtures = root/'Code/tests/Fixtures'
ff = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '1', '-filter_threads', '1']


def run(command, **kwargs):
    return subprocess.run(command, timeout=30, check=True, **kwargs)


def build_color_check(work):
    # No Android method is called here. Use the production compositing and chroma math.
    test = work/'Colors.java'
    test.write_text("""
package app.perch.video;
class AppController {
    class ProgressSink {
        boolean isCancelled(){throw new AssertionError();}
        void onProgress(long done,long total){throw new AssertionError();}
    }
}
class Colors {
    public static void main(String[] args)throws Exception {
        int[] pixels=new int[256];
        byte[] rgba=new byte[1024], yuv=new byte[384];
        for(int i=0;i<3;i++){
            new java.io.DataInputStream(System.in).readFully(rgba);
            AvcWriter.rgbaToArgb(rgba,16,16,pixels,16,16);
            assert pixels[0]==0xffffffff;
            assert pixels[(i*5+1)]==0xff000000;
            AvcWriter.toYuv(pixels,yuv,16,16);
            System.out.write(yuv);
        }
        System.out.flush();
    }
}
""")
    run(['javac',*['-J'+s for s in limits],'-encoding','UTF-8','-proc:none','-cp',sdk,'-d',work,
         test,java/'AvcWriter.java',java/'VideoFrames.java',java/'GifWriter.java'])


class Host:
    cancelled = False
    def isCancelled(self): return self.cancelled
    def onProgress(self, done, total):
        self.progress.append((done,total))
    def still(self, source, target, mime, edge, quality):
        image = QImage(source)
        assert not image.isNull() and max(image.width(),image.height()) <= (edge or 10000)
        if mime == local.JPEG:
            flat = QImage(image.size(), QImage.Format_RGB32)
            flat.fill(QColor("white"))
            painter = QPainter(flat)
            painter.drawImage(0, 0, image)
            painter.end()
            image = flat
        assert image.save(target, None, quality if mime != local.PNG else -1)
    def startMovie(self, output, width, height, edge, rate):
        assert (width,height,edge,rate)==(16,16,720,1600000)
        self.output, self.frames, self.pts = output, [], []
    def frame(self, pixels, pts):
        self.frames.append(pixels)
        self.pts.append(pts)
    def finishMovie(self, end):
        assert self.pts == [0,100000,300000] and end == 400000
        yuv = run(['java',*limits,'-ea','-cp',str(work)+';'+str(sdk),'app.perch.video.Colors'],
                  input=b''.join(self.frames),stdout=subprocess.PIPE).stdout
        assert len(yuv)==1152
        run([*ff,'-f','rawvideo','-pixel_format','yuv420p','-video_size','16x16','-framerate','10',
             '-i','pipe:0','-vf','setpts=if(eq(N\\,2)\\,3\\,N)','-fps_mode','passthrough',
             '-an','-c:v','libx264','-crf','12','-bf','0','-threads','1',self.output],input=yuv)
    def compress(self, source, target, edge, rate, ms):
        assert (edge, rate, ms)==(480,750000,1200)
        run([*ff,'-i',source,'-an','-c:v','libx264','-crf','36','-bf','0','-threads','1',target])


def convert(src, mime, choice, expected='path', host=None):
    data = src.read_bytes()
    private = work / 'input'
    private.write_bytes(data)
    target = f'Output {len(list(work.iterdir()))}'
    sink = host or Host()
    sink.progress = []
    result = json.loads(local.convert(str(private),target,mime,choice,sink))
    assert data == src.read_bytes() and data == private.read_bytes()
    assert expected in result, result
    if expected != 'path':
        assert 'path' not in result
        return result[expected]
    path = Path(result['path'])
    assert path.exists() and path != src
    return path


def timings(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-threads','1',
                       '-show_entries','stream=codec_name,width,height,nb_frames:frame=best_effort_timestamp_time',
                       '-of','json',path],timeout=20))


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    build_color_check(work)
    png = work/'Picture.mp4'
    image = QImage(48,24,QImage.Format_RGBA8888)
    image.fill(QColor(0,0,0,0))
    for y in range(24):
        for x in range(16,48):
            image.setPixelColor(x,y,QColor(220,40,20,128 if x<32 else 255))
    assert image.save(str(png),'PNG')
    for mime in [local.PNG,local.WEBP]:
        assert "white" in local.choices(mime)["JPG-0"][4]
    assert "white" in local.choices(local.GIF)["balanced"][4]
    webp = convert(png,local.PNG,'WebP-0')
    jpg = convert(png,local.PNG,'JPG-0')
    again = convert(webp,local.WEBP,'PNG-0')
    flat = convert(webp,local.WEBP,'JPG-1600')
    plain = convert(jpg,local.JPEG,'PNG-1600')
    reduced = convert(jpg,local.JPEG,'WebP-1600')
    for path in [webp,again,jpg,flat,plain,reduced]:
        result = QImage(str(path))
        assert result.size()==image.size() and not result.isNull()
        assert result.pixelColor(40,8).red()>190
        if path in (webp,again):
            assert [result.pixelColor(x,8).alpha() for x in (5,24,40)]==[0,128,255]
        else:
            assert min(result.pixelColor(5,8).getRgb())>245
    print("Six still-image directions passed via Qt. Alpha 0/128/255 preserved in PNG and WebP. JPEG white matte and loss notices checked.")
    gif = work/'Bars.dat'
    frames = [frame([int(i%16 in range(1+5*j,5+5*j)) for i in range(256)],
              width=16,height=16,transparent=0,disposal=2,delay=d) for j,d in enumerate([10,20,10])]
    gif.write_bytes(screen(16,16,palette=b'\xff\xff\xff\0\0\0')+b''.join(frames)+b';')
    movie=convert(gif,local.GIF,'balanced')
    meta = timings(movie)
    assert meta['streams'][0]['codec_name']=='h264' and len(meta['streams'])==1
    assert [round(float(r['best_effort_timestamp_time'])*1000) for r in meta['frames']]==[0,100,300]
    assert video_duration(movie)==400
    raw=run([*ff,'-i',movie,'-f','rawvideo','-pix_fmt','gray','-fps_mode','passthrough',
             '-threads','1','pipe:1'],stdout=subprocess.PIPE).stdout
    assert len(raw)==768
    for i in range(3):
        row=raw[i*256+128:i*256+144]
        assert row[0]>225 and row[2+i*5]<25 and sum(x<50 for x in row)==4
    print("GIF to AVC passed. Three decoded frames in order at 0, 100, 300 ms. Duration 400 ms. Java compositing and YUV on host, FFmpeg AVC.")
    src = fixtures/'Motion.mp4'
    compressed=convert(src,local.VIDEO,'compact')
    assert compressed.stat().st_size<src.stat().st_size
    assert video_duration(compressed)==1200 and timings(compressed)['frames']==timings(src)['frames']
    print(f"MP4 compression via FFmpeg passed. {src.stat().st_size} to {compressed.stat().st_size} bytes. All 18 timestamps match.")
    broken=work/'broken'
    for p,t,fmt in ((png,local.PNG,'WebP-0'),(webp,local.WEBP,'PNG-0'),(gif,local.GIF,'compact'),
                    (jpg,local.JPEG,'PNG-0'),(src,local.VIDEO,'compact')):
        broken.write_bytes(p.read_bytes()[:-3])
        convert(broken,t,fmt,'error')
    for data,t,fmt in [(gif.read_bytes()[:-1]+b'junk',local.GIF,'balanced'),
                        (screen()+frame([0,1])+b';',local.GIF,'balanced'),
                        (png.read_bytes()[:33]+b'\0\0\0\x08acTL'+bytes(12)+png.read_bytes()[33:],local.PNG,'WebP-0')]:
        broken.write_bytes(data)
        convert(broken,t,fmt,'error')
    broken.write_bytes(b'RIFF'+(16).to_bytes(4,'little')+b'WEBPANIM'+(4).to_bytes(4,'little')+bytes(4))
    assert 'Animated' in convert(broken,local.WEBP,'PNG-0','error')
    broken.write_bytes(screen()+frame([0,1],delay=12000)+frame([1,0],delay=1)+b';')
    assert '2 minutes' in convert(broken,local.GIF,'compact','error')
    assert 'changed' in convert(png,local.JPEG,'WebP-0','error')
    cancelled=Host()
    cancelled.onProgress=lambda *args:setattr(cancelled,'cancelled',True)
    assert convert(gif,local.GIF,'balanced','cancelled',cancelled)
    assert len(cancelled.pts)==1
    unchanged=Host()
    unchanged.compress=lambda src,dest,*args:Path(dest).write_bytes(Path(src).read_bytes())
    assert 'No size reduction' in convert(src,local.VIDEO,'compact','error',unchanged)
    print("Rejected truncated inputs in all five formats, animated PNG/WebP, static GIF, over-limit GIF, changed type and ineffective compression. Cancellation after first GIF frame and original byte checks passed.")
    if len(sys.argv)>1:
        folder=Path(sys.argv[1])
        folder.mkdir(exist_ok=True,parents=True)
        for path,name in [(png,'Alpha.png'),(webp,'Alpha.webp'),(jpg,'White Matte.jpg'),(gif,'Bars.gif'),
                          (movie,'Bars.mp4'),(compressed,'Compressed.mp4')]:
            (folder/name).write_bytes(path.read_bytes())

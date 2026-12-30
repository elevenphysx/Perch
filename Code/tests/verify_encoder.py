"""Exercise the actual Java GIF writer offline with synthetic frames and independent decoders."""
from pathlib import Path
import subprocess
import sys
import tempfile
import json
import hashlib
import functools
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from unittest.mock import patch
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/'Code'))
from media import inspect_gif
from PySide6.QtGui import QImageReader
sys.path.insert(0, str(root/'Android/app/src/main/python'))
import mobile
import local_media
from mobile import prepare_video
from engine import Engine, TwitterIE
from media import attachments
from gif_check import validate_animation


def replay(work, limits, paths):
    """Use host-decoded RGB and PTS. The production bridge, HTTP downloader and writer run as-is."""
    cases = [(paths[0], 240, 144, 18, 1200), (paths[1], 256, 256, 68, 4550)]
    cases.append((paths[2], 256, 256, 68, 4550))
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    served = work / 'http'
    served.mkdir()
    server = HTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(served)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    posts = {}
    for i, (src, w, h, _, ms) in enumerate(cases):
        (served / f'{i}.dat').write_bytes(src.read_bytes())
        posts[str(i)] = {'extended_entities': {'media': [dict(type='animated_gif', id_str=str(i),
            video_info=dict(duration_millis=ms, variants=[dict(content_type="video/mp4",
                url=f'https://video.twimg.com/{w}x{h}/{i}')]))]}}
    def local(status, url):
        items = attachments(status, url)
        items[0]['formats'][0].update(url=f'http://127.0.0.1:{server.server_port}/{url.split("/")[-1]}.dat',
                                      protocol='http')
        return items

    class Sink:
        def isCancelled(self): return False
        def onStage(self, text): pass
        def onProgress(self, done, total): pass
        def encode(self, source, dest, edge, fps, limit, duration):
            assert (edge, fps, limit, duration) == (480, 15, 30, ms)
            actual = Path(source).read_bytes()
            baseline = src.read_bytes()
            assert len(actual) == len(baseline)
            changes = [j for j, (a,b) in enumerate(zip(actual, baseline)) if a != b]
            assert changes == ([baseline.index(b'ctts') + 7] if i == 2 else [])
            pts = json.loads(subprocess.check_output(['ffprobe','-v','error','-threads','1','-select_streams','v:0',
                      '-show_entries','frame=best_effort_timestamp_time','-of','json',source],timeout=20))['frames']
            ticks = [round(float(v['best_effort_timestamp_time'])*1e6) for v in pts]
            (work/'pts.txt').write_text(' '.join(map(str, ticks)))
            subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','1','-filter_threads','1',
                       '-i',source,'-an','-fps_mode','passthrough','-pix_fmt','rgb24','-threads','1','-f','rawvideo',
                       '-y',work/'rgb.bin'],check=True,timeout=20)
            subprocess.run(['java',*limits,'-cp','.','app.perch.video.AppController',str(w),str(h),str(ms),dest],
                           cwd=work,check=True,timeout=25)
            self.ticks = ticks

    try:
        sink = Sink()
        with patch.object(TwitterIE, '_extract_status', side_effect=posts.__getitem__), \
             patch('media.attachments', local), patch.object(Engine, 'thumbnail', return_value=b''):
            text = '\n'.join(f'https://x.com/test/status/{n}' for n in range(len(cases)))
            result = json.loads(mobile.parse(text, '', '', sink))
        assert len(result['videos']) == len(cases), result
        out = work / 'export'
        for i, (src, w, h, count, ms) in enumerate(cases):
            row = result['videos'][i]
            result_file = json.loads(mobile.download(i, row['formats'][0]['id'], str(out), '', '', sink, row['key']))
            assert 'path' in result_file, result_file
            path = Path(result_file['path'])
            assert path.name.startswith(f'{i+1:03d} - ') and path.suffix == '.gif'
            assert inspect_gif(path) == (count, ms//10, 0)
            validate_animation(path, lambda: None)
            reader = QImageReader(str(path))
            colors = set()
            indices = list(map(int, (work/'chosen.txt').read_text().split()))
            if i == 0:
                assert indices == list(range(18)), indices
            with (work/'rgb.bin').open('rb') as raw:
                for index in indices:
                    img = reader.read()
                    assert (img.width(), img.height()) == (w, h)
                    colors.add(hashlib.sha256(img.constBits()).digest())
                    raw.seek(index * w * h * 3)
                    rgb = raw.read(w*h*3)
                    for y in range(0, h, 31):
                        for x in range(0, w, 29):
                            start = 3*(y*w+x)
                            assert max(abs(a-b) for a,b in zip(img.pixelColor(x,y).getRgb(),rgb[start:start+3])) <= 51
            assert len(indices) == count and not reader.canRead() and len(colors) > 1
            del reader
            if i == 0:
                private = work / 'private'
                private.mkdir()
                copy = private / 'input'
                copy.write_bytes(src.read_bytes())
                local_result = json.loads(local_media.convert(str(copy), 'Local', 'video/mp4', 'standard', sink))
                assert Path(local_result['path']).read_bytes() == path.read_bytes()
                assert copy.read_bytes() == src.read_bytes()
                if '--samples' in sys.argv:
                    folder = Path(sys.argv[sys.argv.index('--samples')+1])
                    folder.mkdir(parents=True,exist_ok=True)
                    (folder/'Motion.gif').write_bytes(path.read_bytes())
                print('Local MP4 to GIF and HTTP export are byte-identical using the production Java writer.')
            print(f'{src.name} -> {w}x{h}, {len(sink.ticks)} source, {count} GIF frames, {len(colors)} distinct, '
                  f'{ms} ms, loop 0, {path.stat().st_size} bytes, SHA256 {hashlib.sha256(path.read_bytes()).hexdigest()}')
        assert len(list(out.iterdir())) == len(cases)
    finally:
        server.shutdown()
        server.server_close()

with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    clean = (root/'Code/tests/Fixtures/Variable.mp4').read_bytes()
    offset = clean.index(b'ctts') + 7
    assert clean[offset] == 0
    clip = work/'ReservedFlags.mp4'
    clip.write_bytes(clean[:offset] + b'\x01' + clean[offset+1:])
    assert prepare_video(clip) == 4550
    assert clip.read_bytes() == clean
    assert prepare_video(clip) == 4550 and clip.read_bytes() == clean

    # Version 1 has signed composition offsets. Only reserved flags may change.
    v1 = bytearray(clean)
    v1[offset-3] = 1
    v1[offset+9:offset+13] = (-5).to_bytes(4, 'big', signed=True)
    flagged = v1[:]
    flagged[offset-2:offset+1] = b'\x81\x04\x03'
    clip.write_bytes(flagged)
    assert prepare_video(clip) == 4550 and clip.read_bytes() == v1

    # A complete CTTS table embedded in sample data must not be mistaken for metadata.
    start = offset - 11
    fake_table = flagged[start:start+int.from_bytes(flagged[start:start+4], 'big')]
    embedded = clean + (8 + len(fake_table)).to_bytes(4, 'big') + b'mdat' + fake_table
    clip.write_bytes(embedded)
    assert prepare_video(clip) == 4550 and clip.read_bytes() == embedded
    # Mismatched entry counts and unknown versions must be left intact.
    for index, replacement in ((offset+1, bytes(4)), (offset-3, b'\x02')):
        malformed = flagged[:]
        malformed[index:index+len(replacement)] = replacement
        clip.write_bytes(malformed)
        prepare_video(clip)
        assert clip.read_bytes() == malformed

    source = (root/'Android/app/src/main/java/app/perch/video/GifWriter.java').read_text(encoding='utf-8')
    # Compile the unmodified methods with a host-side Bitmap adapter for RGB test frames.
    (work/'GifWriter.java').write_text(source,encoding='utf-8')
    (work/'Bitmap.java').write_text("""
package android.graphics;
public class Bitmap {
    int w, h;
    public int[] rgb;
    public Bitmap(int w, int h) {this.w=w; this.h=h; rgb=new int[w*h];}
    public int getWidth(){return w;}
    public int getHeight(){return h;}
    public static Bitmap createScaledBitmap(Bitmap b,int w,int h,boolean filter){
        if(b.w!=w||b.h!=h) throw new AssertionError();return b;
    }
    public void getPixels(int[] dst,int offset,int stride,int x,int y,int w,int h){
        System.arraycopy(rgb,0,dst,0,rgb.length);
    }
    public void recycle(){}
}
""")
    (work/'BitmapFactory.java').write_text("""
package android.graphics;
public class BitmapFactory {
 public static class Options {public boolean inJustDecodeBounds; public int inSampleSize,outWidth,outHeight;}
 public static Bitmap decodeFile(String f, Options o){
   o.outWidth=17; o.outHeight=11;
   if(o.inJustDecodeBounds) return null;
   Bitmap b=new Bitmap(17,11);
   b.rgb[0]=0x00ff0000;
   b.rgb[1]=0xffff0000;
   b.rgb[b.rgb.length-1]=0xff00ff00;
   return b;
 }
}
""")
    (work/'Log.java').write_text("""
package android.util;
public class Log { public static int w(String tag,String text) {return 0;} }
""")
    (work/'VideoFrames.java').write_text("""
package app.perch.video;
import android.graphics.Bitmap;
class VideoFrames {
 interface Receiver { void accept(Bitmap frame,int index) throws Exception; }
 static void read(String s,int e,int ms,int n,AppController.ProgressSink sink,Receiver r) throws Exception {
   if(s.equals("rgb")) {
     int w=AppController.w,h=AppController.h;
     java.nio.file.Path p=java.nio.file.Path.of("pts.txt");
     long[] pts=java.util.Arrays.stream(java.nio.file.Files.readString(p).split(" ")).mapToLong(Long::parseLong).toArray();
     try(java.io.RandomAccessFile raw=new java.io.RandomAccessFile("rgb.bin","r");
         java.io.PrintWriter chosen=new java.io.PrintWriter("chosen.txt")) {
       byte[] bytes=new byte[w*h*3];
       Bitmap b=new Bitmap(w,h);
       for(int i=0,j=0;i<n;i++){
         long target=GifWriter.sampleTime(i,n,ms);
         while(j+1<pts.length && pts[j+1]-pts[0]<=target)j++;
         chosen.print(j+" ");
         raw.seek(j*(long)bytes.length);
         raw.readFully(bytes);
         for(int k=0;k<w*h;k++)b.rgb[k]=0xff000000|((bytes[3*k]&255)<<16)|((bytes[3*k+1]&255)<<8)|(bytes[3*k+2]&255);
         r.accept(b,i);
       }
     }
     return;
   }
   if(s.equals("frozen") || s.equals("cancel")) {
     Bitmap b=new Bitmap(17,11);
     java.util.Arrays.fill(b.rgb, 0xff0000ff);
     for(int i=0;i<n;i++) r.accept(b,i);
     return;
   }
   r.accept(new Bitmap(240,144),0);
   throw new java.io.IOException("Simulated partial decoder failure");
 }
}
""")
    (work/'MediaMetadataRetriever.java').write_text("""
package android.media;
import android.graphics.Bitmap;
public class MediaMetadataRetriever {
 public static final int METADATA_KEY_DURATION=0,METADATA_KEY_VIDEO_WIDTH=1,METADATA_KEY_VIDEO_HEIGHT=2,OPTION_CLOSEST=3;
 private String source;
 public void setDataSource(String s){
   if(s.equals("cancel")) throw new AssertionError("Cancelled decode retried");
   source=s;
 }
 public void release(){}
 public String extractMetadata(int k){
   if(source.equals("missingTime") || source.equals("missingSize")) return null;
   if(k==METADATA_KEY_DURATION) return "1267";
   if(source.equals("motion")) return k==1?"240":"144";
   return k==1?"17":"11";
 }
 public Bitmap getFrameAtTime(long t,int mode){return getScaledFrameAtTime(t,mode,240,144);}
 public Bitmap getScaledFrameAtTime(long t,int mode,int w,int h){
  if(!source.equals("motion")){
    Bitmap b=new Bitmap(17,11);
    boolean blue = switch(source) {
      case "missingSize" -> t==599999L;
      case "held", "limit" -> t>=390000L;
      case "low" -> t>=1000000L;
      case "frozen" -> true;
      default -> throw new AssertionError(source);
    };
    java.util.Arrays.fill(b.rgb, blue ? 0xff0000ff : 0xffff0000);
    return b;
  }
  Bitmap b=new Bitmap(240,144);
  java.util.Random rng=new java.util.Random(t);
  for(int i=0;i<b.rgb.length;i++) b.rgb[i]=0xff000000|rng.nextInt(16777216);
  return b;
 }
}
""")
    (work/'AppController.java').write_text("""
package app.perch.video;
class AppController {
 static int w, h;
 static class ProgressSink {
    int stopAt=Integer.MAX_VALUE;
    long progress;
    public boolean isCancelled(){return progress>=stopAt;}
    public void onProgress(long done,long total){progress=done;}
 }
 static void reject(String source, int ms, String reason) throws Exception {
    try {
       GifWriter.encode(source,source+".gif",480,15,30,ms,new ProgressSink());
       throw new AssertionError("Unexpected success for "+source);
    } catch(GifWriter.ExportError expected) {
       if(!expected.getMessage().toLowerCase(java.util.Locale.ROOT).contains(reason))
           throw new AssertionError("Unexpected failure for "+source, expected);
    }
 }
 public static void main(String[] args) throws Exception {
   if(args.length>0) {
     w=Integer.parseInt(args[0]); h=Integer.parseInt(args[1]);
     GifWriter.encode("rgb",args[3],480,15,30,Integer.parseInt(args[2]),new ProgressSink());
     return;
   }
   GifWriter.encode("motion", "motion.gif", 480, 15, 30, 1200, new ProgressSink());
   GifWriter.encode("", "static.gif", 480, 0, 30, 1200, new ProgressSink());
   GifWriter.encode("held","held.gif",480,15,30,600,new ProgressSink());
   GifWriter.encode("low","low.gif",480,1,30,2000,new ProgressSink());
   GifWriter.encode("missingSize","tail.gif",480,15,30,600,new ProgressSink());
   reject("missingTime",0,"timing");
   reject("frozen",600,"motion");
   reject("short",39,"timing");
   reject("over",30001,"30 seconds");
   GifWriter.encode("limit","limit.gif",320,10,30,30000,new ProgressSink());
   ProgressSink sink=new ProgressSink();
   sink.stopAt=2;
   try {
     GifWriter.encode("cancel","cancel.gif",480,15,30,600,sink);
     throw new AssertionError("Cancelled job reported success");
   } catch(InterruptedException expected) {
     if(sink.progress!=2) throw new AssertionError("Cancellation was not prompt");
   }
 }
}
""")
    limits = ['-XX:ActiveProcessorCount=1', '-XX:+UseSerialGC', '-Xms16m', '-Xmx96m']
    subprocess.run(['javac', *['-J'+opt for opt in limits], '-d','.',*[p.name for p in work.glob('*.java')]],
                   cwd=work, check=True, timeout=60)
    subprocess.run(['java', *limits, '-cp','.','app.perch.video.AppController'],
                   cwd=work, check=True, timeout=45)
    assert inspect_gif(work/'static.gif',False)[0]==1
    assert inspect_gif(work/'motion.gif')==(18,120,0)
    assert inspect_gif(work/'limit.gif')==(300,3000,0)
    validate_animation(work/'limit.gif',lambda: None)
    reader=QImageReader(str(work/'motion.gif'))
    frames = [reader.read() for _ in range(18)]
    assert all(f.width()==240 and f.height()==144 for f in frames)
    assert frames[0]!=frames[-1]
    del reader
    static = QImageReader(str(work/'static.gif')).read()
    assert (static.width(), static.height()) == (17, 11)
    assert static.pixelColor(0, 0).alpha() == 0
    assert static.pixelColor(1, 0).getRgb() == (255, 0, 0, 255)
    assert static.pixelColor(16, 10).getRgb() == (0, 255, 0, 255)

    for name, count, duration, red_count in [('held', 9, 60, 6), ('low', 2, 200, 1), ('tail', 9, 60, 8)]:
        path = work / (name + '.gif')
        assert inspect_gif(path) == (count, duration, 0), name
        reader = QImageReader(str(path))
        for i in range(count):
            image = reader.read()
            assert (image.width(), image.height()) == (17, 11), (name, i)
            expected = (255, 0, 0, 255) if i < red_count else (0, 0, 255, 255)
            assert image.pixelColor(8, 5).getRgb() == expected, (name, i)
        assert not reader.canRead(), name
        del reader
    subprocess.run(['ffmpeg','-v','error','-xerror','-filter_threads','1','-threads','1',
                    '-i','motion.gif','-threads','1','-f','null','-'],cwd=work,check=True,timeout=30)
    print("Host JVM, synthetic RGB adapter: 18 independently decoded frames, 1.20 s, loop 0, static 1 frame.")
    print("CTTS v0/v1, fallback, held frames, 1 fps, odd dimensions, metadata gaps, final motion, "
          "39 ms / 30 s / 30.001 s boundaries, frozen rejection, cancellation and transparency passed.")
    if '--replay' in sys.argv:
        fixtures = root/'Code/tests/Fixtures'
        sources = [fixtures/'Motion.mp4', fixtures/'Variable.mp4']
        # Exercise the reserved CTTS flag on a synthetic clip.
        clip.write_bytes(clean[:offset] + b'\x01' + clean[offset+1:])
        sources.append(clip)
        replay(work, limits, sources)

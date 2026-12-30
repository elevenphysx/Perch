"""Run the original AppController against a private, fault-injecting host store.

No APK build, Android runtime, network, account, device, or external storage.
Uses the existing Gradle cache's JSON parser only on the host.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
sources = root / 'Android/app/src/main/java/app/perch/video'
cache = Path(os.environ.get('GRADLE_USER_HOME', Path.home()/'.gradle'))
jar = next((cache/'caches/modules-2/files-2.1/org.json/json/20160810').glob('*/json-20160810.jar'), None)
if os.environ.get('PERCH_JSON_JAR'):
    jar = Path(os.environ['PERCH_JSON_JAR']).resolve()
if not jar or not jar.is_file():
    raise SystemExit('Set PERCH_JSON_JAR to the path of json-20160810.jar for the host queue test.')
limits = ['-XX:ActiveProcessorCount=1', '-XX:+UseSerialGC', '-Xms16m', '-Xmx96m']
adapters = {
'android.net.Uri': """
public record Uri(String value) {
    public static Uri parse(String s) {return new Uri(s);}
    public String getScheme(){return java.net.URI.create(value).getScheme();}
    public String toString(){return value;}
}
""",
'android.os.Looper': 'public class Looper {public static Looper getMainLooper(){return null;}}',
'android.os.Handler': """
public class Handler {
    public Handler(Looper l){}
    public void post(Runnable r){r.run();}
    public void postDelayed(Runnable r,long ms){}
}
""",
'android.os.SystemClock': 'public class SystemClock {public static long elapsedRealtime(){return 0;}}',
'android.os.Environment': 'public class Environment {public static final String DIRECTORY_DOWNLOADS="Download";}',
'android.os.ParcelFileDescriptor': """
public record ParcelFileDescriptor(long getStatSize) implements AutoCloseable {public void close(){}}
""",
'android.content.Intent': 'public class Intent {public Intent(Context c,Class<?> type){}}',
'android.content.ContentValues': 'public class ContentValues extends java.util.HashMap<String,Object>{}',
'android.content.SharedPreferences': """
public class SharedPreferences {
    public java.util.Map<String,String> data=new java.util.HashMap<>();
    public boolean historyFault;
    public String getString(String key,String def){return data.getOrDefault(key,def);}
    public Editor edit(){return new Editor();}
    public class Editor{
        String key,value;
        public Editor putString(String k,String v){key=k;value=v;return this;}
        public Editor remove(String k){key=k;value=null;return this;}
        public boolean commit(){
            if(historyFault && key.equals("history"))return false;
            if(value==null)data.remove(key);else data.put(key,value);
            return true;
        }
        public void apply(){commit();}
    }
}
""",
'android.content.Context': """
public class Context {
    public final ContentResolver store=new ContentResolver();
    public final SharedPreferences prefs=new SharedPreferences();
    public static final int MODE_PRIVATE=0;
    public Context getApplicationContext(){return this;}
    public String getPackageName(){return "app.perch.video";}
    public SharedPreferences getSharedPreferences(String s,int mode){return prefs;}
    public java.io.File getFilesDir(){return new java.io.File("private");}
    public java.io.File getCacheDir(){return new java.io.File("cache");}
    public ContentResolver getContentResolver(){return store;}
    public void startForegroundService(Intent i){}
}
""",
'android.database.Cursor': """
public record Cursor(Object[] values) implements AutoCloseable{
    public boolean moveToFirst(){return values!=null;}
    public boolean isNull(int i){return values[i]==null;}
    public int getInt(int i){return (int)values[i];}
    public long getLong(int i){return (long)values[i];}
    public String getString(int i){return (String)values[i];}
    public void close(){}
}
""",
'android.provider.OpenableColumns': 'public class OpenableColumns {public static final String DISPLAY_NAME="name", SIZE="size";}',
'android.provider.MediaStore': """
public class MediaStore {
    public static class Downloads {
        public static final String OWNER_PACKAGE_NAME="owner";
        public static final String DISPLAY_NAME="name",SIZE="size",MIME_TYPE="mime",IS_PENDING="pending",RELATIVE_PATH="path";
        public static final android.net.Uri EXTERNAL_CONTENT_URI=android.net.Uri.parse("content://media/external/downloads");
    }
}
""",
'android.content.ContentResolver': """
import android.net.Uri;
import java.util.*;
import java.io.*;
public class ContentResolver {
    public String fault="";
    public Runnable onWrite;
    public int serial=0;
    public final Map<Uri,ContentValues> rows=new LinkedHashMap<>();
    public final Map<Uri,ByteArrayOutputStream> data=new HashMap<>();
    public Uri insert(Uri base,ContentValues values){
        assert values.get("pending").equals(1) && values.get("path").equals("Download/Perch");
        Uri u=Uri.parse(base+"/"+(++serial));
        ContentValues row=new ContentValues();row.putAll(values);row.put("name","Actual "+serial+".gif");
        row.put("owner","app.perch.video");
        rows.put(u,row);data.put(u,new ByteArrayOutputStream());return u;
    }
    public android.database.Cursor query(Uri u,String[] keys,String a,String[] b,String c){
        ContentValues row=rows.get(u);
        if(row==null)return new android.database.Cursor(null);
        row.put("size",(long)data.get(u).size());
        return new android.database.Cursor(Arrays.stream(keys).map(row::get).toArray());
    }
    public int delete(Uri u,String a,String[] b){
        if(rows.get(u).get("pending").equals(0)){
            assert rows.get(u).get("owner").equals("app.perch.video");
            if (fault.equals("denied"))throw new SecurityException();
            if (fault.equals("zero"))return 0;
        }else assert rows.get(u).get("pending").equals(1);
        rows.remove(u);data.remove(u);return 1;
    }
    public String getType(Uri u){return fault.equals("mime")?"image/png":(String)rows.get(u).get("mime");}
    public OutputStream openOutputStream(Uri u){
        return new OutputStream(){
            public void write(int b){data.get(u).write(b);}
            public void write(byte[] b,int off,int len){
                data.get(u).write(b,off,len-(fault.equals("truncate")?1:0));
                if(onWrite!=null)onWrite.run();
            }
        };
    }
    public InputStream openInputStream(Uri u){return new ByteArrayInputStream(data.get(u).toByteArray());}
    public android.os.ParcelFileDescriptor openFileDescriptor(Uri u,String mode){
        return new android.os.ParcelFileDescriptor(fault.equals("unknown")?-1:data.get(u).size());
    }
    public int update(Uri u,ContentValues values,String s,String[] a){
        if(fault.equals("update"))return 0;
        assert rows.get(u).get("pending").equals(1) && values.get("pending").equals(0);
        rows.get(u).putAll(values);return 1;
    }
}
""",
'com.chaquo.python.android.AndroidPlatform': """
public class AndroidPlatform {public AndroidPlatform(android.content.Context context){}}
""",
'com.chaquo.python.Python': """
public class Python {
    public static boolean isStarted(){return true;}
    public static void start(Object o){}
    public static Python getInstance(){return new Python();}
    public PyObject getModule(String name){return new PyObject();}
}
""",
'com.chaquo.python.PyObject': """
import java.nio.file.*;
import java.util.*;
import org.json.JSONObject;
public class PyObject {
    public static List<Integer> calls=new ArrayList<>();
    public static Path[] sources;
    public static int fail=1;
    public static int localCalls;
    public Object callAttr(String name,Object... args)throws Exception {
        if(name.equals("formats")){
            assert args[0].equals("image/gif");
            return new org.json.JSONArray().put(new JSONObject().put("id","balanced"));
        }
        if(name.equals("convert")){
            localCalls++;
            assert args[2].equals("image/gif") && args[3].equals("balanced");
            Path src=Path.of((String)args[0]);
            int index=((String)args[1]).startsWith("001")?0:1;
            assert Files.mismatch(src,sources[index])==-1;
            if(index==fail)return new JSONObject().put("error","Injected conversion error");
            Path file=src.resolveSibling(args[1]+".mp4");
            Files.copy(sources[2],file);
            return new JSONObject().put("path",file.toString());
        }
        assert name.equals("download");
        int i=(int)args[0];calls.add(i);
        assert args[1].equals("standard") && args[6].equals("key"+i);
        if(i==fail)return new JSONObject().put("error","Injected failure");
        Path file=Path.of((String)args[2],"source-"+i+".gif");
        Files.copy(sources[i],file);
        return new JSONObject().put("path",file.toString());
    }
}
""",
'app.perch.video.QueueTest': """
import android.content.Context;
import android.net.Uri;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;
import com.chaquo.python.PyObject;
class DownloadService {void updateProgress(int value){} void stopSelf(){} void complete(){}}
class StillConverter {
    static void convert(String a,String b,String m,int e,int q,AppController.ProgressSink s){throw new AssertionError();}
}
class AvcWriter {
    AvcWriter(String a,int w,int h,int e,int b,AppController.ProgressSink s){throw new AssertionError();}
    static void compress(String a,String b,int e,int r,int t,AppController.ProgressSink s){throw new AssertionError();}
    void rgba(byte[] f,long pts){}
    void finish(long end){}
    void close(){}
}
class GifWriter {
    static class WriteError extends Exception {}
    static class ExportError extends Exception {}
    static void encode(String a,String b,int e,int f,int l,int t,AppController.ProgressSink s)throws Exception{
        throw new AssertionError();
    }
}
class QueueTest {
    static void waitFor(AppController c)throws Exception{
        c.worker.submit(()->{}).get(5,TimeUnit.SECONDS);
        assert !c.busy && !c.downloading && !c.preferences.data.containsKey("pending");
    }
    static void run(AppController c,boolean zip)throws Exception{
        if(zip)c.requestZip();else c.requestDownload();
        assert c.busy;
        c.download(new DownloadService());
        waitFor(c);
    }
    public static void main(String[] args)throws Exception{
        PyObject.sources=new Path[]{Path.of(args[0]),Path.of(args[1]),Path.of(args[2])};
        Context ctx=new Context();
        ctx.prefs.data.put("history",new JSONArray().put(new JSONObject().put("name","Legacy")).toString());
        AppController c=new AppController(ctx);
        try {
            waitFor(c);
            for(int i=0;i<2;i++)c.batch.videos.put(new JSONObject().put("title","Item "+i).put("key","key"+i)
                .put("formats",new JSONArray().put(new JSONObject().put("id","standard"))));
            c.batch.selection.addAll(List.of(1,0));
            run(c,false);
            assert c.batch.error && c.batch.status.contains("#2") && c.batch.selection.equals(Set.of(1));
            String first=c.currentUri();
            assert c.batch.selectedFiles().equals(List.of(first));
            assert c.batch.checked(0) && c.batch.checked(1);
            c.batch.check(0,false);
            assert c.batch.selectedFiles().isEmpty() && c.batch.selection.equals(Set.of(1));
            assert !first.isEmpty() && c.history().getJSONObject(0).getString("name").equals("Actual 1.gif");
            PyObject.fail=-1;
            ctx.store.fault="unknown";
            run(c,false);
            assert PyObject.calls.equals(List.of(0,1,1)) && first.equals(c.currentUri()) && !c.batch.error;
            assert c.batch.selection.isEmpty() && c.batch.completed.size()==2 && c.history().length()==3;
            String second=c.batch.completed.get(1);
            assert c.batch.selectedFiles().equals(List.of(second)) && !second.equals(c.currentUri());
            c.requestZip();
            assert !c.busy;
            c.batch.check(0,true);
            assert c.batch.selectedFiles().equals(List.of(first,second)) && c.batch.selection.isEmpty();
            assert c.knownSizes().get(first)==Files.size(PyObject.sources[0]);
            for(int i=0;i<2;i++){
                Uri u=Uri.parse(c.batch.completed.get(i));
                assert ctx.store.rows.get(u).get("pending").equals(0);
                assert Arrays.equals(ctx.store.data.get(u).toByteArray(),Files.readAllBytes(PyObject.sources[i]));
            }
            run(c,true);
            assert first.equals(c.currentUri()) && !first.equals(c.batch.lastUri) && c.batch.completed.size()==2;
            try(var zip=new java.util.zip.ZipInputStream(ctx.store.openInputStream(Uri.parse(c.batch.lastUri)))){
                for(int i=0;i<2;i++){
                    assert zip.getNextEntry().getName().equals("Actual "+(i+1)+".gif");
                    assert Arrays.equals(zip.readAllBytes(),Files.readAllBytes(PyObject.sources[i]));
                }
                assert zip.getNextEntry()==null;
            }
            c.batch.videoIndex=1;
            c.setQuality(1);
            assert c.currentUri().isEmpty() && c.batch.completed.size()==1;
            assert c.batch.selectedFiles().equals(List.of(first));
            c.setQuality(0);
            for(String fault:List.of("truncate","mime","update","cancel")){
                ctx.store.fault=fault;
                if(fault.equals("cancel"))ctx.store.onWrite=c::cancel;
                run(c,false);
                assert ctx.store.rows.size()==3 && c.history().length()==4 && c.batch.selection.equals(Set.of(1));
                assert c.currentUri().isEmpty() && (fault.equals("cancel")?c.batch.status.equals("Cancelled"):c.batch.error);
            }
            ctx.store.fault="";ctx.store.onWrite=null;ctx.prefs.historyFault=true;
            run(c,false);
            assert !c.currentUri().isEmpty() && c.batch.selection.isEmpty() && c.batch.status.contains("History unavailable");
            assert ctx.store.rows.size()==4;
            assert c.history().getJSONObject(3).getString("name").equals("Legacy");
            ctx.prefs.historyFault=false;
            var pending=new android.content.ContentValues();
            pending.put("pending",1);pending.put("path","Download/Perch");
            Uri orphan=ctx.store.insert(android.provider.MediaStore.Downloads.EXTERNAL_CONTENT_URI,pending);
            ctx.prefs.data.put("pending",orphan.toString());
            AppController after=new AppController(ctx);
            try {
                waitFor(after);
                assert after.history().length()==4 && !ctx.store.rows.containsKey(orphan) && ctx.store.rows.size()==4;
                assert after.knownSizes().get(first)==Files.size(PyObject.sources[0]);
                assert ctx.store.rows.containsKey(Uri.parse(first));
            } finally {after.worker.shutdownNow();}
            var downloads=c.batch;
            c.switchMode(true);
            assert c.isLocal() && c.batch.videos.length()==0;
            Uri a=Uri.parse(first),b=Uri.parse(downloads.completed.get(1));
            c.chooseFiles(List.of(a,a,b,Uri.parse("file:///denied")));
            waitFor(c);
            assert c.batch.error && c.batch.selection.equals(Set.of(0,1));
            PyObject.fail=1;
            run(c,false);
            assert c.batch.error && c.batch.selection.equals(Set.of(1)) && PyObject.localCalls==2;
            assert c.batch.selectedFiles().equals(List.of(c.currentUri()));
            String localFirst=c.currentUri();
            assert ctx.store.getType(Uri.parse(localFirst)).equals("video/mp4");
            PyObject.fail=-1;
            run(c,false);
            assert PyObject.localCalls==3 && c.currentUri().equals(localFirst) && c.batch.completed.size()==2;
            assert c.batch.selection.isEmpty() && !c.batch.error;
            c.switchMode(false);
            assert c.batch==downloads && first.equals(c.batch.completed.get(0));
            c.switchMode(true);
            assert localFirst.equals(c.currentUri());
            ctx.store.onWrite=c::cancel;
            run(c,false);
            assert c.batch.status.equals("Cancelled") && c.batch.selection.equals(Set.of(0));
            assert ctx.store.rows.size()==6;
            assert Arrays.equals(ctx.store.data.get(a).toByteArray(),Files.readAllBytes(PyObject.sources[0]));
            assert Arrays.equals(ctx.store.data.get(b).toByteArray(),Files.readAllBytes(PyObject.sources[1]));
            assert new java.io.File("cache/downloads").list().length==0;
            String other=c.batch.completed.get(1);
            Uri otherUri=Uri.parse(other);
            int before=c.history().length();
            for(String fault:List.of("denied","zero")){
                ctx.store.fault=fault;
                c.deleteSaved(List.of(other));waitFor(c);
                assert !c.deletionNotice.isEmpty() && ctx.store.rows.containsKey(otherUri);
                assert c.history().length()==before;
            }
            ctx.store.fault="";
            ctx.store.rows.get(otherUri).put("owner","other.app");
            c.deleteSaved(List.of(other,first,first,"content://media/external/downloads"));
            waitFor(c);
            assert !ctx.store.rows.containsKey(a) && ctx.store.rows.containsKey(otherUri);
            assert !downloads.completed.containsKey(0) && !downloads.checked(0);
            assert ctx.store.rows.containsKey(b) && c.history().length()==before-1;
            ctx.store.rows.get(otherUri).put("owner","app.perch.video");
            ctx.store.rows.get(otherUri).put("path","Download/Elsewhere/");
            c.deleteSaved(List.of(other));waitFor(c);
            assert !c.deletionNotice.isEmpty() && ctx.store.rows.containsKey(otherUri);
            ctx.store.rows.get(otherUri).put("path","Download/Perch/");
            c.deleteSaved(List.of(other,localFirst));waitFor(c);
            assert c.deletionNotice.isEmpty() && c.history().length()==before-3;
            assert !ctx.store.rows.containsKey(otherUri) && !ctx.store.rows.containsKey(Uri.parse(localFirst));
            assert !c.batch.completed.containsKey(1) && c.batch.selectedFiles().isEmpty();
            assert ctx.store.rows.containsKey(b);
            assert c.history().getJSONObject(c.history().length()-1).getString("name").equals("Legacy");
            System.out.println("Saved deletion passed: denied, zero rows, foreign owner, moved, mixed, duplicate, batch, unrelated media and legacy history.");
            System.out.println("Host local queue: read-only URI selection, duplicate removal, mode isolation, per-file retry, cancelled publication, cleanup and unchanged sources passed with a recording Python adapter.");
            System.out.println("Host AppController passed serial order, failed-only retry, two distinct files, ZIP, current item, format change, unknown size, truncation, MIME mismatch, publish failure, cancellation, history fault, restart and pending cleanup.");
        } finally {c.worker.shutdownNow();}
    }
}
"""
}

with tempfile.TemporaryDirectory() as folder:
    work = Path(folder)
    for name, source in adapters.items():
        package, cls = name.rsplit('.', 1)
        (work/(cls+'.java')).write_text(f'package {package};\n{source}', encoding='utf-8')
    for name in ('AppController.java', 'MediaFiles.java','LocalConversion.java'):
        shutil.copyfile(sources/name, work/name)
    subprocess.run(['javac', *['-J'+opt for opt in limits], '-encoding','UTF-8','-proc:none','-cp',jar,
                    '-d','.',*[p.name for p in work.glob('*.java')]], cwd=work, check=True, timeout=40)
    subprocess.run(['java',*limits,'-ea','-cp','.;'+str(jar),'app.perch.video.QueueTest',
                    root/'Code/tests/Fixtures/Original.gif', root/'Code/tests/Fixtures/Bars.gif',
                    root/'Code/tests/Fixtures/Motion.mp4'],
                   cwd=work, check=True, timeout=30)

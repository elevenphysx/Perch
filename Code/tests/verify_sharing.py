"""Execute Perch sharing code on the host JVM using recording Android adapters.

The adapters cannot establish actual URI grants or run a system chooser.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
from PySide6.QtGui import QImage, QColor

root = Path(__file__).resolve().parents[2]
sources = root / 'Android/app/src/main/java/app/perch/video'
limits = ['-XX:ActiveProcessorCount=1', '-XX:+UseSerialGC', '-Xms16m', '-Xmx96m']
with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    for name in ('MediaFiles.java', 'MediaShare.java'):
        shutil.copyfile(sources / name, work / name)
    (work / 'Uri.java').write_text("""
package android.net;
public record Uri(java.net.URI uri) {
    public static Uri parse(String s) {return new Uri(java.net.URI.create(s));}
    public String getScheme(){return uri.getScheme();}
    public String getAuthority(){return uri.getAuthority();}
    public String getLastPathSegment(){String p=uri.getPath();return p.substring(p.lastIndexOf('/')+1);}
}
""")
    (work / 'ParcelFileDescriptor.java').write_text("""
package android.os;
public record ParcelFileDescriptor(long getStatSize) implements AutoCloseable { public void close(){} }
""")
    (work / 'ContentResolver.java').write_text("""
package android.content;
import android.net.Uri;
import java.io.*;
public abstract class ContentResolver {
    public abstract InputStream openInputStream(Uri uri) throws IOException;
    public abstract android.os.ParcelFileDescriptor openFileDescriptor(Uri uri,String mode) throws IOException;
    public abstract String getType(Uri uri);
}
""")
    (work / 'ClipData.java').write_text("""
package android.content;
import android.net.Uri;
import java.util.*;
public class ClipData {
    public record Item(Uri uri) {}
    public final List<Item> items=new ArrayList<>();
    public final List<String> types;
    public ClipData(String label, String[] types, Item first) {
        this.types=Arrays.asList(types);
        items.add(first);
    }
    public void addItem(Item item){items.add(item);}
}
""")
    (work / 'Intent.java').write_text("""
package android.content;
import android.net.Uri;
import java.util.*;
public class Intent {
    public static final int FLAG_GRANT_READ_URI_PERMISSION=1;
    public static final String ACTION_SEND="SEND", ACTION_SEND_MULTIPLE="SEND_MULTIPLE", EXTRA_STREAM="STREAM";
    public String action,type;
    public int grants;
    public ClipData clip;
    public boolean chooser, scalar;
    public List<Uri> uris;
    public Intent(String action){this.action=action;}
    public Intent setType(String t){type=t;return this;}
    public Intent addFlags(int f){grants|=f;return this;}
    public void putExtra(String key,Uri uri){assert EXTRA_STREAM.equals(key);uris=List.of(uri);scalar=true;}
    public void putParcelableArrayListExtra(String key,ArrayList<Uri> list){assert EXTRA_STREAM.equals(key);uris=list;}
    public void setClipData(ClipData data){clip=data;}
    public static Intent createChooser(Intent send,String title){send.chooser=true;return send;}
}
""")
    (work / 'ShareTest.java').write_text("""
package app.perch.video;
import android.net.Uri;
import android.content.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

class ShareTest extends ContentResolver {
    static final String PREFIX="content://media/external/downloads/";
    final Map<String,Path> files=new HashMap<>();
    final Map<String,String> types=new HashMap<>();
    final Map<String,Long> sizes=new HashMap<>();
    public android.os.ParcelFileDescriptor openFileDescriptor(Uri uri,String mode) throws IOException {
        Path p=files.get(uri.getLastPathSegment());
        if(p==null)throw new FileNotFoundException();
        assert mode.equals("r");
        return new android.os.ParcelFileDescriptor(uri.getLastPathSegment().equals("7")?-1:Files.size(p));
    }
    public InputStream openInputStream(Uri uri) throws IOException {
        Path p=files.get(uri.getLastPathSegment());
        if(p==null) throw new FileNotFoundException();
        return Files.newInputStream(p);
    }
    public String getType(Uri uri){return types.get(uri.getLastPathSegment());}
    void put(String id,String mime, Path file)throws IOException{
        files.put(id,file);types.put(id,mime);sizes.put(PREFIX+id,Files.size(file));
    }
    void success(String mime,String... ids) throws Exception {
        ArrayList<String> request=new ArrayList<>();
        for(String id:ids)request.add(PREFIX+id);
        Intent i=MediaShare.chooser(this,request,sizes);
        List<Uri> expected=request.stream().distinct().map(Uri::parse).toList();
        assert i.chooser && i.grants==1 && mime.equals(i.type) && i.uris.equals(expected);
        assert i.scalar==(expected.size()==1);
        assert i.action.equals(i.scalar?"SEND":"SEND_MULTIPLE");
        assert i.clip.items.stream().map(ClipData.Item::uri).toList().equals(expected);
        assert i.clip.types.equals(expected.stream().map(this::getType).distinct().toList());
        for(Uri uri:i.uris) try(InputStream stream=openInputStream(uri)){
            assert getType(uri).equals(MediaFiles.type(stream));
        }
    }
    void reject(String... values) throws Exception {
        try {
            MediaShare.chooser(this,new ArrayList<>(Arrays.asList(values)),sizes);
            throw new AssertionError("Expected rejection");
        } catch(IOException expected){}
    }
    public static void main(String[] args) throws Exception {
        ShareTest t=new ShareTest();
        t.put("1","image/gif",Path.of(args[0]));
        t.put("2","image/gif",Path.of(args[1]));
        t.put("3","image/png",Path.of(args[2]));
        t.put("4","video/mp4",Path.of(args[3]));
        t.put("5","image/gif",Path.of(args[3]));
        t.put("6","image/gif",Files.write(Path.of("empty.gif"),new byte[0]));
        t.put("7","image/gif",Files.write(Path.of("truncated.gif"),Arrays.copyOf(Files.readAllBytes(t.files.get("1")),48)));
        t.put("8","image/gif",t.files.get("1"));
        t.sizes.put(PREFIX+"8",17L);
        t.put("9","image/webp",Path.of("sample.webp"));
        t.success("image/webp","9");
        t.success("image/*","1","9");
        t.reject(PREFIX+"1",PREFIX+"7");t.reject(PREFIX+"8");
        assert Files.mismatch(t.files.get("1"),t.files.get("2"))!=-1;
        t.success("image/gif","2");
        t.success("image/gif","1","1");
        t.success("image/gif","2","1","2");
        t.success("image/*","1","3");
        t.success("*/*","3","4","1");
        t.reject();t.reject(PREFIX+"1",PREFIX+"999");t.reject(PREFIX+"5");t.reject(PREFIX+"6");
        t.reject("file:///storage/1");t.reject("content://contacts/1");t.reject(PREFIX+"not-an-id");
        Set<String> names=new HashSet<>();
        assert MediaFiles.archiveName("a.gif",names).equals("a.gif");
        assert MediaFiles.archiveName("A.gif",names).equals("A (1).gif");
        assert !MediaFiles.archiveName("../a.gif",names).contains("/");
        System.out.println("Host recording adapters passed WebP, single, duplicate, multiple, mixed types, ordered streams, read-only flags, invalid URI, missing file, MIME mismatch, truncated GIF, size mismatch, empty file and archive names.");
    }
}
""")
    subprocess.run(['javac', *['-J'+opt for opt in limits], '-d', '.', *[p.name for p in work.glob('*.java')]],
                   check=True, cwd=work, timeout=45)
    fixtures = root / 'Code/tests/Fixtures'
    sample = QImage(8, 8, QImage.Format_RGBA8888)
    sample.fill(QColor(32, 128, 64, 128))
    assert sample.save(str(work/'sample.webp'), 'WEBP', 100)
    subprocess.run(['java', *limits, '-ea', '-cp', '.', 'app.perch.video.ShareTest',
                    fixtures/'Original.gif', fixtures/'Bars.gif',
                    fixtures/'Still.png', fixtures/'Motion.mp4'], check=True, cwd=work, timeout=30)

package app.perch.video;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import java.util.ArrayList;

/** Separate test APK UID. No storage permissions, network or message sending. */
public class ProbeReceiver extends Activity {
    public void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            Intent in = getIntent();
            ArrayList<Uri> files = new ArrayList<>();
            if (Intent.ACTION_SEND.equals(in.getAction())) files.add(in.getParcelableExtra(Intent.EXTRA_STREAM));
            else if (Intent.ACTION_SEND_MULTIPLE.equals(in.getAction()))
                files = in.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            else throw new Exception("Unexpected action");
            if (!"image/gif".equals(in.getType()) || files.size() != in.getClipData().getItemCount()
                || files.size() != (Intent.ACTION_SEND.equals(in.getAction()) ? 1 : 2)
                || new java.util.HashSet<>(files).size() != files.size()
                || (in.getFlags() & Intent.FLAG_GRANT_READ_URI_PERMISSION) == 0
                || (in.getFlags() & Intent.FLAG_GRANT_WRITE_URI_PERMISSION) != 0) throw new Exception("Grant/type mismatch");
            for (int i = 0; i < files.size(); i++) {
                Uri uri = files.get(i);
                if (!"content".equals(uri.getScheme()) || !"media".equals(uri.getAuthority())
                    || !uri.equals(in.getClipData().getItemAt(i).getUri())) throw new Exception("Stream mismatch");
                if (!"image/gif".equals(getContentResolver().getType(uri))) throw new Exception("MIME");
                try (java.io.InputStream stream = getContentResolver().openInputStream(uri)) {
                    byte[] header = new byte[6];
                    new java.io.DataInputStream(stream).readFully(header);
                    if (!new String(header).matches("GIF8[79]a")) throw new Exception("Header");
                }
                android.graphics.drawable.Drawable decoded = android.graphics.ImageDecoder.decodeDrawable(
                    android.graphics.ImageDecoder.createSource(getContentResolver(), uri));
                if (!(decoded instanceof android.graphics.drawable.AnimatedImageDrawable)) throw new Exception("Still");
                if (decoded.getIntrinsicWidth() != (i == 0 ? 240 : 256)
                    || decoded.getIntrinsicHeight() != (i == 0 ? 144 : 256)) throw new Exception("Wrong item");
            }
            android.util.Log.i("PerchProbe", "READ OK " + in.getAction() + " count=" + files.size() + " uid=" + android.os.Process.myUid());
        } catch (Exception error) { android.util.Log.e("PerchProbe", "FAILED", error); }
        finish();
    }
}

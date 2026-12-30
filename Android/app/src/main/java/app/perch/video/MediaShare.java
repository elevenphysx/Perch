package app.perch.video;

import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Intent;
import android.net.Uri;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;

/** Only grant access to the exact saved streams, after checking the entire selection. */
final class MediaShare {
    private MediaShare() {}

    static Intent chooser(ContentResolver resolver, ArrayList<String> values,
                          java.util.Map<String, Long> sizes) throws IOException {
        ArrayList<Uri> streams = new ArrayList<>();
        java.util.Set<String> types = new java.util.LinkedHashSet<>();
        byte[] buffer = new byte[65536];
        for (String value : MediaFiles.unique(values)) {
            Uri uri = Uri.parse(value);
            if (!"content".equals(uri.getScheme()) || !"media".equals(uri.getAuthority()) || uri.getLastPathSegment() == null
                    || !uri.getLastPathSegment().matches("[0-9]+")) throw new IOException();
            long expected = sizes.getOrDefault(value, -1L);
            try (android.os.ParcelFileDescriptor fd = resolver.openFileDescriptor(uri, "r")) {
                if (fd == null) throw new IOException("Missing file");
                long size = fd.getStatSize();
                if (expected > 0 && size >= 0 && size != expected) throw new IOException("File size changed");
            }
            try (InputStream input = resolver.openInputStream(uri)) {
                String actual = MediaFiles.type(input);
                if (!actual.equals(resolver.getType(uri))) throw new IOException("Media type changed");
                if ("image/gif".equals(actual)) {
                    long bytes = MediaFiles.HEADER_BYTES;
                    int n, last = -1;
                    while ((n = input.read(buffer)) != -1) {
                        if (n > 0) last = buffer[n - 1] & 255;
                        bytes += n;
                    }
                    if (last != 59 || (expected > 0 && bytes != expected)) throw new IOException("Incomplete GIF");
                }
                types.add(actual);
            }
            streams.add(uri);
        }
        String mime = MediaFiles.commonType(types);
        ClipData clips = new ClipData("Perch", types.toArray(new String[0]), new ClipData.Item(streams.get(0)));
        for (int i = 1; i < streams.size(); i++) clips.addItem(new ClipData.Item(streams.get(i)));
        Intent send = new Intent(streams.size() == 1 ? Intent.ACTION_SEND : Intent.ACTION_SEND_MULTIPLE)
            .setType(mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        if (streams.size() == 1) send.putExtra(Intent.EXTRA_STREAM, streams.get(0));
        else send.putParcelableArrayListExtra(Intent.EXTRA_STREAM, streams);
        send.setClipData(clips);
        return Intent.createChooser(send, null);
    }
}

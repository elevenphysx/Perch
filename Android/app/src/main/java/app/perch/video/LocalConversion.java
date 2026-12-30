package app.perch.video;

import android.content.Context;
import android.net.Uri;
import android.provider.OpenableColumns;
import com.chaquo.python.PyObject;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Locale;

/** One read-only SAF source, one private workspace, one verified output. */
public final class LocalConversion implements AutoCloseable {
    private static final long MAX_BYTES = 256L * 1024 * 1024;
    private final AppController.ProgressSink sink;
    private AvcWriter writer;
    private String failure;

    LocalConversion(AppController.ProgressSink sink) { this.sink = sink; }

    static JSONObject describe(Context context, Uri uri, PyObject module) throws Exception {
        if (!"content".equals(uri.getScheme())) throw new IOException("Choose a local document.");
        String title = "Media";
        try (android.database.Cursor cursor = context.getContentResolver().query(uri,
                new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst() && !cursor.isNull(0)) title = cursor.getString(0);
        } catch (RuntimeException ignored) { }
        String mime;
        try (InputStream stream = context.getContentResolver().openInputStream(uri)) {
            mime = MediaFiles.type(stream);
        }
        JSONArray choices = new JSONArray(module.callAttr("formats", mime).toString());
        if (choices.length() == 0) throw new IOException("Unsupported file.");
        String kind = mime.substring(mime.indexOf('/') + 1).toUpperCase(Locale.ROOT);
        return new JSONObject().put("title", title).put("formats", choices).put("kind", kind)
                .put("mime", mime).put("uri", uri.toString());
    }

    private static String basename(String name, int index) {
        int dot = name.lastIndexOf('.');
        if (dot > 0) name = name.substring(0, dot);
        name = name.replaceAll("[^\\p{L}\\p{N} _()-]", "_").trim();
        if (name.isEmpty()) name = "Media";
        int end = name.offsetByCodePoints(0, Math.min(44, name.codePointCount(0, name.length())));
        return String.format(Locale.ROOT, "%03d - %s - Perch", index + 1, name.substring(0, end));
    }

    JSONObject run(Context context, PyObject module, JSONObject item, int index, String choice, File dir)
            throws InterruptedException {
        try {
            Uri uri = Uri.parse(item.getString("uri"));
            if (!"content".equals(uri.getScheme())) throw new IOException("Choose the file again.");
            File source = new File(dir, "input");
            long expected = -1;
            try (android.database.Cursor row = context.getContentResolver().query(uri,
                    new String[]{OpenableColumns.SIZE}, null, null, null)) {
                if (row != null && row.moveToFirst() && !row.isNull(0)) expected = row.getLong(0);
            } catch (RuntimeException ignored) { }
            if (expected > MAX_BYTES) throw new IOException("Choose a file under 256 MB.");
            try (InputStream in = context.getContentResolver().openInputStream(uri);
                 FileOutputStream out = new FileOutputStream(source)) {
                if (in == null) throw new IOException("Cannot open this file.");
                byte[] buf = new byte[65536];
                long total = 0;
                for (int n; (n = in.read(buf)) != -1;) {
                    if (isCancelled()) throw new InterruptedException();
                    total += n;
                    if (total > MAX_BYTES) throw new IOException("Choose a file under 256 MB.");
                    out.write(buf, 0, n);
                }
                if (total == 0 || (expected > 0 && expected != total))
                    throw new IOException("Incomplete input. Choose the file again.");
            }
            if (isCancelled()) throw new InterruptedException();
            String name = basename(item.getString("title"), index);
            JSONObject result = new JSONObject(module.callAttr("convert", source.getAbsolutePath(), name,
                    item.getString("mime"), choice, this).toString());
            if (isCancelled()) throw new InterruptedException();
            if (failure != null) throw new IOException(failure);
            if (result.has("path")) {
                File target = new File(result.getString("path"));
                if (!dir.getCanonicalFile().equals(target.getCanonicalFile().getParentFile())
                        || !target.getName().startsWith(name + ".") || !target.isFile())
                    throw new IOException("Missing output file.");
            }
            return result;
        } catch (InterruptedException cancelled) {
            throw cancelled;
        } catch (Exception problem) {
            String message = failure != null ? failure : problem instanceof IOException
                    ? problem.getMessage() : "Cannot convert this file. Choose it again.";
            JSONObject error = new JSONObject();
            try { error.put("error", message != null ? message : "File unavailable."); }
            catch (org.json.JSONException impossible) { throw new IllegalStateException(impossible); }
            return error;
        }
    }

    public boolean isCancelled() { return sink.isCancelled(); }
    public void onProgress(long done, long total) { sink.onProgress(done, total); }
    public String encode(String input, String out, int edge, int fps, int limit, int ms) {
        return sink.encode(input, out, edge, fps, limit, ms);
    }

    private interface Step { void run() throws Exception; }
    private void step(Step task) throws Exception {
        try { task.run(); }
        catch (OutOfMemoryError e) {
            failure = "Not enough memory. Try a smaller file.";
            throw new IOException(failure);
        } catch (IOException e) {
            failure = e.getMessage();
            throw e;
        }
    }
    public void still(String input, String output, String mime, int edge, int quality) throws Exception {
        step(() -> StillConverter.convert(input, output, mime, edge, quality, sink));
    }
    public void compress(String input, String output, int edge, int bitrate, int ms) throws Exception {
        step(() -> AvcWriter.compress(input, output, edge, bitrate, ms, sink));
    }
    public void startMovie(String output, int width, int height, int edge, int bitrate) throws Exception {
        step(() -> writer = new AvcWriter(output, width, height, edge, bitrate, sink));
    }
    public void frame(byte[] rgba, long ptsUs) throws Exception {
        step(() -> writer.rgba(rgba, ptsUs));
    }
    public void finishMovie(long endUs) throws Exception {
        step(() -> writer.finish(endUs));
    }
    @Override public void close() {
        if (writer != null) writer.close();
    }
}

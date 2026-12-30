package app.perch.video;

import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileInputStream;
import java.io.OutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/** Owns jobs independently of an Activity, including rotation and app switching. */
public final class AppController {
    static final String OUTPUT_FOLDER = Environment.DIRECTORY_DOWNLOADS + "/Perch";
    public interface Listener { void changed(); }
    public interface Completion { void done(); }
    public final Context context;
    public final SharedPreferences preferences;
    public final ExecutorService worker = Executors.newSingleThreadExecutor();
    final ExecutorService shareWorker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<Listener> listeners = new ArrayList<>();
    private final AtomicBoolean cancelled = new AtomicBoolean();
    private PyObject bridge;
    public String link = "";
    public boolean busy, downloading;
    boolean deleting;
    String deletionNotice = "";
    public int progress = -1;
    private long lastProgress;
    private DownloadService service;
    static final class Batch {
        JSONArray videos = new JSONArray();
        int videoIndex, qualityIndex;
        String status = "", lastUri = "", retryLinks = "";
        boolean error;
        final java.util.TreeSet<Integer> selection = new java.util.TreeSet<>();
        final java.util.TreeMap<Integer, String> completed = new java.util.TreeMap<>();
        // Completed rows are selected for sharing, never for another download.
        final java.util.TreeSet<Integer> selectedOutputs = new java.util.TreeSet<>();
        boolean checked(int index) {
            return completed.containsKey(index) ? selectedOutputs.contains(index) : selection.contains(index);
        }
        void check(int index, boolean value) {
            java.util.Set<Integer> target = completed.containsKey(index) ? selectedOutputs : selection;
            if (value) target.add(index); else target.remove(index);
        }
        ArrayList<String> selectedFiles() {
            ArrayList<String> files = new ArrayList<>();
            for (int i : selectedOutputs) {
                String uri = completed.get(i);
                if (uri != null) files.add(uri);
            }
            return files;
        }
        final java.util.Map<Integer, Integer> qualities = new java.util.HashMap<>();
        final java.util.Map<String, Long> savedSizes = new java.util.concurrent.ConcurrentHashMap<>();
    }
    private Batch downloads = new Batch(), conversions = new Batch();
    Batch batch = downloads;
    boolean isLocal() { return batch == conversions; }
    void switchMode(boolean local) {
        if (busy || local == isLocal()) return;
        batch = local ? conversions : downloads;
        changed();
    }
    private String stage = "";
    private boolean zipRequested;

    private void resetResults() {
        batch = downloads = new Batch();
    }

    AppController(Context context) {
        this.context = context.getApplicationContext();
        preferences = context.getSharedPreferences("perch", Context.MODE_PRIVATE);
        link = preferences.getString("link", "");
        worker.execute(this::cleanInterruptedDownload);
    }
    public void listen(Listener listener) { listeners.add(listener); listener.changed(); }
    public void unlisten(Listener listener) { listeners.remove(listener); }
    private void changed() { for (Listener l : new ArrayList<>(listeners)) l.changed(); }
    public void editLink(String value) {
        if (isLocal() || busy) return;
        link = value;
        resetResults();
        changed();
    }
    private PyObject bridge() {
        if (bridge == null) {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
            bridge = Python.getInstance().getModule("mobile");
        }
        return bridge;
    }
    private PyObject localModule() {
        bridge();
        return Python.getInstance().getModule("local_media");
    }
    void chooseFiles(List<Uri> files) {
        if (busy || !isLocal() || files.isEmpty()) return;
        begin("Reading files…", false);
        worker.execute(() -> {
            Batch next = new Batch();
            int rejected = 0;
            for (Uri uri : new java.util.LinkedHashSet<>(files)) {
                if (cancelled.get()) break;
                try {
                    JSONObject item = LocalConversion.describe(context, uri, localModule());
                    next.selection.add(next.videos.length());
                    next.videos.put(item);
                } catch (Exception e) { rejected++; }
            }
            int skipped = rejected;
            main.post(() -> {
                if (cancelled.get()) { finish(new JSONObject(), "Cancelled"); return; }
                batch = conversions = next;
                if (skipped > 0) fail(skipped + " unavailable or unsupported. Choose MP4, GIF, JPG, PNG or WebP.");
                else finish(new JSONObject(), "");
            });
        });
    }
    private String cookies() {
        File file = new File(context.getFilesDir(), "cookies.txt");
        return file.isFile() ? file.getAbsolutePath() : "";
    }
    public boolean hasCookies() { return !cookies().isEmpty(); }
    public void parse() {
        if (busy || isLocal()) return;
        String input = link.trim();
        if (input.isEmpty()) { batch.status = "Paste an X or Twitter link."; batch.error = true; changed(); return; }
        preferences.edit().putString("link", input).apply();
        boolean retry = !batch.retryLinks.isEmpty();
        if (!retry) resetResults();
        begin("Finding media…", false);
        worker.execute(() -> {
            try {
                JSONObject result = new JSONObject(bridge().callAttr("parse", retry ? batch.retryLinks : input,
                    preferences.getString("proxy", ""), cookies(), new ProgressSink(), retry).toString());
                main.post(() -> {
                    if (result.has("videos")) {
                        JSONArray merged = new JSONArray();
                        for (int i = 0; i < batch.videos.length(); i++) merged.put(batch.videos.opt(i));
                        JSONArray added = result.optJSONArray("videos");
                        for (int i = 0; i < added.length(); i++) merged.put(added.opt(i));
                        if (added.length() > 0 && batch.selection.isEmpty()) {
                            batch.videoIndex = batch.videos.length();
                            batch.qualityIndex = 0;
                            batch.selection.add(batch.videoIndex);
                        }
                        batch.videos = merged;
                        batch.retryLinks = result.optString("retry");
                    }
                    finish(result, "");
                });
            } catch (Exception e) { fail("Could not read this post. Try again."); }
        });
    }
    private void begin(String message, boolean download) {
        busy = true; downloading = download; batch.error = false; cancelled.set(false);
        batch.status = message; progress = -1; lastProgress = 0; changed();
    }
    public void requestDownload() { start(false); }
    public void requestZip() { start(true); }
    String currentUri() { return batch.completed.getOrDefault(batch.videoIndex, ""); }
    java.util.Map<String, Long> knownSizes() {
        java.util.Map<String, Long> sizes = new java.util.HashMap<>(downloads.savedSizes);
        sizes.putAll(conversions.savedSizes);
        JSONArray rows = history();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row != null && row.optLong("bytes") > 0)
                sizes.putIfAbsent(row.optString("uri"), row.optLong("bytes"));
        }
        return sizes;
    }
    void setQuality(int index) {
        if (busy || index < 0 || index == batch.qualityIndex) return;
        batch.qualityIndex = index;
        batch.qualities.put(batch.videoIndex, index);
        batch.completed.remove(batch.videoIndex);
        batch.selectedOutputs.remove(batch.videoIndex);
        batch.lastUri = "";
        batch.status = "";
        batch.error = false;
        changed();
    }
    private void start(boolean zip) {
        if (busy || batch.videos.length() == 0 || (zip && batch.selectedOutputs.size() < 2)) return;
        zipRequested = zip;
        if (!zip) {
            if (batch.selection.isEmpty()) batch.selection.add(batch.videoIndex);
            for (int index : batch.selection) {
                batch.completed.remove(index);
                batch.selectedOutputs.remove(index);
            }
        }
        batch.lastUri = "";
        begin(zip ? "Creating ZIP…" : isLocal() ? "Converting…" : "Downloading…", true);
        try { context.startForegroundService(new Intent(context, DownloadService.class)); }
        catch (Exception e) { busy = downloading = false; batch.error = true; batch.status = "Could not start. Try again."; changed(); }
    }
    public void download(DownloadService runningService) {
        if (!busy || !downloading || service != null) { runningService.stopSelf(); return; }
        service = runningService;
        List<Integer> jobs = new ArrayList<>(batch.selection);
        java.util.Map<Integer, Integer> formats = new java.util.HashMap<>(batch.qualities);
        List<String> zipFiles = zipRequested ? batch.selectedFiles() : java.util.Collections.emptyList();
        worker.execute(() -> {
            File staging = new File(context.getCacheDir(), "downloads");
            List<String> errors = new ArrayList<>();
            boolean historyUnavailable = false;
            java.util.Map<Integer, String> saved = new java.util.TreeMap<>();
            int count = zipRequested ? 1 : jobs.size();
            for (int pos = 0; pos < count && !cancelled.get(); pos++) {
                int index = zipRequested ? -1 : jobs.get(pos);
                File downloaded = null;
                File workspace = null;
                try {
                    if (!staging.exists() && !staging.mkdirs()) throw new IOException();
                    String title;
                    boolean still = false;
                    stage = (pos + 1) + "/" + count + " · ";
                    ProgressSink sink = new ProgressSink();
                    if (zipRequested) {
                        downloaded = new File(staging, "Perch.zip");
                        writeZip(downloaded, zipFiles);
                        title = "Perch ZIP";
                    } else {
                        JSONObject video = batch.videos.getJSONObject(index);
                        title = video.getString("title");
                        String format = video.getJSONArray("formats")
                            .getJSONObject(formats.getOrDefault(index, 0)).getString("id");
                        still = "static".equals(format);
                        JSONObject result;
                        if (isLocal()) {
                            sink.onStage(stage + "Converting…");
                            workspace = java.nio.file.Files.createTempDirectory(staging.toPath(), "local-").toFile();
                            try (LocalConversion job = new LocalConversion(sink)) {
                                result = job.run(context, localModule(), video, index, format, workspace);
                            }
                        } else {
                            sink.onStage(stage + "Downloading…");
                            result = new JSONObject(bridge().callAttr("download", index, format,
                                staging.getAbsolutePath(), preferences.getString("proxy", ""), cookies(), sink,
                                video.getString("key")).toString());
                        }
                        if (result.optBoolean("cancelled")) { cancelled.set(true); break; }
                        if (!result.has("path")) {
                            errors.add("#" + (index + 1) + " · " + result.optString("error"));
                            continue;
                        }
                        downloaded = new File(result.getString("path"));
                    }
                    if (cancelled.get()) break;
                    String mime;
                    try (FileInputStream source = new FileInputStream(downloaded)) {
                        mime = MediaFiles.type(source);
                    }
                    Uri uri = publish(downloaded, mime);
                    batch.savedSizes.put(uri.toString(), downloaded.length());
                    saved.put(index, uri.toString());
                    try {
                        saveHistory(uri, displayName(uri, downloaded.getName()), title, downloaded.length(), mime, still);
                    } catch (Exception historyError) {
                        historyUnavailable = true;
                    }
                } catch (InterruptedException e) { cancelled.set(true); break; }
                catch (Exception e) { errors.add((zipRequested ? "ZIP" : "#" + (index + 1)) + " · Cannot save file. Check free space."); }
                finally {
                    if (workspace != null) removeCache(workspace);
                    else if (downloaded != null) downloaded.delete();
                }
            }
            final boolean historyWarning = historyUnavailable;
            main.post(() -> {
                for (java.util.Map.Entry<Integer, String> entry : saved.entrySet()) {
                    batch.lastUri = entry.getValue();
                    if (entry.getKey() >= 0) {
                        batch.selection.remove(entry.getKey());
                        batch.completed.put(entry.getKey(), batch.lastUri);
                        batch.selectedOutputs.add(entry.getKey());
                    }
                }
                if (!zipRequested) batch.lastUri = currentUri();
                service = null;
                runningService.complete();
                if (!errors.isEmpty()) {
                    String failure = errors.get(0).startsWith("#")
                        ? errors.size() + " failed · " + errors.get(0) : errors.get(0);
                    if (cancelled.get()) failure = "Cancelled · " + failure;
                    fail(failure + (historyWarning ? " · History unavailable." : ""));
                } else if (historyWarning) fail("File saved. History unavailable.");
                else finish(new JSONObject(), cancelled.get() ? "Cancelled" : "Saved");
            });
        });
    }
    private String displayName(Uri uri, String fallback) {
        try (android.database.Cursor row = context.getContentResolver().query(uri,
                new String[]{MediaStore.Downloads.DISPLAY_NAME}, null, null, null)) {
            if (row != null && row.moveToFirst() && !row.isNull(0)) return row.getString(0);
        } catch (RuntimeException ignored) { }
        return fallback;
    }
    private void writeZip(File file, List<String> files) throws Exception {
        java.util.Set<String> used = new java.util.HashSet<>();
        try (java.util.zip.ZipOutputStream out = new java.util.zip.ZipOutputStream(new java.io.FileOutputStream(file))) {
            out.setLevel(0);
            for (String value : MediaFiles.unique(files)) {
                if (cancelled.get()) throw new InterruptedException();
                Uri uri = Uri.parse(value);
                try (android.database.Cursor row = context.getContentResolver().query(uri,
                        new String[]{MediaStore.Downloads.DISPLAY_NAME, MediaStore.Downloads.SIZE}, null, null, null);
                     java.io.InputStream src = context.getContentResolver().openInputStream(uri)) {
                    if (row == null || !row.moveToFirst() || src == null) throw new IOException();
                    out.putNextEntry(new java.util.zip.ZipEntry(MediaFiles.archiveName(row.getString(0), used)));
                    byte[] buf = new byte[65536];
                    int n;
                    long copied = 0;
                    while ((n = src.read(buf)) != -1) {
                        if (cancelled.get()) throw new InterruptedException();
                        out.write(buf, 0, n);
                        copied += n;
                    }
                    if (copied == 0 || copied != row.getLong(1) || copied != batch.savedSizes.getOrDefault(value, copied))
                        throw new IOException("Incomplete ZIP entry");
                    out.closeEntry();
                }
            }
        }
    }
    private Uri publish(File file, String mime) throws Exception {
        ContentValues values = new ContentValues();
        values.put(MediaStore.Downloads.DISPLAY_NAME, file.getName());
        if (cancelled.get()) throw new InterruptedException();
        values.put(MediaStore.Downloads.MIME_TYPE, mime);
        values.put(MediaStore.Downloads.RELATIVE_PATH, OUTPUT_FOLDER);
        values.put(MediaStore.Downloads.IS_PENDING, 1);
        Uri uri = context.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
        if (uri == null) throw new IOException("Cannot create download");
        try {
            if (!preferences.edit().putString("pending", uri.toString()).commit())
                throw new IOException("Cannot track pending download");
            long copied = 0;
            try (FileInputStream input = new FileInputStream(file);
                 OutputStream output = context.getContentResolver().openOutputStream(uri)) {
                if (output == null) throw new IOException("Cannot open download");
                byte[] buffer = new byte[65536];
                int count;
                while ((count = input.read(buffer)) != -1) {
                    if (cancelled.get()) throw new InterruptedException();
                    output.write(buffer, 0, count);
                    copied += count;
                }
            }
            try (android.os.ParcelFileDescriptor fd = context.getContentResolver().openFileDescriptor(uri, "r")) {
                if (fd == null || copied != file.length())
                    throw new IOException("Incomplete saved file");
                long stored = fd.getStatSize();
                if (stored < 0) {
                    try (java.io.InputStream input = context.getContentResolver().openInputStream(uri)) {
                        if (input == null) throw new IOException("Unreadable saved file");
                        stored = 0;
                        byte[] buffer = new byte[65536];
                        int n;
                        while ((n = input.read(buffer)) != -1) {
                            if (cancelled.get()) throw new InterruptedException();
                            stored += n;
                        }
                    }
                }
                if (stored != copied) throw new IOException("Incomplete saved file");
            }
            if (!mime.equals(context.getContentResolver().getType(uri))) throw new IOException("Wrong media type");
            if (cancelled.get()) throw new InterruptedException();
            values.clear(); values.put(MediaStore.Downloads.IS_PENDING, 0);
            if (context.getContentResolver().update(uri, values, null, null) != 1)
                throw new IOException("Cannot publish download");
            preferences.edit().remove("pending").commit();
            return uri;
        } catch (Exception e) {
            context.getContentResolver().delete(uri, null, null);
            preferences.edit().remove("pending").commit();
            throw e;
        }
    }
    private void cleanInterruptedDownload() {
        String pending = preferences.getString("pending", "");
        if (!pending.isEmpty()) {
            try {
                Uri uri = Uri.parse(pending);
                try (android.database.Cursor cursor = context.getContentResolver().query(uri,
                    new String[]{MediaStore.Downloads.IS_PENDING}, null, null, null)) {
                    if (cursor != null && cursor.moveToFirst() && cursor.getInt(0) == 1)
                        context.getContentResolver().delete(uri, null, null);
                }
                preferences.edit().remove("pending").apply();
            } catch (Exception ignored) { }
        }
        removeCache(new File(context.getCacheDir(), "downloads"));
    }
    private void removeCache(File file) {
        File[] children = file.listFiles();
        if (children != null) for (File child : children) removeCache(child);
        file.delete();
    }
    public JSONArray history() {
        try { return new JSONArray(preferences.getString("history", "[]")); }
        catch (Exception e) { return new JSONArray(); }
    }
    // Only the exact persisted download may be deleted, never a picker input or a collection.
    private boolean deleteOutput(JSONObject item) {
        String value = item.optString("uri");
        if (!value.matches("content://media/(external|external_primary)/downloads/[1-9][0-9]*")) return false;
        Uri uri = Uri.parse(value);
        String[] columns = {MediaStore.Downloads.DISPLAY_NAME, MediaStore.Downloads.SIZE,
            MediaStore.Downloads.RELATIVE_PATH, MediaStore.Downloads.OWNER_PACKAGE_NAME,
            MediaStore.Downloads.IS_PENDING, MediaStore.Downloads.MIME_TYPE};
        try {
            try (android.database.Cursor row = context.getContentResolver().query(uri, columns, null, null, null)) {
                if (row == null) return false;
                if (!row.moveToFirst()) return true; // Already removed outside Perch.
                if (!item.optString("name").equals(row.getString(0)) || item.optLong("bytes") <= 0
                        || item.optLong("bytes") != row.getLong(1)
                        || !(OUTPUT_FOLDER.equals(row.getString(2)) || (OUTPUT_FOLDER + "/").equals(row.getString(2)))
                        || !context.getPackageName().equals(row.getString(3)) || row.getInt(4) != 0
                        || !item.optString("mime").equals(row.getString(5))) return false;
            }
            return context.getContentResolver().delete(uri, null, null) == 1;
        } catch (RuntimeException denied) { return false; }
    }
    void deleteSaved(List<String> confirmed) {
        if (busy || confirmed.isEmpty()) return;
        java.util.Set<String> requested = new java.util.LinkedHashSet<>(confirmed);
        busy = deleting = true;
        deletionNotice = "";
        changed();
        worker.execute(() -> {
            JSONArray old = history(), keep = new JSONArray();
            java.util.Set<String> removed = new java.util.HashSet<>();
            for (int i = 0; i < old.length(); i++) {
                JSONObject item = old.optJSONObject(i);
                if (item == null) { keep.put(old.opt(i)); continue; }
                String uri = item.optString("uri");
                if (requested.contains(uri) && !removed.contains(uri) && deleteOutput(item)) removed.add(uri);
                if (!removed.contains(uri)) keep.put(item);
            }
            boolean recorded = removed.isEmpty() || preferences.edit().putString("history", keep.toString()).commit();
            main.post(() -> {
                for (Batch owner : new Batch[]{downloads, conversions}) {
                    owner.completed.values().removeAll(removed);
                    owner.selectedOutputs.retainAll(owner.completed.keySet());
                    owner.savedSizes.keySet().removeAll(removed);
                    if (removed.contains(owner.lastUri)) owner.lastUri = "";
                }
                busy = deleting = false;
                int failed = requested.size() - removed.size();
                if (!recorded) deletionNotice = "Could not save the updated history.";
                else if (failed > 0) deletionNotice = "Could not delete " + failed + ". Check the files in Downloads.";
                changed();
            });
        });
    }
    private void saveHistory(Uri uri, String name, String title, long bytes, String mime, boolean still) throws Exception {
        JSONArray next = new JSONArray();
        next.put(new JSONObject().put("uri", uri.toString()).put("name", name).put("title", title)
            .put("bytes", bytes).put("mime", mime).put("static", still).put("time", System.currentTimeMillis()));
        JSONArray previous = history();
        for (int i = 0; i < Math.min(previous.length(), 29); i++) next.put(previous.get(i));
        if (!preferences.edit().putString("history", next.toString()).commit()) throw new IOException("History unavailable");
    }
    public void cancel() {
        if (busy) { cancelled.set(true); batch.status = "Cancelling…"; changed(); }
    }
    private void finish(JSONObject result, String success) {
        busy = downloading = false; progress = -1;
        batch.error = result.has("error");
        batch.status = result.optBoolean("cancelled") ? "Cancelled" : result.optString("error", success);
        changed();
        if (!batch.error && !batch.status.isEmpty()) {
            Batch owner = batch;
            String expected = owner.status;
            main.postDelayed(() -> {
                if (owner.status.equals(expected) && (!busy || owner != batch)) { owner.status = ""; changed(); }
            }, 3000);
        }
    }
    private void fail(String message) {
        main.post(() -> {
            busy = downloading = false; batch.error = true; batch.status = message; progress = -1; changed();
        });
    }
    public void saveConnection(String proxy, Completion success, java.util.function.Consumer<String> failure) {
        worker.execute(() -> {
            try {
                bridge().callAttr("validate_connection", proxy, cookies());
                preferences.edit().putString("proxy", proxy.trim()).apply();
                main.post(success::done);
            } catch (Exception e) { main.post(() -> failure.accept("Check the proxy address or cookies file.")); }
        });
    }
    public final class ProgressSink {
        private boolean encoding;
        public void onStage(String message) {
            main.post(() -> { if (busy && !cancelled.get()) { batch.status = message; progress = -1; changed(); } });
        }
        public String encode(String source, String out, int edge, int fps, int limit, int duration) {
            encoding = true;
            onStage(stage + "Encoding GIF…");
            try {
                GifWriter.encode(source, out, edge, fps, limit, duration, this);
                return "";
            } catch (GifWriter.ExportError e) {
                return e.getMessage();
            } catch (GifWriter.WriteError | java.io.FileNotFoundException e) {
                return "Could not write GIF. Check free space.";
            } catch (OutOfMemoryError e) {
                return "Not enough memory. Try 320 px or MP4.";
            } catch (Exception e) {
                return fps == 0 ? "Cannot read this image. Save the original."
                                : "Video decode failed on this device. Save as MP4.";
            }
        }
        public boolean isCancelled() { return cancelled.get(); }
        public void onProgress(long done, long total) {
            long now = android.os.SystemClock.elapsedRealtime();
            if (now - lastProgress < 250 && done < total) return;
            lastProgress = now;
            int percent = total > 0 ? (int)Math.min(100, done * 100 / total) : -1;
            String text = stage + (encoding ? "GIF" : isLocal() ? "Converting" : "Downloading")
                + (total > 0 ? " · " + percent + "%" : "…");
            main.post(() -> {
                if (!busy || cancelled.get()) return;
                progress = percent; batch.status = text; changed();
                if (service != null) service.updateProgress(percent);
            });
        }
    }
}

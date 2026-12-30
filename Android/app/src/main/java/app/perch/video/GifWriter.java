package app.perch.video;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.media.MediaMetadataRetriever;
import java.io.*;
import java.util.Arrays;

/** Stream one frame at a time. Stable palette and ordered dithering avoid temporal noise. */
final class GifWriter {
    private static final int[] BAYER = {0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5};
    private final OutputStream out;
    private final int width, height;
    private final int[] pixels;
    private final byte[] indices;
    private final int[] touched = new int[4096];
    private final short[] dictionary = new short[4096 * 256];
    private final byte[] block = new byte[255];
    private int bits, count, used;

    static long sampleTime(int index, int count, int ms) {
        // Include a late transition even if it is shorter than a full output interval.
        // A 15 fps boundary is 66,666.667 us. Truncation can select the preceding frame.
        return index == count - 1 ? ms * 1000L - 1 : (index * 1000L * ms + count / 2) / count;
    }

    private static int metadataNumber(MediaMetadataRetriever reader, int key) {
        try { return Math.max(0, Integer.parseInt(reader.extractMetadata(key))); }
        catch (NumberFormatException invalid) { return 0; }
    }

    static void encode(String source, String dest, int edge, int fps, int limit, int duration,
                       AppController.ProgressSink sink) throws Exception {
        if (sink.isCancelled()) throw new InterruptedException();
        if (fps > 0) {
            if (duration <= 0) {
                MediaMetadataRetriever reader = new MediaMetadataRetriever();
                try {
                    reader.setDataSource(source);
                    duration = metadataNumber(reader, MediaMetadataRetriever.METADATA_KEY_DURATION);
                } finally { reader.release(); }
            }
            if (duration > limit * 1000) throw new ExportError("GIF limit is " + limit + " seconds. Save as MP4.");
            if (duration < 40) throw new ExportError("Video timing is too short or missing. Save as MP4.");
            try {
                animation(source, dest, edge, fps, duration, sink, true);
                return;
            } catch (InterruptedException | WriteError | ExportError e) {
                throw e;
            } catch (Exception primary) {
                if (sink.isCancelled()) throw new InterruptedException();
                android.util.Log.w("PerchGIF", "Sequential decoder failed: " + primary.getClass().getSimpleName());
                try {
                    animation(source, dest, edge, fps, duration, sink, false);
                } catch (NoChange e) {
                    if (primary instanceof NoChange)
                        throw new ExportError("No motion at this frame rate. Try 20 fps or MP4.");
                    throw new ExportError("Could not verify moving frames. Save as MP4.");
                }
                return;
            }
        }
        try (OutputStream out = new BufferedOutputStream(new FileOutputStream(dest))) {
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(source, opts);
            opts.inJustDecodeBounds = false;
            opts.inSampleSize = 1;
            while (Math.max(opts.outWidth,opts.outHeight) / opts.inSampleSize > edge * 2) opts.inSampleSize *= 2;
            Bitmap image = BitmapFactory.decodeFile(source, opts);
            if (image == null) throw new IOException("Image decode failed");
            GifWriter writer = new GifWriter(out, image.getWidth(), image.getHeight(), edge, false);
            writer.frame(image, 0);
            image.recycle();
            out.write(59);
        }
    }

    static final class ExportError extends IOException {
        ExportError(String message) { super(message); }
    }
    static final class WriteError extends IOException {
        WriteError(IOException cause) { super(cause); }
    }
    private static final class NoChange extends Exception {}

    private static void animation(String source, String dest, int edge, int fps, int ms,
                                  AppController.ProgressSink sink, boolean sequential) throws Exception {
        int count = Math.max(2, Math.round(ms * fps / 1000f));
        try (OutputStream out = new BufferedOutputStream(new FileOutputStream(dest))) {
            class Frames implements VideoFrames.Receiver {
                GifWriter writer;
                byte[] first;
                int previous;
                boolean motion;

                public void accept(Bitmap frame, int index) throws Exception {
                    if (sink.isCancelled()) throw new InterruptedException();
                    try {
                        if (writer == null) writer = new GifWriter(out, frame.getWidth(), frame.getHeight(), edge, true);
                        int end = (int)Math.round((index + 1) * (double)ms / count / 10);
                        writer.frame(frame, end - previous);
                        if (index == 0) first = writer.indices.clone();
                        else if (!motion) motion = !Arrays.equals(first, writer.indices);
                        previous = end;
                        sink.onProgress(index + 1, count);
                    } catch (IOException e) { throw new WriteError(e); }
                }
            }
            Frames frames = new Frames();
            if (sequential) {
                VideoFrames.read(source, edge, ms, count, sink, frames);
            } else {
                MediaMetadataRetriever reader = new MediaMetadataRetriever();
                try {
                    reader.setDataSource(source);
                    int w = metadataNumber(reader, MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH);
                    int h = metadataNumber(reader, MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT);
                    int size = w > 0 && h > 0 ? Math.min(edge, Math.max(w, h)) : edge;
                    for (int i = 0; i < count; i++) {
                        if (sink.isCancelled()) throw new InterruptedException();
                        long time = sampleTime(i, count, ms);
                        Bitmap frame = reader.getScaledFrameAtTime(time,
                            MediaMetadataRetriever.OPTION_CLOSEST, size, size);
                        if (frame == null && w > 0 && h > 0 && (long)w * h <= 2073600)
                            frame = reader.getFrameAtTime(time, MediaMetadataRetriever.OPTION_CLOSEST);
                        if (frame == null) throw new ExportError("Frame " + (i+1) + " could not be decoded. Save as MP4.");
                        try { frames.accept(frame, i); } finally { frame.recycle(); }
                    }
                } finally { reader.release(); }
            }
            if (!frames.motion) throw new NoChange();
            try { out.write(59); out.flush(); } catch (IOException e) { throw new WriteError(e); }
        }
    }

    private GifWriter(OutputStream out, int w, int h, int edge, boolean animate) throws IOException {
        this.out = out;
        float scale = Math.min(1f, edge / (float)Math.max(w,h));
        width = Math.max(1, Math.round(w * scale));
        height = Math.max(1, Math.round(h * scale));
        pixels = new int[width * height];
        indices = new byte[pixels.length];
        ascii("GIF89a"); word(width); word(height);
        out.write(247); word(0);
        for (int i = 0; i < 256; i++) {
            out.write(i < 252 ? (i / 42) * 51 : 0);
            out.write(i < 252 ? (i / 6 % 7) * 255 / 6 : 0);
            out.write(i < 252 ? (i % 6) * 51 : 0);
        }
        if (animate) {
            out.write(33); out.write(255); out.write(11); ascii("NETSCAPE2.0");
            out.write(3); out.write(1); word(0); out.write(0);
        }
    }
    private void ascii(String value) throws IOException { out.write(value.getBytes("US-ASCII")); }
    private void word(int value) throws IOException { out.write(value); out.write(value >> 8); }
    private int level(int channel, int max, int threshold) {
        return Math.min(max, (channel * max * 32 + (threshold * 2 + 1) * 255) / (255 * 32));
    }
    private void frame(Bitmap image, int delay) throws IOException {
        Bitmap scaled = Bitmap.createScaledBitmap(image, width, height, true);
        scaled.getPixels(pixels, 0, width, 0, 0, width, height);
        if (scaled != image) scaled.recycle();
        for (int i = 0; i < pixels.length; i++) {
            int c = pixels[i], threshold = BAYER[(i/width % 4)*4 + i%width % 4];
            indices[i] = (byte)((c >>> 24) < 128 ? 255 :
                level(c >> 16 & 255, 5, threshold)*42 + level(c >> 8 & 255, 6, threshold)*6 +
                level(c & 255, 5, threshold));
        }
        out.write(33); out.write(249); out.write(4); out.write(5);
        word(delay); out.write(255); out.write(0);
        out.write(44); word(0); word(0); word(width); word(height); out.write(0);
        out.write(8);
        Arrays.fill(dictionary, (short)0);
        int next = 258, size = 9, prefix = indices[0] & 255;
        code(256, size);
        for (int i = 1; i < indices.length; i++) {
            int color = indices[i] & 255, key = prefix * 256 + color;
            if (dictionary[key] != 0) { prefix = dictionary[key]; continue; }
            code(prefix, size);
            if (next == (1 << size) && size < 12) size++;
            if (next < 4096) { touched[next] = key; dictionary[key] = (short)next++; }
            else {
                code(256, size);
                for (int n = 258; n < next; n++) dictionary[touched[n]] = 0;
                size = 9; next = 258;
            }
            prefix = color;
        }
        code(prefix, size);
        if (next == (1 << size) && size < 12) size++;
        code(257, size);
        if (count > 0) emit(bits);
        bits = count = 0;
        flushBlock(); out.write(0);
    }
    private void code(int value, int size) throws IOException {
        bits |= value << count;
        count += size;
        while (count >= 8) {
            emit(bits); bits >>>= 8; count -= 8;
        }
    }
    private void emit(int value) throws IOException {
        block[used++] = (byte)value;
        if (used == block.length) flushBlock();
    }
    private void flushBlock() throws IOException {
        if (used == 0) return;
        out.write(used); out.write(block, 0, used); used = 0;
    }
}

package app.perch.video;

import android.graphics.Bitmap;
import android.graphics.Rect;
import android.media.Image;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.os.SystemClock;
import java.io.IOException;
import java.nio.ByteBuffer;

/** Decode in presentation order, keeping only the current scaled frame. */
final class VideoFrames {
    interface Receiver {
        void accept(Bitmap frame, int index) throws Exception;
    }
    interface TimedReceiver {
        void accept(Bitmap frame, long presentationUs) throws Exception;
    }

    private static MediaCodec decoder(String mime) throws IOException {
        for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (info.isEncoder() || !info.isSoftwareOnly()) continue;
            for (String type : info.getSupportedTypes())
                if (type.equalsIgnoreCase(mime)) return MediaCodec.createByCodecName(info.getName());
        }
        return MediaCodec.createDecoderByType(mime);
    }

    static void read(String path, int edge, int duration, int count,
                     AppController.ProgressSink sink, Receiver receiver) throws Exception {
        decode(path, edge, duration, count, sink, receiver, null);
    }

    /** Stream original timestamps for AVC transcodes without resampling the video. */
    static void readTimed(String path, int edge, int duration,
                          AppController.ProgressSink sink, TimedReceiver receiver) throws Exception {
        decode(path, edge, duration, 0, sink, null, receiver);
    }

    private static void decode(String path, int edge, int duration, int count,
                               AppController.ProgressSink sink, Receiver receiver,
                               TimedReceiver timed) throws Exception {
        MediaExtractor extractor = new MediaExtractor();
        MediaCodec codec = null;
        Bitmap current = null;
        try {
            extractor.setDataSource(path);
            int track = 0;
            while (track < extractor.getTrackCount() &&
                   !extractor.getTrackFormat(track).getString(MediaFormat.KEY_MIME).startsWith("video/")) track++;
            if (track == extractor.getTrackCount()) throw new IOException("Missing video track");
            extractor.selectTrack(track);
            MediaFormat format = extractor.getTrackFormat(track);
            if (format.getInteger(MediaFormat.KEY_ROTATION, 0) != 0) {
                if (timed == null) throw new IOException("Use rotated bitmap decoder");
                // Encoded frames stay in storage orientation. The muxer carries the display hint.
                format.setInteger(MediaFormat.KEY_ROTATION, 0);
            }
            codec = decoder(format.getString(MediaFormat.KEY_MIME));
            format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
            codec.configure(format, null, null, 0);
            codec.start();
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            boolean inputEnd = false, outputEnd = false;
            int next = 0, submitted = 0, decoded = 0;
            long origin = Long.MIN_VALUE, last = -1, deadline = SystemClock.elapsedRealtime() + 10000;
            while (!outputEnd) {
                if (sink.isCancelled()) throw new InterruptedException();
                if (SystemClock.elapsedRealtime() > deadline) throw new IOException("Decoder timeout");
                if (!inputEnd) {
                    int index = codec.dequeueInputBuffer(5000);
                    if (index >= 0) {
                        if (extractor.getSampleTrackIndex() >= 0 &&
                                (extractor.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_ENCRYPTED) != 0)
                            throw new GifWriter.ExportError("Protected video is unsupported.");
                        ByteBuffer buffer = codec.getInputBuffer(index);
                        int size = extractor.readSampleData(buffer, 0);
                        if (size < 0) {
                            codec.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            inputEnd = true;
                        } else {
                            codec.queueInputBuffer(index, 0, size, extractor.getSampleTime(), 0);
                            submitted++;
                            extractor.advance();
                        }
                    }
                }
                int index = codec.dequeueOutputBuffer(info, 5000);
                if (index < 0) continue;
                try {
                    outputEnd = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
                    if (info.size == 0 || (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0) continue;
                    decoded++;
                    if (origin == Long.MIN_VALUE) origin = info.presentationTimeUs;
                    long pts = info.presentationTimeUs - origin;
                    if (pts < last) throw new IOException("Out-of-order frames");
                    if (timed != null && pts >= duration * 1000L)
                        throw new IOException("Conflicting video timing.");
                    if (pts > duration * 1000L + 100000L)
                        throw new GifWriter.ExportError("Conflicting video timing. Save as MP4.");
                    // Hold the previous picture until the next presentation timestamp.
                    while (current != null && next < count && GifWriter.sampleTime(next, count, duration) < pts) {
                        if (sink.isCancelled()) throw new InterruptedException();
                        receiver.accept(current, next++);
                    }
                    last = pts;
                    try (Image image = codec.getOutputImage(index)) {
                        if (image == null || image.getPlanes().length != 3) throw new IOException("No YUV image");
                        if (current != null) current.recycle();
                        current = bitmap(image, codec.getOutputFormat(index), edge);
                    }
                    deadline = SystemClock.elapsedRealtime() + 10000;
                } finally {
                    codec.releaseOutputBuffer(index, false);
                }
                if (timed != null) {
                    timed.accept(current, origin + last);
                    deadline = SystemClock.elapsedRealtime() + 10000;
                }
            }
            if (current == null || decoded < submitted || decoded < 2) throw new IOException("Incomplete decode");
            while (next < count) {
                if (sink.isCancelled()) throw new InterruptedException();
                receiver.accept(current, next++);
            }
        } finally {
            if (current != null) current.recycle();
            extractor.release();
            if (codec != null) codec.release();
        }
    }

    private static int clamp(int v) { return Math.max(0, Math.min(255, v)); }

    private static Bitmap bitmap(Image image, MediaFormat format, int edge) {
        Rect crop = image.getCropRect();
        float scale = Math.min(1f, edge / (float)Math.max(crop.width(), crop.height()));
        int width = Math.max(1, Math.round(crop.width() * scale));
        int height = Math.max(1, Math.round(crop.height() * scale));
        Image.Plane[] planes = image.getPlanes();
        ByteBuffer[] data = new ByteBuffer[3];
        int[] row = new int[3], pixel = new int[3], base = new int[3];
        for (int i=0; i<3; i++) {
            data[i] = planes[i].getBuffer();
            row[i] = planes[i].getRowStride();
            pixel[i] = planes[i].getPixelStride();
        }
        boolean full = format.getInteger(MediaFormat.KEY_COLOR_RANGE, 0) == MediaFormat.COLOR_RANGE_FULL;
        boolean hd = format.getInteger(MediaFormat.KEY_COLOR_STANDARD, 0) == MediaFormat.COLOR_STANDARD_BT709;
        float rv = hd ? 1.5748f : 1.402f, gu = hd ? .1873f : .3441f;
        float gv = hd ? .4681f : .7141f, bu = hd ? 1.8556f : 1.772f;
        int[] rgb = new int[width * height];
        for (int y=0; y<height; y++) {
            int sy = crop.top + (2*y+1)*crop.height()/(2*height);
            for (int i=0; i<3; i++) base[i] = data[i].position() + (i==0 ? sy : sy/2)*row[i];
            for (int x=0; x<width; x++) {
                int sx = crop.left + (2*x+1)*crop.width()/(2*width);
                float l = data[0].get(base[0]+sx*pixel[0]) & 255;
                float u = (data[1].get(base[1]+sx/2*pixel[1]) & 255)-128;
                float v = (data[2].get(base[2]+sx/2*pixel[2]) & 255)-128;
                if (!full) { l = (l-16)*255/219; u *= 255f/224; v *= 255f/224; }
                rgb[y*width+x] = 0xff000000 | clamp(Math.round(l+rv*v))<<16 |
                    clamp(Math.round(l-gu*u-gv*v))<<8 | clamp(Math.round(l+bu*u));
            }
        }
        return Bitmap.createBitmap(rgb, width, height, Bitmap.Config.ARGB_8888);
    }
}

package app.perch.video;

import android.graphics.Bitmap;
import android.media.Image;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.os.SystemClock;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayDeque;
import java.util.Arrays;

/** Streaming AVC encoder for private staging files. The caller owns publication and cleanup. */
final class AvcWriter implements AutoCloseable {
    private final String output;
    private final int sourceWidth, sourceHeight, width, height;
    private final AppController.ProgressSink sink;
    private final int[] argb;
    private final byte[] yuv;
    private final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
    private final ArrayDeque<Long> timestamps = new ArrayDeque<>();
    private MediaCodec encoder;
    private MediaMuxer muxer;
    private int videoTrack = -1, audioTrack = -1, videoSamples, audioSamples;
    private long previousUs = -1, originUs = Long.MIN_VALUE, audioUs = -1;
    private boolean eos, fromGif, motion;
    private int[] first;
    private MediaExtractor audio;
    private MediaFormat audioFormat;
    private ByteBuffer aac;
    private int rotation;

    AvcWriter(String output, int width, int height, int edge, int bitrate,
              AppController.ProgressSink sink) throws Exception {
        this.output = output;
        this.sink = sink;
        sourceWidth = width;
        sourceHeight = height;
        check();
        if (width < 1 || height < 1 || edge < 16 || edge > 1920 || bitrate <= 0)
            throw new IOException("Invalid video dimensions or quality.");
        double scale = Math.max(16.0 / Math.min(width, height), Math.min(1.0, edge / (double)Math.max(width, height)));
        this.width = 2 * (int)Math.round(width * scale / 2);
        this.height = 2 * (int)Math.round(height * scale / 2);
        if (Math.max(this.width, this.height) > edge)
            throw new IOException("This aspect ratio is too narrow for MP4.");
        argb = new int[this.width * this.height];
        yuv = new byte[argb.length * 3 / 2];
        MediaFormat format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, this.width, this.height);
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
        format.setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT601_NTSC);
        format.setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED);
        format.setInteger(MediaFormat.KEY_BIT_RATE, bitrate);
        // Rate control needs a nominal rate. Actual sample times come from the input.
        format.setInteger(MediaFormat.KEY_FRAME_RATE, 30);
        format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2);
        format.setInteger(MediaFormat.KEY_MAX_B_FRAMES, 0);
        String name = new MediaCodecList(MediaCodecList.REGULAR_CODECS).findEncoderForFormat(format);
        if (name == null) throw new IOException("No compatible H.264 encoder. Try another size.");
        try {
            encoder = MediaCodec.createByCodecName(name);
            encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            encoder.start();
            muxer = new MediaMuxer(output, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
        } catch (Exception e) {
            close();
            throw new IOException("Cannot start the MP4 encoder. Try another size.", e);
        }
    }

    private void check() throws InterruptedException {
        if (sink.isCancelled()) throw new InterruptedException();
    }

    private static int white(byte channel, int alpha) {
        return 255 - ((255 - (channel & 255)) * alpha + 127) / 255;
    }

    static void rgbaToArgb(byte[] pixels, int width, int height, int[] dst,
                           int outWidth, int outHeight) throws IOException {
        if (pixels.length != 4L * width * height || dst.length != (long)outWidth * outHeight)
            throw new IOException("Incomplete GIF frame.");
        int k = 0;
        for (int y = 0; y < outHeight; y++) {
            int row = (2 * y + 1) * height / (2 * outHeight) * width;
            for (int x = 0; x < outWidth; x++) {
                int start = 4 * (row + (2 * x + 1) * width / (2 * outWidth));
                int alpha = pixels[start + 3] & 255;
                dst[k++] = 0xff000000 | white(pixels[start], alpha) << 16
                    | white(pixels[start + 1], alpha) << 8 | white(pixels[start + 2], alpha);
            }
        }
    }

    void rgba(byte[] pixels, long ptsUs) throws Exception {
        check();
        fromGif = true;
        rgbaToArgb(pixels, sourceWidth, sourceHeight, argb, width, height);
        if (!motion) {
            if (first == null) first = argb.clone();
            else if (!Arrays.equals(first, argb)) { motion = true; first = null; }
        }
        frame(ptsUs);
    }

    /** BT.601 limited-range planar YUV. Average each chroma block before subsampling. */
    static void toYuv(int[] rgb, byte[] data, int width, int height) {
        int u = width * height, v = u + u / 4;
        for (int y = 0; y < height; y += 2) {
            for (int x = 0; x < width; x += 2) {
                int sr = 0, sg = 0, sb = 0;
                for (int i = 0; i < 4; i++) {
                    int at = (y + i / 2) * width + x + i % 2;
                    int c = rgb[at], r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                    sr += r; sg += g; sb += b;
                    data[at] = (byte)(16 + ((66*r + 129*g + 25*b + 128) >> 8));
                }
                data[u++] = (byte)(128 + ((-38*sr - 74*sg + 112*sb + 512) >> 10));
                data[v++] = (byte)(128 + ((112*sr - 94*sg - 18*sb + 512) >> 10));
            }
        }
    }

    private void frame(long ptsUs) throws Exception {
        check();
        if ((previousUs < 0 && ptsUs != 0) || ptsUs <= previousUs)
            throw new IOException("Invalid frame timing.");
        int index = nextInput();
        try (Image image = encoder.getInputImage(index)) {
            if (image == null || image.getPlanes().length != 3)
                throw new IOException("This encoder does not accept YUV frames.");
            toYuv(argb, yuv, width, height);
            int base = 0;
            for (int p = 0; p < 3; p++) {
                Image.Plane plane = image.getPlanes()[p];
                ByteBuffer data = plane.getBuffer();
                int offset = data.position(), stride = plane.getPixelStride();
                int cols = p == 0 ? width : width / 2;
                for (int y = 0; y < (p == 0 ? height : height / 2); y++) {
                    int start = offset + y * plane.getRowStride();
                    if (stride == 1) {
                        data.position(start);
                        data.put(yuv, base, cols);
                    } else {
                        for (int x = 0; x < cols; x++) data.put(start + x * stride, yuv[base + x]);
                    }
                    base += cols;
                }
            }
        }
        if (timestamps.size() >= 128) throw new IOException("MP4 encoder stalled.");
        encoder.queueInputBuffer(index, 0, yuv.length, ptsUs, 0);
        timestamps.add(ptsUs);
        previousUs = ptsUs;
        while (drain(0)) check();
    }

    private int nextInput() throws Exception {
        long deadline = SystemClock.elapsedRealtime() + 10000;
        while (SystemClock.elapsedRealtime() < deadline) {
            check();
            int index = encoder.dequeueInputBuffer(5000);
            if (index >= 0) return index;
            drain(5000);
        }
        throw new IOException("MP4 encoder timed out.");
    }

    private boolean drain(long waitUs) throws Exception {
        int index = encoder.dequeueOutputBuffer(info, waitUs);
        if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
            if (videoTrack >= 0) throw new IOException("Unexpected video format change.");
            videoTrack = muxer.addTrack(encoder.getOutputFormat());
            if (audioFormat != null) audioTrack = muxer.addTrack(audioFormat);
            muxer.setOrientationHint(rotation);
            muxer.start();
            return true;
        }
        if (index < 0) return false;
        try {
            eos = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
            if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                ByteBuffer data = encoder.getOutputBuffer(index);
                if (data == null || videoTrack < 0 || timestamps.isEmpty() || timestamps.remove() != info.presentationTimeUs)
                    throw new IOException("MP4 encoder changed the frame timing.");
                copyAudioUntil(info.presentationTimeUs);
                // The muxer receives the end timestamp separately, including the last frame's delay.
                info.flags &= ~MediaCodec.BUFFER_FLAG_END_OF_STREAM;
                muxer.writeSampleData(videoTrack, data, info);
                videoSamples++;
            }
        } finally {
            encoder.releaseOutputBuffer(index, false);
        }
        return !eos;
    }

    private void copyAudioUntil(long untilUs) throws Exception {
        if (audio == null) return;
        MediaCodec.BufferInfo packet = new MediaCodec.BufferInfo();
        while (audio.getSampleTrackIndex() >= 0) {
            check();
            long pts = audio.getSampleTime() - originUs;
            if (pts > untilUs) break;
            if (pts <= audioUs || (audio.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_ENCRYPTED) != 0)
                throw new IOException("Cannot preserve this audio track.");
            aac.clear();
            long size = audio.getSampleSize();
            if (size < 1 || size > aac.capacity() || audio.readSampleData(aac, 0) != size)
                throw new IOException("Invalid AAC sample.");
            packet.set(0, (int)size, pts, MediaCodec.BUFFER_FLAG_KEY_FRAME);
            muxer.writeSampleData(audioTrack, aac, packet);
            audioSamples++;
            audioUs = pts;
            audio.advance();
        }
    }

    void finish(long endUs) throws Exception {
        check();
        if (previousUs < 0 || endUs <= previousUs) throw new IOException("Incomplete video timing.");
        if (fromGif && !motion) throw new IOException("No visible motion on a white background.");
        encoder.queueInputBuffer(nextInput(), 0, 0, endUs, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
        long deadline = SystemClock.elapsedRealtime() + 10000;
        while (!eos) {
            check();
            if (SystemClock.elapsedRealtime() > deadline) throw new IOException("MP4 encoder timed out.");
            if (drain(10000)) deadline = SystemClock.elapsedRealtime() + 10000;
        }
        if (videoSamples < 2 || !timestamps.isEmpty()) throw new IOException("Incomplete MP4 frames.");
        copyAudioUntil(Long.MAX_VALUE);
        if (audio != null && (audioSamples == 0 || audioUs > endUs + 100000))
            throw new IOException("Cannot preserve audio timing.");
        info.set(0, 0, endUs, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
        muxer.writeSampleData(videoTrack, ByteBuffer.allocateDirect(1), info);
        muxer.stop();
        close();
        check();
        verify(endUs);
    }

    private void verify(long endUs) throws Exception {
        MediaExtractor result = new MediaExtractor();
        try {
            result.setDataSource(output);
            if (result.getTrackCount() != (audioSamples > 0 ? 2 : 1)) throw new IOException("Missing MP4 track.");
            for (int i = 0; i < result.getTrackCount(); i++) {
                MediaFormat format = result.getTrackFormat(i);
                boolean video = i == videoTrack;
                String expected = video ? MediaFormat.MIMETYPE_VIDEO_AVC : MediaFormat.MIMETYPE_AUDIO_AAC;
                if (!expected.equals(format.getString(MediaFormat.KEY_MIME)))
                    throw new IOException("MP4 format mismatch.");
                if (video && (format.getInteger(MediaFormat.KEY_WIDTH) != width
                        || format.getInteger(MediaFormat.KEY_HEIGHT) != height
                        || format.getInteger(MediaFormat.KEY_ROTATION, 0) != rotation
                        || Math.abs(format.getLong(MediaFormat.KEY_DURATION) - endUs) > 2000))
                    throw new IOException("MP4 size or duration mismatch.");
                result.selectTrack(i);
            }
            long[] last = {-1, -1};
            int[] samples = new int[2];
            for (int track; (track = result.getSampleTrackIndex()) >= 0; result.advance()) {
                check();
                if (result.getSampleSize() < 1 || result.getSampleTime() <= last[track])
                    throw new IOException("Invalid MP4 sample.");
                last[track] = result.getSampleTime();
                samples[track]++;
            }
            if (samples[videoTrack] != videoSamples || Math.abs(last[videoTrack] - previousUs) > 2000
                    || (audioTrack >= 0 && (samples[audioTrack] != audioSamples
                        || Math.abs(last[audioTrack] - audioUs) > 2000)))
                throw new IOException("Missing or mistimed MP4 samples.");
        } finally {
            result.release();
        }
        if (fromGif) {
            // Reject animations which became a static image during chroma subsampling or compression.
            class Frames implements VideoFrames.TimedReceiver {
                Bitmap reference;
                boolean changed;
                int count;
                public void accept(Bitmap image, long ptsUs) {
                    if (count++ == 0) reference = image.copy(Bitmap.Config.ARGB_8888, false);
                    else if (!changed) changed = !reference.sameAs(image);
                }
            }
            Frames frames = new Frames();
            try {
                VideoFrames.readTimed(output, Math.max(width, height), (int)((endUs + 999) / 1000), sink, frames);
                if (!frames.changed || frames.count != videoSamples)
                    throw new IOException("Could not verify motion in the exported MP4.");
            } finally {
                if (frames.reference != null) frames.reference.recycle();
            }
        }
    }

    @Override public void close() {
        try {
            if (encoder != null) encoder.release();
        } finally {
            encoder = null;
            try {
                if (muxer != null) muxer.release();
            } finally { muxer = null; }
        }
    }

    static void compress(String source, String output, int edge, int bitrate, int durationMs,
                         AppController.ProgressSink sink) throws Exception {
        if (durationMs <= 0) throw new IOException("Missing video duration.");
        MediaExtractor input = new MediaExtractor();
        try {
            input.setDataSource(source);
            MediaFormat video = null;
            int audioIndex = -1;
            for (int i = 0; i < input.getTrackCount(); i++) {
                MediaFormat track = input.getTrackFormat(i);
                String type = track.getString(MediaFormat.KEY_MIME);
                if (type != null && type.startsWith("video/")) {
                    if (video != null) throw new IOException("Choose an MP4 with one video track.");
                    video = track;
                } else if (type != null && type.startsWith("audio/")) {
                    if (audioIndex != -1 || !MediaFormat.MIMETYPE_AUDIO_AAC.equals(type))
                        throw new IOException("Compression supports silent MP4 or one AAC track.");
                    audioIndex = i;
                } else {
                    throw new IOException("Unsupported extra track in this MP4.");
                }
            }
            if (video == null) throw new IOException("Missing video track.");
            int transfer = video.getInteger(MediaFormat.KEY_COLOR_TRANSFER, 0);
            if (transfer == MediaFormat.COLOR_TRANSFER_ST2084 || transfer == MediaFormat.COLOR_TRANSFER_HLG ||
                video.getInteger(MediaFormat.KEY_COLOR_STANDARD, 0) == MediaFormat.COLOR_STANDARD_BT2020)
                throw new IOException("Choose a standard-range video.");
            int width = video.getInteger(MediaFormat.KEY_WIDTH);
            int height = video.getInteger(MediaFormat.KEY_HEIGHT);
            try (AvcWriter writer = new AvcWriter(output, width, height, edge, bitrate, sink)) {
                writer.rotation = video.getInteger(MediaFormat.KEY_ROTATION, 0);
                if (audioIndex >= 0) {
                    writer.audioFormat = input.getTrackFormat(audioIndex);
                    input.selectTrack(audioIndex);
                    writer.audio = input;
                    writer.aac = ByteBuffer.allocateDirect(65536);
                }
                VideoFrames.readTimed(source, edge, durationMs, sink, (image, timestamp) -> {
                    if (writer.originUs == Long.MIN_VALUE) writer.originUs = timestamp;
                    long pts = timestamp - writer.originUs;
                    Bitmap scaled = Bitmap.createScaledBitmap(image, writer.width, writer.height, true);
                    try {
                        scaled.getPixels(writer.argb, 0, writer.width, 0, 0, writer.width, writer.height);
                    } finally {
                        if (scaled != image) scaled.recycle();
                    }
                    writer.frame(pts);
                    sink.onProgress(pts, durationMs * 1000L);
                });
                writer.finish(durationMs * 1000L);
            }
        } finally {
            input.release();
        }
    }
}

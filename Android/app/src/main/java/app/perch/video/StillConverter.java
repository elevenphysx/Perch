package app.perch.video;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorSpace;
import android.graphics.ImageDecoder;
import android.graphics.Rect;
import android.os.Build;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.UncheckedIOException;

/** Local still-image conversion. The caller publishes only verified staging files. */
final class StillConverter {
    private StillConverter() {}

    private static void check(AppController.ProgressSink sink) throws InterruptedException {
        if (sink.isCancelled()) throw new InterruptedException();
    }

    @SuppressWarnings("deprecation")
    private static Bitmap.CompressFormat format(String mime) throws IOException {
        switch (mime) {
            case "image/jpeg": return Bitmap.CompressFormat.JPEG;
            case "image/png": return Bitmap.CompressFormat.PNG;
            // On Android 10, WEBP with quality 100 explicitly selects lossless encoding.
            case "image/webp": return Build.VERSION.SDK_INT >= 30
                    ? Bitmap.CompressFormat.WEBP_LOSSLESS : Bitmap.CompressFormat.WEBP;
            default: throw new IOException("Unsupported image format.");
        }
    }

    private static Bitmap decode(File file, int edge, String expectedMime) throws IOException {
        try {
            // ImageDecoder applies embedded orientation and rejects partial images by default.
            return ImageDecoder.decodeBitmap(ImageDecoder.createSource(file), (decoder, info, source) -> {
                String mime = info.getMimeType();
                if (info.isAnimated() || !("image/jpeg".equals(mime) || "image/png".equals(mime)
                        || "image/webp".equals(mime)))
                    throw new UncheckedIOException(new IOException("Choose a still JPG, PNG or WebP."));
                if (expectedMime != null && !expectedMime.equals(mime))
                    throw new UncheckedIOException(new IOException("Image format verification failed."));
                int width = info.getSize().getWidth(), height = info.getSize().getHeight();
                if (width <= 0 || height <= 0 || (long) width * height > 64_000_000L)
                    throw new UncheckedIOException(new IOException("Image exceeds the 64 MP input limit."));
                int longest = Math.max(width, height);
                if (edge > 0 && longest > edge) {
                    width = Math.max(1, (int) Math.round((double) width * edge / longest));
                    height = Math.max(1, (int) Math.round((double) height * edge / longest));
                    decoder.setTargetSize(width, height);
                }
                if ((long) width * height > 12_000_000L || Math.max(width, height) > 16383)
                    throw new UncheckedIOException(new IOException("Choose a smaller output size."));
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                decoder.setTargetColorSpace(ColorSpace.get(ColorSpace.Named.SRGB));
            });
        } catch (UncheckedIOException e) {
            throw e.getCause();
        } catch (ImageDecoder.DecodeException | IllegalArgumentException e) {
            throw new IOException("Cannot decode this image.", e);
        }
    }

    static void convert(String source, String output, String mime, int edge, int quality,
                        AppController.ProgressSink sink) throws Exception {
        check(sink);
        Bitmap.CompressFormat format = format(mime);
        boolean jpeg = format == Bitmap.CompressFormat.JPEG;
        if (edge < 0 || edge > 4096 || (jpeg && (quality < 1 || quality > 100)))
            throw new IOException("Choose a valid size and quality.");
        File target = new File(output);
        if (!target.createNewFile()) throw new IOException("Choose a new output file.");
        Bitmap bitmap = null;
        boolean verified = false;
        try {
            bitmap = decode(new File(source), edge, null);
            check(sink);
            sink.onProgress(1, 4);
            int width = bitmap.getWidth(), height = bitmap.getHeight();
            if (jpeg && bitmap.hasAlpha()) {
                Bitmap original = bitmap;
                bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
                try {
                    Canvas canvas = new Canvas(bitmap);
                    canvas.drawColor(Color.WHITE);
                    canvas.drawBitmap(original, null, new Rect(0, 0, width, height), null);
                } finally {
                    original.recycle();
                }
            }
            check(sink);
            sink.onProgress(2, 4);
            try (FileOutputStream out = new FileOutputStream(target)) {
                int effort = !jpeg && Build.VERSION.SDK_INT >= 30 ? 70 : 100;
                boolean encoded = bitmap.compress(format, jpeg ? quality : effort, out);
                check(sink);
                if (!encoded) throw new IOException("Cannot encode this image. Check free space.");
            }
            bitmap.recycle();
            bitmap = null;
            sink.onProgress(3, 4);
            check(sink);
            bitmap = decode(target, 0, mime);
            if (bitmap.getWidth() != width || bitmap.getHeight() != height)
                throw new IOException("Image dimensions changed during export.");
            check(sink);
            sink.onProgress(4, 4);
            check(sink);
            verified = true;
        } catch (OutOfMemoryError e) {
            throw new IOException("Not enough memory. Choose a smaller size.", e);
        } finally {
            if (bitmap != null) bitmap.recycle();
            if (!verified) target.delete();
        }
    }
}

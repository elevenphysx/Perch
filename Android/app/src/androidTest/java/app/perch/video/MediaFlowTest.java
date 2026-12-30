package app.perch.video;

import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.EditText;
import androidx.test.core.app.ActivityScenario;
import androidx.test.platform.app.InstrumentationRegistry;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.junit.Test;
import static org.junit.Assert.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;

public class MediaFlowTest {
    private final Instrumentation runner = InstrumentationRegistry.getInstrumentation();
    private final Context context = runner.getTargetContext();
    private final AppController c = ((PerchApplication)context.getApplicationContext()).controller();
    private void waitIdle() {
        AtomicBoolean busy = new AtomicBoolean(true);
        for (int i = 0; i < 600 && busy.get(); i++) {
            SystemClock.sleep(100);
            runner.runOnMainSync(() -> busy.set(c.busy));
        }
        assertFalse("Timeout " + c.batch.status, busy.get());
        runner.waitForIdleSync();
    }
    private void chooseProbe() throws Exception {
        for (int i = 0; i < 35; i++) {
            SystemClock.sleep(250);
            AccessibilityNodeInfo top = runner.getUiAutomation().getRootInActiveWindow();
            if (top == null) continue;
            List<AccessibilityNodeInfo> nodes = top.findAccessibilityNodeInfosByText("Perch Probe");
            if (nodes.isEmpty()) continue;
            SystemClock.sleep(750);
            try (OutputStream out = new FileOutputStream(new File(context.getExternalFilesDir(null), "Chooser.png"))) {
                runner.getUiAutomation().takeScreenshot().compress(android.graphics.Bitmap.CompressFormat.PNG, 100, out);
            }
            top = runner.getUiAutomation().getRootInActiveWindow();
            if (top == null) continue;
            nodes = top.findAccessibilityNodeInfosByText("Perch Probe");
            if (nodes.isEmpty()) continue;
            AccessibilityNodeInfo node = nodes.get(0);
            while (node != null && !node.isClickable()) node = node.getParent();
            if (node == null) continue;
            assertTrue(node.performAction(AccessibilityNodeInfo.ACTION_CLICK));
            SystemClock.sleep(1200);
            return;
        }
        fail("Probe not shown by chooser");
    }
    private void copy(String name, File target) throws Exception {
        try (InputStream in = runner.getContext().getAssets().open(name);
             OutputStream out = new FileOutputStream(target)) { in.transferTo(out); }
    }
    @Test public void postExport() throws Exception {
        String phase = InstrumentationRegistry.getArguments().getString("phase", "");
        org.junit.Assume.assumeTrue(phase.equals("replay") || phase.equals("public"));
        String link = InstrumentationRegistry.getArguments().getString("url");
        File base = new File(context.getCacheDir(), "replay");
        base.mkdirs();
        if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
        Python py = Python.getInstance();
        if (phase.equals("replay")) {
            for (String name : new String[]{"fixture.py","Post.mp4","parsed.json","Thumb.jpg"}) copy(name,new File(base,name));
            py.getModule("sys").get("path").callAttr("insert", 0, base.getAbsolutePath());
            py.getModule("fixture").callAttr("replay", base.getAbsolutePath());
        }
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(a -> {
                ((EditText)a.findViewById(R.id.post_link)).setText(link);
                a.findViewById(R.id.find_video).performClick();
            });
            waitIdle();
            assertEquals(c.batch.status, 1, c.batch.videos.length());
            assertEquals("animated_gif", c.batch.videos.getJSONObject(0).getString("kind"));
            assertEquals("standard", c.batch.videos.getJSONObject(0).getJSONArray("formats").getJSONObject(c.batch.qualityIndex).getString("id"));
            scenario.onActivity(a -> {
                new AppFlowTest().screenshot(a, "Post");
                a.findViewById(R.id.download_video).performClick();
            });
            waitIdle();
            scenario.onActivity(a -> new AppFlowTest().screenshot(a, "Result"));
            assertEquals(c.batch.status, 1, c.batch.completed.size());
            Uri uri = Uri.parse(c.batch.lastUri);
            assertEquals("image/gif",context.getContentResolver().getType(uri));
            assertTrue(android.graphics.ImageDecoder.decodeDrawable(android.graphics.ImageDecoder.createSource(
                context.getContentResolver(), uri)) instanceof android.graphics.drawable.AnimatedImageDrawable);
        } finally { if (phase.equals("replay")) py.getModule("fixture").callAttr("stop"); }
    }
    @Test public void timingAndFailures() throws Exception {
        org.junit.Assume.assumeTrue("isolated".equals(InstrumentationRegistry.getArguments().getString("phase")));
        File base = context.getCacheDir();
        File clip = new File(base, "Variable.mp4");
        File gif = new File(base, "Variable.gif");
        copy("Variable.mp4", clip);
        AppController.ProgressSink sink = c.new ProgressSink();
        String result = sink.encode(clip.getPath(), gif.getPath(), 480, 15, 30, 4550);
        assertEquals("", result);
        assertTrue(android.graphics.ImageDecoder.decodeDrawable(android.graphics.ImageDecoder.createSource(gif))
                   instanceof android.graphics.drawable.AnimatedImageDrawable);
        try (OutputStream out = new FileOutputStream(new File(context.getExternalFilesDir(null), "Timing.gif"))) {
            java.nio.file.Files.copy(gif.toPath(), out);
        }
        assertTrue(sink.encode(clip.getPath(), gif.getPath(), 480, 15, 30, 31000).contains("30 seconds"));
        copy("Frozen.mp4", clip);
        assertTrue(sink.encode(clip.getPath(), gif.getPath(), 480, 15, 30, 600).contains("No motion"));
        gif.delete();
        clip.delete();
    }

    @Test public void offlineBatch() throws Exception {
        org.junit.Assume.assumeTrue("isolated".equals(InstrumentationRegistry.getArguments().getString("phase")));
        File base = new File(context.getCacheDir(), "synthetic");
        base.mkdirs();
        File retry = new File(base, "Retry.mp4");
        retry.delete();
        for (String name : new String[]{"fixture.py","Motion.mp4","Original.gif","Still.png"}) copy(name, new File(base,name));
        if (!Python.isStarted()) Python.start(new AndroidPlatform(context));
        Python py = Python.getInstance();
        py.getModule("sys").get("path").callAttr("insert", 0, base.getAbsolutePath());
        py.getModule("fixture").callAttr("start", base.getAbsolutePath());
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(a -> {
                ((EditText)a.findViewById(R.id.post_link)).setText("https://x.com/test/status/100\nhttps://twitter.com/test/status/101");
                a.findViewById(R.id.find_video).performClick();
            });
            waitIdle();
            assertEquals(c.batch.status, 5, c.batch.videos.length());
            scenario.recreate();
            scenario.onActivity(a -> {
                assertEquals(Collections.singleton(0), c.batch.selection);
                a.findViewById(R.id.select_all).performClick();
                assertEquals(new TreeSet<>(Arrays.asList(0,1,2,3,4)), c.batch.selection);
                a.findViewById(R.id.select_all).performClick();
                assertTrue(c.batch.selection.isEmpty());
                assertFalse(a.findViewById(R.id.download_video).isEnabled());
                a.findViewById(R.id.select_all).performClick();
                assertEquals(5, c.batch.selection.size());
                assertTrue(a.findViewById(R.id.download_video) instanceof android.widget.ImageButton);
                assertEquals("Download 5 files",a.findViewById(R.id.download_video).getContentDescription());
                assertFalse(a.findViewById(R.id.share_current).isShown());
                new AppFlowTest().screenshot(a, "Batch");
                a.findViewById(R.id.download_video).performClick();
                c.cancel();
            });
            waitIdle();
            assertEquals(0, c.batch.completed.size());
            scenario.onActivity(a -> a.findViewById(R.id.download_video).performClick());
            waitIdle();
            assertEquals(c.batch.status, 4, c.batch.completed.size());
            assertEquals(Collections.singleton(1), c.batch.selection);
            scenario.onActivity(a -> {
                assertTrue(a.findViewById(R.id.download_video).isShown());
                assertEquals("Download 1 file",a.findViewById(R.id.download_video).getContentDescription());
                assertTrue(a.findViewById(R.id.share_current).isShown());
                assertEquals("Share 4 files",a.findViewById(R.id.share_current).getContentDescription());
            });
            String first = c.batch.completed.get(0);
            copy("Variable.mp4", retry);
            scenario.onActivity(a -> a.findViewById(R.id.download_video).performClick());
            waitIdle();
            assertEquals(c.batch.status, 5, c.batch.completed.size());
            assertEquals(first, c.batch.completed.get(0));
            String[] types = {"image/gif","image/gif","image/png","video/mp4","image/gif"};
            for (int i=0; i<5; i++) {
                Uri uri = Uri.parse(c.batch.completed.get(i));
                assertEquals(types[i], context.getContentResolver().getType(uri));
                try (android.database.Cursor row = context.getContentResolver().query(uri, new String[]{"relative_path","is_pending"}, null,null,null)) {
                    assertTrue(row.moveToFirst()); assertEquals("Download/Perch/",row.getString(0)); assertEquals(0,row.getInt(1));
                }
            }
            scenario.onActivity(a -> { new AppFlowTest().screenshot(a, "Saved"); c.requestZip(); });
            waitIdle();
            assertEquals(c.batch.status, "application/zip", context.getContentResolver().getType(Uri.parse(c.batch.lastUri)));
            scenario.onActivity(a -> {
                assertEquals(first, c.currentUri());
                assertFalse(a.findViewById(R.id.delete_selected).isShown());
                assertEquals("5 selected", ((android.widget.TextView)a.findViewById(R.id.selection_count)).getText().toString());
                a.findViewById(R.id.select_all).performClick();
                assertFalse(a.findViewById(R.id.share_current).isShown());
                c.batch.check(0,true);
                a.changed();
                assertEquals("Share 1 file",a.findViewById(R.id.share_current).getContentDescription());
                assertEquals(Collections.singletonList(first),c.batch.selectedFiles());
                assertTrue(a.findViewById(R.id.share_current).isShown());
                assertTrue(a.findViewById(R.id.share_current).performClick());
            });
            chooseProbe();
            scenario.onActivity(a -> { c.batch.qualities.put(2,1); c.batch.selection.add(2); c.requestDownload(); });
            waitIdle();
            assertEquals(c.batch.status, "image/gif", context.getContentResolver().getType(Uri.parse(c.batch.completed.get(2))));
            assertTrue(c.history().getJSONObject(0).getBoolean("static"));
            assertEquals(c.batch.completed.get(2), c.history().getJSONObject(0).getString("uri"));
            assertEquals(first, c.batch.lastUri);
            assertEquals(c.batch.status, "image/gif", context.getContentResolver().getType(Uri.parse(c.batch.lastUri)));
            ArrayList<String> files = new ArrayList<>(new ArrayList<>(c.batch.completed.values()).subList(0,2));
            scenario.onActivity(a -> {
                c.batch.check(2,false);
                c.batch.check(1,true);
                a.changed();
                assertEquals(files,c.batch.selectedFiles());
                assertFalse(a.findViewById(R.id.delete_selected).isShown());
                assertEquals("2 selected", ((android.widget.TextView)a.findViewById(R.id.selection_count)).getText().toString());
                assertTrue(a.findViewById(R.id.share_current).performClick());
            });
            chooseProbe();
        } finally { py.getModule("fixture").callAttr("stop"); }
    }
}

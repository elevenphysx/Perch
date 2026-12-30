package app.perch.video;

import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.TextView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.atomic.AtomicBoolean;

@RunWith(AndroidJUnit4.class)
public class AppFlowTest {
    private Context context() { return InstrumentationRegistry.getInstrumentation().getTargetContext(); }
    private AppController controller() { return ((PerchApplication)context().getApplicationContext()).controller(); }
    private void waitForJob() {
        long deadline = SystemClock.elapsedRealtime() + 120000;
        AtomicBoolean busy = new AtomicBoolean(true);
        while (busy.get() && SystemClock.elapsedRealtime() < deadline) {
            InstrumentationRegistry.getInstrumentation().runOnMainSync(() -> busy.set(controller().busy));
            SystemClock.sleep(100);
        }
        assertFalse("Job exceeded two minutes", busy.get());
    }
    void screenshot(MainActivity activity, String name) {
        try {
            View view = activity.getWindow().getDecorView();
            Bitmap bitmap = Bitmap.createBitmap(view.getWidth(), view.getHeight(), Bitmap.Config.ARGB_8888);
            view.draw(new Canvas(bitmap));
            File folder = new File(context().getExternalFilesDir(null), "Verification"); folder.mkdirs();
            try (FileOutputStream file = new FileOutputStream(new File(folder, name + ".png"))) {
                assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG, 100, file));
            }
        } catch (Exception e) { throw new AssertionError(e); }
    }
    @Test public void emptyScreenAndInvalidLink() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                EditText input = activity.findViewById(R.id.post_link); input.setText("");
                assertTrue(activity.findViewById(R.id.paste_links) instanceof android.widget.ImageButton);
                assertFalse(activity.findViewById(R.id.download_video).isShown());
                assertEquals(View.GONE, activity.findViewById(R.id.job_status).getVisibility());
            });
            SystemClock.sleep(500);
            scenario.onActivity(activity -> {
                screenshot(activity, "Home");
                ((EditText)activity.findViewById(R.id.post_link)).setText("https://example.com");
                activity.findViewById(R.id.find_video).performClick();
            });
            waitForJob();
            scenario.onActivity(activity -> {
                assertTrue(controller().batch.error);
                assertTrue(activity.findViewById(R.id.find_video).isEnabled());
                assertEquals(0, controller().batch.videos.length());
            });
        }
    }
    @Test public void shareAndCancelSurviveRecreation() {
        Intent share = new Intent(context(), MainActivity.class).setAction(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, "A video https://x.com/test/status/123");
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(share)) {
            scenario.onActivity(activity -> {
                assertTrue(((EditText)activity.findViewById(R.id.post_link)).getText().toString().startsWith("https://x.com/"));
                activity.findViewById(R.id.find_video).performClick();
                controller().cancel();
            });
            scenario.recreate(); waitForJob();
            scenario.onActivity(activity -> {
                assertFalse(controller().busy); assertFalse(controller().batch.error);
                assertTrue(activity.findViewById(R.id.find_video).isEnabled());
            });
        }
    }
    @Test public void liveParseDownloadAndMediaStore() throws Exception {
        String url = InstrumentationRegistry.getArguments().getString("videoUrl", "");
        org.junit.Assume.assumeTrue(!url.isEmpty());
        String priorHistory = controller().preferences.getString("history", "[]");
        String[] created = {""};
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                ((EditText)activity.findViewById(R.id.post_link)).setText(url);
                activity.findViewById(R.id.find_video).performClick();
            });
            waitForJob();
            scenario.onActivity(activity -> {
                assertFalse(controller().batch.status, controller().batch.error);
                assertTrue("Public post must contain a video", controller().batch.videos.length() > 0);
                assertTrue(controller().batch.videos.optJSONObject(0).optJSONArray("formats").length() > 0);
                screenshot(activity, "Parsed Video");
            });
            scenario.recreate();
            scenario.onActivity(activity -> activity.findViewById(R.id.download_video).performClick());
            scenario.moveToState(androidx.lifecycle.Lifecycle.State.CREATED);
            waitForJob();
            scenario.moveToState(androidx.lifecycle.Lifecycle.State.RESUMED);
            scenario.onActivity(activity -> {
                assertFalse(controller().batch.status, controller().batch.error);
                assertFalse(controller().batch.lastUri.isEmpty()); created[0] = controller().batch.lastUri;
                assertTrue(controller().history().length() > 0);
                screenshot(activity, "Saved Video");
            });
            try (MediaMetadataRetriever media = new MediaMetadataRetriever()) {
                media.setDataSource(context(), Uri.parse(created[0]));
                assertTrue(Integer.parseInt(media.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)) > 0);
                assertEquals("yes", media.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO));
                assertTrue(Long.parseLong(media.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)) > 0);
            }
            try (android.database.Cursor cursor = context().getContentResolver().query(Uri.parse(created[0]),
                new String[]{"is_pending", "relative_path", "_size"}, null, null, null)) {
                assertTrue(cursor.moveToFirst()); assertEquals(0, cursor.getInt(0));
                assertEquals("Download/Perch/", cursor.getString(1)); assertTrue(cursor.getLong(2) > 0);
            }
        } finally {
            if (!created[0].isEmpty()) context().getContentResolver().delete(Uri.parse(created[0]), null, null);
            controller().preferences.edit().putString("history", priorHistory).apply();
        }
    }
}

package app.perch.video;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class MainActivity extends Activity implements AppController.Listener {
    private static final int BG = 0xfffaf9f5, INK = 0xff252d29, GREEN = 0xff245237, MUTED = 0xff68736a;
    private AppController controller;
    private LinearLayout root, home, saved, result, completed;
    private EditText input;
    private Button find, paste, cancel, download, settings, homeTab, savedTab;
    private Button convertTab, pick;
    private LinearLayout linkRow;
    private TextView formatNote;
    private static final int PICK_MEDIA = 11;
    private TextView status, cookieLabel;
    private ProgressBar progress;
    private JSONArray renderedVideos;
    private int renderedIndex = -1;
    private boolean editing, showSaved;
    private Spinner videoChoice, qualityChoice;
    private Button chooseBatch, zipButton, shareBatch, shareCurrent, openLast;
    private final java.util.LinkedHashSet<String> marked = new java.util.LinkedHashSet<>();
    private boolean sharing;
    private String historySnapshot = "";

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        controller = ((PerchApplication)getApplication()).controller();
        showSaved = state != null && state.getBoolean("saved");
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        root = column(); root.setBackgroundColor(BG);
        root.setPadding(dp(24), dp(12), dp(24), dp(16));
        setContentView(root);
        if (android.os.Build.VERSION.SDK_INT >= 30) {
        getWindow().setDecorFitsSystemWindows(false);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
            view.setPadding(dp(24) + bars.left, dp(12) + bars.top, dp(24) + bars.right, dp(16) + bars.bottom);
            return WindowInsets.CONSUMED;
        });
        root.requestApplyInsets();
        }
        LinearLayout header = row();
        ImageView logo = new ImageView(this); logo.setImageResource(R.drawable.perch);
        header.addView(logo, new LinearLayout.LayoutParams(dp(32), dp(32)));
        TextView brand = text("Perch", 28, INK); brand.setTypeface(null, Typeface.BOLD);
        LinearLayout.LayoutParams brandParams = new LinearLayout.LayoutParams(0, -2, 1); brandParams.leftMargin = dp(10);
        header.addView(brand, brandParams);
        settings = button("⋯", false); settings.setTextSize(26); settings.setContentDescription("Connection settings");
        settings.setPadding(0, 0, 0, 0);
        settings.setOnClickListener(v -> connection()); header.addView(settings, new LinearLayout.LayoutParams(dp(48), dp(48)));
        root.addView(header);
        LinearLayout tabs = row(); tabs.setPadding(0, dp(22), 0, dp(16));
        homeTab = button("Download", false); savedTab = button("Saved", false);
        convertTab = button("Convert", false); convertTab.setId(R.id.convert_tab);
        for (Button tab : new Button[]{homeTab, convertTab, savedTab}) tab.setPadding(dp(3), 0, dp(3), 0);
        tabs.addView(homeTab, new LinearLayout.LayoutParams(0, dp(46), 1));
        tabs.addView(convertTab, new LinearLayout.LayoutParams(0, dp(46), 1));
        tabs.addView(savedTab, new LinearLayout.LayoutParams(0, dp(46), 1));
        homeTab.setOnClickListener(v -> mode(false)); savedTab.setOnClickListener(v -> navigate(true));
        convertTab.setOnClickListener(v -> mode(true));
        root.addView(tabs);
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true); scroll.setClipToPadding(false);
        LinearLayout pages = column(); home = column(); saved = column(); pages.addView(home); pages.addView(saved);
        scroll.addView(pages); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        buildHome();
        if (state == null) acceptShare(getIntent());
        navigate(showSaved);
    }
    @Override protected void onStart() { super.onStart(); controller.listen(this); }
    @Override protected void onStop() { controller.unlisten(this); super.onStop(); }
    @Override protected void onSaveInstanceState(Bundle state) {
        state.putBoolean("saved", showSaved); super.onSaveInstanceState(state);
    }
    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); setIntent(intent); acceptShare(intent); }
    private void acceptShare(Intent intent) {
        if (!(Intent.ACTION_SEND.equals(intent.getAction()) ||
                Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction()))) return;
        if (controller.busy) {
            Toast.makeText(this, "Share the link again after the current job finishes.", Toast.LENGTH_SHORT).show();
            return;
        }
        ArrayList<String> parts = new ArrayList<>();
        Object text = intent.getExtras() == null ? null : intent.getExtras().get(Intent.EXTRA_TEXT);
        if (text instanceof CharSequence) parts.add(text.toString());
        if (text instanceof ArrayList<?>) for (Object value : (ArrayList<?>)text)
            if (value instanceof CharSequence) parts.add(value.toString());
        if (intent.getClipData() != null) {
            for (int i = 0; i < intent.getClipData().getItemCount(); i++) {
                CharSequence part = intent.getClipData().getItemAt(i).getText();
                if (part != null) parts.add(part.toString());
            }
        }
        Matcher match = Pattern.compile("https?://(?:www\\.|mobile\\.)?(?:x\\.com|twitter\\.com)/[^\\s<>]+", Pattern.CASE_INSENSITIVE).matcher(String.join(" ", parts));
        java.util.LinkedHashSet<String> urls = new java.util.LinkedHashSet<>();
        while (match.find()) urls.add(match.group().replaceAll("[).,]+$", ""));
        if (!urls.isEmpty()) { mode(false); input.setText(String.join(" ", urls)); }
    }
    private void buildHome() {
        linkRow = row();
        input = new EditText(this); input.setId(R.id.post_link); input.setTextSize(15); input.setSingleLine(true);
        // The retained controller owns this value. Android's view restoration would
        // trigger the editor callback and invalidate a successfully parsed result.
        input.setSaveEnabled(false);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setTextColor(INK); input.setHintTextColor(MUTED); input.setHint("X or Twitter link");
        input.setPadding(dp(14), 0, dp(10), 0); input.setBackground(shape(Color.WHITE, 0xffcbd5c7));
        input.setText(controller.link); input.setSelectAllOnFocus(false);
        input.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_GO);
        input.setOnEditorActionListener((v, action, event) -> { findVideo(); return true; });
        linkRow.addView(input, new LinearLayout.LayoutParams(0, dp(54), 1));
        paste = button("Paste", false); paste.setOnClickListener(v -> {
            ClipboardManager clipboard = getSystemService(ClipboardManager.class);
            ClipData data = clipboard.getPrimaryClip();
            if (data != null && data.getItemCount() > 0) {
                ArrayList<String> parts = new ArrayList<>();
                for (int i = 0; i < data.getItemCount(); i++) {
                    ClipData.Item item = data.getItemAt(i);
                    if (item.getText() != null) parts.add(item.getText().toString());
                    else if (item.getUri() != null && "https".equals(item.getUri().getScheme()))
                        parts.add(item.getUri().toString());
                }
                if (!parts.isEmpty()) {
                    input.setText(String.join(" ", parts).trim().replace('\n', ' '));
                    input.setSelection(input.length());
                }
            }
        });
        linkRow.addView(paste, new LinearLayout.LayoutParams(dp(68), dp(54))); home.addView(linkRow);
        find = button("Find media", true); find.setId(R.id.find_video); find.setOnClickListener(v -> findVideo());
        LinearLayout.LayoutParams findParams = new LinearLayout.LayoutParams(-1, dp(50)); findParams.topMargin = dp(12);
        home.addView(find, findParams);
        pick = button("Choose files", true); pick.setId(R.id.pick_media);
        pick.setOnClickListener(v -> chooseLocal());
        home.addView(pick, new LinearLayout.LayoutParams(-1, dp(50)));
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal); progress.setMax(100);
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(GREEN));
        LinearLayout.LayoutParams progressParams = new LinearLayout.LayoutParams(-1, dp(4)); progressParams.topMargin = dp(20);
        home.addView(progress, progressParams);
        LinearLayout stateRow = row();
        status = text("", 13, MUTED); status.setId(R.id.job_status);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        stateRow.addView(status, new LinearLayout.LayoutParams(0, -2, 1));
        cancel = button("Cancel", false); cancel.setOnClickListener(v -> controller.cancel()); stateRow.addView(cancel);
        home.addView(stateRow);
        result = column(); result.setPadding(0, dp(16), 0, dp(20)); home.addView(result);
        input.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) { }
            public void onTextChanged(CharSequence s, int start, int before, int count) { if (!editing) controller.editLink(s.toString()); }
            public void afterTextChanged(Editable s) { }
        });
    }
    private void findVideo() {
        ((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(input.getWindowToken(), 0);
        input.clearFocus(); controller.parse();
    }
    private void chooseLocal() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType("*/*").putExtra(Intent.EXTRA_LOCAL_ONLY, true).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
            .putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"video/mp4", "image/gif", "image/jpeg", "image/png", "image/webp"});
        try { startActivityForResult(intent, PICK_MEDIA); }
        catch (android.content.ActivityNotFoundException e) {
            Toast.makeText(this, "No file picker available.", Toast.LENGTH_SHORT).show();
        }
    }
    private void mode(boolean local) {
        if (local) ((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(input.getWindowToken(), 0);
        controller.switchMode(local);
        navigate(false);
    }
    private void navigate(boolean savedPage) {
        showSaved = savedPage; home.setVisibility(savedPage ? View.GONE : View.VISIBLE); saved.setVisibility(savedPage ? View.VISIBLE : View.GONE);
        boolean local = controller.isLocal();
        linkRow.setVisibility(local ? View.GONE : View.VISIBLE);
        find.setVisibility(local ? View.GONE : View.VISIBLE);
        pick.setVisibility(local ? View.VISIBLE : View.GONE);
        homeTab.setBackground(shape(!savedPage && !local ? 0xffdfe9dd : BG, 0));
        convertTab.setBackground(shape(!savedPage && local ? 0xffdfe9dd : BG, 0));
        savedTab.setBackground(shape(savedPage ? 0xffdfe9dd : BG, 0));
        if (savedPage) renderHistory();
    }
    @Override public void changed() {
        boolean local = controller.isLocal();
        convertTab.setEnabled(!controller.busy || local);
        homeTab.setEnabled(!controller.busy || !local);
        pick.setEnabled(!controller.busy);
        boolean empty = controller.batch.videos.length() == 0;
        pick.setText(empty ? "Choose files" : "Change files");
        pick.setTextColor(empty ? Color.WHITE : GREEN);
        pick.setBackground(shape(empty ? GREEN : Color.WHITE, empty ? 0 : 0xffcbd5c7));
        input.setEnabled(!controller.busy); paste.setEnabled(!controller.busy); find.setEnabled(!controller.busy); settings.setEnabled(!controller.busy);
        find.setText(controller.busy && !controller.downloading ? "Finding…" : controller.batch.retryLinks.isEmpty() ? "Find media" : "Retry links");
        status.setText(controller.batch.status); status.setTextColor(controller.batch.error ? 0xffa53e32 : MUTED);
        status.setVisibility(controller.batch.status.isEmpty() ? View.GONE : View.VISIBLE);
        cancel.setVisibility(controller.busy ? View.VISIBLE : View.GONE);
        cancel.setEnabled(!controller.batch.status.equals("Cancelling…"));
        progress.setVisibility(controller.busy ? View.VISIBLE : View.GONE);
        progress.setIndeterminate(controller.progress < 0); if (controller.progress >= 0) progress.setProgress(controller.progress);
        if (renderedVideos != controller.batch.videos || renderedIndex != controller.batch.videoIndex) renderResult();
        if (download != null) {
            download.setEnabled(!controller.busy);
            int count = controller.batch.selection.size();
            String action = local ? "Convert" : "Download";
            String label = count == 0 || (local && count == 1) ? action : action + " " + count;
            if (local && count == 1 && !controller.batch.selection.contains(controller.batch.videoIndex))
                label = "Convert #" + (controller.batch.selection.first() + 1);
            download.setText(controller.downloading ? "Saving…" : label);
            if (local) {
                String note = conversionNote();
                formatNote.setText(note);
                formatNote.setVisibility(note.isEmpty() ? View.GONE : View.VISIBLE);
            }
        }
        if (chooseBatch != null) chooseBatch.setEnabled(!controller.busy);
        if (zipButton != null) {
            zipButton.setEnabled(!controller.busy);
            shareBatch.setEnabled(!controller.busy);
            zipButton.setVisibility(controller.batch.completed.size() > 1 ? View.VISIBLE : View.GONE);
            shareBatch.setVisibility(controller.batch.completed.size() > 1 ? View.VISIBLE : View.GONE);
            shareBatch.setText("Share " + controller.batch.completed.size());
        }
        if (videoChoice != null) videoChoice.setEnabled(!controller.busy);
        if (qualityChoice != null) qualityChoice.setEnabled(!controller.busy);
        if (completed != null) {
            boolean current = !controller.currentUri().isEmpty();
            boolean open = !controller.batch.lastUri.isEmpty() || current;
            openLast.setVisibility(open ? View.VISIBLE : View.GONE);
            shareCurrent.setVisibility(current ? View.VISIBLE : View.GONE);
            completed.setVisibility(!controller.busy && (open || controller.batch.completed.size() > 1)
                ? View.VISIBLE : View.GONE);
        }
        if (showSaved) renderHistory();
    }
    private void renderResult() {
        renderedVideos = controller.batch.videos; renderedIndex = controller.batch.videoIndex;
        result.removeAllViews(); download = null; completed = null; videoChoice = qualityChoice = null; chooseBatch = null; zipButton = null;
        if (controller.batch.videos.length() == 0) return;
        JSONObject video = controller.batch.videos.optJSONObject(controller.batch.videoIndex);
        if (controller.batch.videos.length() > 1) {
            ArrayList<String> choices = new ArrayList<>();
            for (int i = 0; i < controller.batch.videos.length(); i++) choices.add(itemName(i));
            videoChoice = spinner(choices); videoChoice.setSelection(controller.batch.videoIndex);
            Spinner pickerView = videoChoice;
            videoChoice.setOnItemSelectedListener(selected(i -> {
                if (videoChoice == pickerView && controller.batch.videoIndex != i && !controller.busy) {
                    controller.batch.videoIndex = i;
                    controller.batch.lastUri = controller.currentUri();
                    if (!controller.batch.error) controller.batch.status = "";
                    controller.batch.qualityIndex = controller.batch.qualities.getOrDefault(i, 0);
                    renderResult(); changed();
                }
            }));
            LinearLayout picker = row();
            picker.addView(videoChoice, new LinearLayout.LayoutParams(0, dp(48), 1));
            chooseBatch = button("Select…", false);
            chooseBatch.setOnClickListener(v -> selectItems());
            picker.addView(chooseBatch);
            result.addView(picker); gap(result, 12);
        }
        String encoded = video.optString("thumbnail");
        if (!encoded.isEmpty()) {
            try {
                byte[] bytes = Base64.decode(encoded, Base64.DEFAULT);
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
                options.inJustDecodeBounds = false;
                options.inSampleSize = 2;
                while (Math.max(options.outWidth, options.outHeight) / options.inSampleSize > 1024)
                    options.inSampleSize *= 2;
                Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
                if (bitmap != null) {
                    ImageView image = new ImageView(this); image.setImageBitmap(bitmap); image.setScaleType(ImageView.ScaleType.FIT_CENTER);
                    image.setBackground(shape(0xffe7ece1, 0)); image.setClipToOutline(true);
                    result.addView(image, new LinearLayout.LayoutParams(-1, dp(190))); gap(result, 16);
                }
            } catch (Exception ignored) { }
        }
        if (!controller.isLocal() || controller.batch.videos.length() == 1) {
            TextView title = text(video.optString("title"), 18, INK); title.setTypeface(null, Typeface.BOLD); title.setMaxLines(3);
            title.setEllipsize(android.text.TextUtils.TruncateAt.END); result.addView(title); gap(result, 6);
            long seconds = video.optLong("duration"); String author = video.optString("author");
            result.addView(text((author.isEmpty() ? "" : "@" + author + " · ") + (seconds > 0 ? String.format(Locale.US, "%d:%02d", seconds / 60, seconds % 60) : video.optString("kind").replace("animated_gif","GIF")), 13, MUTED));
            gap(result, 18);
        }
        JSONArray formats = video.optJSONArray("formats"); ArrayList<String> choices = new ArrayList<>();
        for (int i = 0; i < formats.length(); i++) {
            JSONObject format = formats.optJSONObject(i);
            choices.add(format.optString("label") + "     ▾");
        }
        qualityChoice = spinner(choices); qualityChoice.setId(R.id.output_format); qualityChoice.setSaveEnabled(false);
        qualityChoice.setContentDescription(controller.isLocal() ? "Output format" : "Video quality");
        qualityChoice.setSelection(controller.batch.qualityIndex);
        int current = controller.batch.videoIndex;
        Spinner formatView = qualityChoice;
        qualityChoice.setOnItemSelectedListener(selected(i -> {
            if (qualityChoice == formatView && controller.batch.videoIndex == current) controller.setQuality(i);
        }));
        result.addView(qualityChoice, new LinearLayout.LayoutParams(-1, dp(50))); gap(result, 12);
        if (controller.isLocal()) {
            formatNote = text("", 13, MUTED); formatNote.setPadding(0, 0, 0, dp(12));
            result.addView(formatNote);
        }
        download = button(controller.isLocal() ? "Convert" : "Download", true);
        download.setId(controller.isLocal() ? R.id.convert_media : R.id.download_video);
        download.setOnClickListener(v -> controller.requestDownload()); result.addView(download, new LinearLayout.LayoutParams(-1, dp(50)));
        completed = column(); gap(result, 8);
        LinearLayout single = row(), batch = row();
        completed.addView(single); completed.addView(batch);
        zipButton = button("Save ZIP", false);
        zipButton.setOnClickListener(v -> controller.requestZip());
        shareBatch = button("Share all", false);
        shareBatch.setOnClickListener(v -> shareFiles(new ArrayList<>(controller.batch.completed.values())));
        batch.addView(zipButton, new LinearLayout.LayoutParams(0, dp(48), 1));
        batch.addView(shareBatch, new LinearLayout.LayoutParams(0, dp(48), 1));
        openLast = button("Open last", false);
        shareCurrent = button("Share", false);
        shareCurrent.setId(R.id.share_current);
        openLast.setOnClickListener(v -> open(controller.batch.lastUri.isEmpty() ? controller.currentUri() : controller.batch.lastUri));
        shareCurrent.setOnClickListener(v -> share(controller.currentUri()));
        single.addView(openLast, new LinearLayout.LayoutParams(0, dp(48), 1)); single.addView(shareCurrent, new LinearLayout.LayoutParams(0, dp(48), 1));
        result.addView(completed); completed.setVisibility(controller.batch.lastUri.isEmpty() ? View.GONE : View.VISIBLE);
    }
    private String conversionNote() {
        AppController.Batch batch = controller.batch;
        java.util.LinkedHashSet<String> notes = new java.util.LinkedHashSet<>();
        java.util.Set<Integer> selected = batch.selection.isEmpty()
            ? java.util.Collections.singleton(batch.videoIndex) : batch.selection;
        for (int i : selected) {
            String note = batch.videos.optJSONObject(i).optJSONArray("formats")
                .optJSONObject(batch.qualities.getOrDefault(i, 0)).optString("note");
            if (!note.isEmpty()) notes.add(note);
        }
        return String.join("\n", notes);
    }
    private String itemName(int i) {
        JSONObject video = controller.batch.videos.optJSONObject(i);
        if (controller.isLocal()) return (i+1) + " · " + video.optString("kind") + " · " + video.optString("title");
        return (i+1) + " · " + video.optString("kind").replace("animated_gif","GIF") + " · @" + video.optString("author");
    }
    private void selectItems() {
        String[] labels = new String[controller.batch.videos.length()];
        boolean[] checked = new boolean[labels.length];
        for (int i = 0; i < labels.length; i++) {
            labels[i] = itemName(i) + "\n" + controller.batch.videos.optJSONObject(i).optJSONArray("formats")
                .optJSONObject(controller.batch.qualities.getOrDefault(i, 0)).optString("label");
            checked[i] = controller.batch.selection.isEmpty() ? i == controller.batch.videoIndex : controller.batch.selection.contains(i);
        }
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Select media")
            .setMultiChoiceItems(labels, checked, (d, i, value) -> checked[i] = value)
            .setNeutralButton("Select all", null).setNegativeButton("Cancel", null)
            .setPositiveButton("Apply", (d, w) -> {
                if (controller.isLocal()) {
                    boolean any = false;
                    for (boolean value : checked) any |= value;
                    if (!any) return;
                }
                controller.batch.selection.clear();
                for (int i = 0; i < checked.length; i++) if (checked[i]) controller.batch.selection.add(i);
                changed();
            }).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
            boolean all = true;
            for (boolean c : checked) all &= c;
            for (int i = 0; i < checked.length; i++) dialog.getListView().setItemChecked(i, checked[i] = !all);
        });
    }
    private void renderHistory() {
        JSONArray history = controller.history(); String snapshot = history.toString();
        if (snapshot.equals(historySnapshot)) return; historySnapshot = snapshot;
        saved.removeAllViews();
        if (history.length() == 0) { saved.addView(text("No downloads", 15, MUTED)); return; }
        java.util.Set<String> present = new java.util.HashSet<>();
        for (int i = 0; i < history.length(); i++) present.add(history.optJSONObject(i).optString("uri"));
        marked.retainAll(present);
        Button send = button("Share", true); send.setVisibility(View.GONE);
        if (!marked.isEmpty()) { send.setText("Share " + marked.size()); send.setVisibility(View.VISIBLE); }
        send.setOnClickListener(v -> shareFiles(new ArrayList<>(marked)));
        saved.addView(send);
        for (int i = 0; i < history.length(); i++) {
            JSONObject item = history.optJSONObject(i); LinearLayout line = column(); line.setPadding(0, dp(12), 0, dp(12));
            TextView title = text(item.optString("title"), 16, INK); title.setMaxLines(2); title.setEllipsize(android.text.TextUtils.TruncateAt.END); line.addView(title);
            String mime = item.optString("mime");
            String label = mime.isEmpty() ? item.optString("name", "Media")
                : mime.substring(mime.indexOf('/') + 1).toUpperCase(Locale.US);
            if (item.optBoolean("static")) label += " · static";
            gap(line, 6); line.addView(text(label + " · " + DateFormat.getDateInstance(DateFormat.MEDIUM).format(new Date(item.optLong("time"))) + " · " + String.format(Locale.US, "%.1f MB", item.optLong("bytes") / 1048576.0), 12, MUTED));
            LinearLayout actions = row(); Button open = button("Open", false), share = button("Share", false);
            open.setOnClickListener(v -> open(item.optString("uri"))); share.setOnClickListener(v -> share(item.optString("uri")));
            if (history.length() > 1) {
                CheckBox check = new CheckBox(this);
                check.setContentDescription("Select " + item.optString("name"));
                check.setChecked(marked.contains(item.optString("uri")));
                check.setOnCheckedChangeListener((v, yes) -> {
                    if (yes) marked.add(item.optString("uri")); else marked.remove(item.optString("uri"));
                    send.setText("Share " + marked.size());
                    send.setVisibility(marked.isEmpty() ? View.GONE : View.VISIBLE);
                });
                actions.addView(check);
            }
            actions.addView(open); actions.addView(share); line.addView(actions); saved.addView(line);
            View rule = new View(this); rule.setBackgroundColor(0xffdce2d7); saved.addView(rule, new LinearLayout.LayoutParams(-1, dp(1)));
        }
    }
    private void open(String value) {
        if (value.isEmpty()) return;
        try {
            Uri uri = Uri.parse(value);
            try (android.os.ParcelFileDescriptor ignored = getContentResolver().openFileDescriptor(uri, "r")) { }
            startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri, getContentResolver().getType(uri)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        } catch (Exception e) { Toast.makeText(this, "File unavailable or no compatible viewer installed.", Toast.LENGTH_SHORT).show(); }
    }
    private void share(String value) {
        if (!value.isEmpty()) shareFiles(new ArrayList<>(java.util.Collections.singletonList(value)));
    }
    void shareFiles(ArrayList<String> values) {
        if (sharing) return;
        sharing = true;
        ArrayList<String> snapshot = new ArrayList<>(values);
        controller.shareWorker.execute(() -> {
            Intent chooser;
            try { chooser = MediaShare.chooser(getContentResolver(), snapshot, controller.knownSizes()); }
            catch (Exception e) { chooser = null; }
            Intent ready = chooser;
            runOnUiThread(() -> {
                sharing = false;
                if (isFinishing() || isDestroyed() || !isResumedForShare) return;
                if (ready != null) {
                    try { startActivity(ready); return; }
                    catch (RuntimeException ignored) { }
                }
                Toast.makeText(this, "Cannot share selection. Check the files or try one at a time.", Toast.LENGTH_SHORT).show();
            });
        });
    }
    private boolean isResumedForShare;
    @Override protected void onResume() { super.onResume(); isResumedForShare = true; }
    @Override protected void onPause() { isResumedForShare = false; super.onPause(); }
    private void connection() {
        LinearLayout body = column(); body.setPadding(dp(24), dp(10), dp(24), 0);
        body.addView(text("Proxy", 13, MUTED));
        EditText proxy = new EditText(this); proxy.setTextSize(14); proxy.setSingleLine();
        proxy.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        proxy.setHint("None"); proxy.setText(controller.preferences.getString("proxy", "")); body.addView(proxy);
        gap(body, 16); body.addView(text("Cookies", 13, MUTED));
        LinearLayout cookies = row(); cookieLabel = text(controller.hasCookies() ? "cookies.txt" : "None", 14, INK);
        cookies.addView(cookieLabel, new LinearLayout.LayoutParams(0, -2, 1));
        Button choose = button("Choose", false), clear = button("Clear", false);
        choose.setOnClickListener(v -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE), 10));
        clear.setOnClickListener(v -> {
            File file = new File(getFilesDir(), "cookies.txt");
            if (!file.exists() || file.delete()) cookieLabel.setText("None");
        });
        cookies.addView(choose); cookies.addView(clear); body.addView(cookies);
        TextView message = text("", 13, 0xffa53e32); message.setVisibility(View.GONE); body.addView(message);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Connection").setView(body)
            .setNegativeButton("Cancel", null).setPositiveButton("Save", null).create();
        dialog.setOnShowListener(ignored -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
            controller.saveConnection(proxy.getText().toString(), dialog::dismiss, error -> {
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true); message.setText(error); message.setVisibility(View.VISIBLE);
            });
        }));
        dialog.show();
    }
    @Override protected void onActivityResult(int request, int resultCode, Intent data) {
        super.onActivityResult(request, resultCode, data);
        if (request == PICK_MEDIA) {
            if (resultCode != RESULT_OK || data == null || controller.busy) return;
            ArrayList<Uri> files = new ArrayList<>();
            ClipData clips = data.getClipData();
            if (clips != null) for (int i = 0; i < clips.getItemCount(); i++) {
                Uri uri = clips.getItemAt(i).getUri();
                if (uri != null) files.add(uri);
            }
            if (files.isEmpty() && data.getData() != null) files.add(data.getData());
            mode(true);
            controller.chooseFiles(files);
            return;
        }
        if (request != 10 || resultCode != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        controller.worker.execute(() -> {
            File temp = new File(getFilesDir(), "cookies.import");
            try {
                try (InputStream source = getContentResolver().openInputStream(uri); FileOutputStream target = new FileOutputStream(temp)) {
                    if (source == null) throw new java.io.IOException();
                    byte[] buffer = new byte[8192]; int count, total = 0;
                    while ((count = source.read(buffer)) != -1) {
                        total += count; if (total > 2 * 1024 * 1024) throw new java.io.IOException(); target.write(buffer, 0, count);
                    }
                }
                java.nio.file.Files.move(temp.toPath(), new File(getFilesDir(), "cookies.txt").toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                runOnUiThread(() -> { if (cookieLabel != null) cookieLabel.setText("cookies.txt"); });
            } catch (Exception e) { runOnUiThread(() -> Toast.makeText(this, "Could not import this cookies file.", Toast.LENGTH_SHORT).show()); }
            finally { temp.delete(); }
        });
    }
    private Spinner spinner(ArrayList<String> values) {
        Spinner spinner = new Spinner(this, Spinner.MODE_DROPDOWN);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, values);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item); spinner.setAdapter(adapter);
        spinner.setBackground(shape(Color.WHITE, 0xffcbd5c7)); spinner.setPadding(dp(8), 0, dp(8), 0); return spinner;
    }
    private AdapterView.OnItemSelectedListener selected(java.util.function.IntConsumer action) {
        return new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) { action.accept(position); }
            public void onNothingSelected(AdapterView<?> parent) { }
        };
    }
    private int dp(float value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout column() { LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL); return layout; }
    private LinearLayout row() { LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.HORIZONTAL); layout.setGravity(Gravity.CENTER_VERTICAL); return layout; }
    private TextView text(String value, int size, int color) { TextView text = new TextView(this); text.setText(value); text.setTextSize(size); text.setTextColor(color); text.setLineSpacing(dp(2), 1); return text; }
    private Button button(String value, boolean primary) {
        Button button = new Button(this); button.setText(value); button.setTextSize(14); button.setAllCaps(false);
        button.setMinWidth(0); button.setMinimumWidth(0); button.setMinHeight(dp(48)); button.setMinimumHeight(dp(48));
        button.setPadding(dp(14), 0, dp(14), 0); button.setTypeface(null, Typeface.BOLD);
        button.setTextColor(primary ? Color.WHITE : GREEN); button.setBackground(shape(primary ? GREEN : BG, 0));
        button.setStateListAnimator(null); return button;
    }
    private GradientDrawable shape(int color, int stroke) {
        GradientDrawable drawable = new GradientDrawable(); drawable.setColor(color); drawable.setCornerRadius(dp(7));
        if (stroke != 0) drawable.setStroke(dp(1), stroke); return drawable;
    }
    private void gap(LinearLayout parent, int size) { parent.addView(new View(this), new LinearLayout.LayoutParams(1, dp(size))); }
}

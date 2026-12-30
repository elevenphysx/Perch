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
    private static final int BG = Color.WHITE, INK = 0xff1c2220, GREEN = 0xff24593f, MUTED = 0xff68716e;
    private static final int LINE = 0xffe7eae8, BORDER = 0xffdadddb;
    private static final int PICK_MEDIA = 11;
    private AppController controller;
    private LinearLayout root, header, tabs, linkRow, fileRow, toolbar, footer, stateRow, actions;
    private EditText input;
    private Button find, pick, homeTab, convertTab, savedTab, cancel, selectMode;
    private ImageButton paste, download, shareSelected, deleteSelected, more;
    private TextView selectionCount;
    private boolean selecting;
    private ImageButton settings;
    private TextView status, cookieLabel, summary, fileCount, columnTitle, formatNote;
    private CheckBox all;
    private ProgressBar progress;
    private ListView list;
    private MediaAdapter adapter;
    private JSONArray history = new JSONArray(), rendered;
    private final java.util.LinkedHashSet<String> marked = new java.util.LinkedHashSet<>();
    private boolean showSaved, sharing, editing, wasBusy, compactEditor;
    private View listRule;
    private static final Pattern LINKS = Pattern.compile("(?<![\\w./@])(?:https?://)?(?:(?:www|mobile)\\.)?(?:x|twitter)\\.com/[^\\s<>，。；,;]+", Pattern.CASE_INSENSITIVE);
    private final java.util.concurrent.ExecutorService previews = java.util.concurrent.Executors.newSingleThreadExecutor();
    private final android.util.LruCache<String, Bitmap> bitmaps = new android.util.LruCache<String, Bitmap>(6 * 1024 * 1024) {
        @Override protected int sizeOf(String key, Bitmap value) { return value.getAllocationByteCount(); }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        controller = ((PerchApplication)getApplication()).controller();
        showSaved = state != null && state.getBoolean("saved");
        selecting = showSaved && state.getBoolean("selecting");
        if (state != null && state.getStringArrayList("marked") != null) marked.addAll(state.getStringArrayList("marked"));
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        root = column();
        root.setBackgroundColor(BG);
        root.setFocusableInTouchMode(true);
        setContentView(root);
        int edge = dp(getResources().getConfiguration().screenWidthDp <= 360 ? 15 : 20);
        root.setPadding(edge, 0, edge, 0);
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                view.setPadding(edge + bars.left, bars.top, edge + bars.right, bars.bottom);
                view.post(this::compact);
                return WindowInsets.CONSUMED;
            });
            root.requestApplyInsets();
        }
        header = row();
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.perch);
        logo.setBackground(shape(GREEN, 0));
        logo.setClipToOutline(true);
        header.addView(logo, new LinearLayout.LayoutParams(dp(28), dp(28)));
        TextView brand = text("Perch", 21, INK);
        brand.setTypeface(null, Typeface.BOLD);
        brand.setPadding(dp(9), 0, 0, 0);
        header.addView(brand, flex());
        settings = new ImageButton(this);
        settings.setImageResource(R.drawable.ic_settings);
        settings.setContentDescription("Connection settings");
        settings.setBackground(buttonSurface(BG, 0));
        settings.setOnClickListener(v -> connection());
        LinearLayout.LayoutParams icon = new LinearLayout.LayoutParams(dp(48),dp(48));
        icon.rightMargin = -dp(12);
        header.addView(settings, icon);
        root.addView(header, new LinearLayout.LayoutParams(-1,dp(62)));
        tabs = row();
        homeTab = button("Download");
        convertTab = button("Convert");
        convertTab.setId(R.id.convert_tab);
        savedTab = button("Saved");
        savedTab.setId(R.id.saved_tab);
        for (Button tab : new Button[]{homeTab, convertTab, savedTab}) {
            tab.setPadding(0,0,0,0);
            tab.setTextSize(15);
            tab.setSingleLine();
            tab.setAutoSizeTextTypeUniformWithConfiguration(12,15,1,android.util.TypedValue.COMPLEX_UNIT_SP);
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2,dp(46));
            if (tab != homeTab) params.leftMargin = dp(24);
            tabs.addView(tab, params);
        }
        homeTab.setOnClickListener(v -> mode(false));
        savedTab.setOnClickListener(v -> navigate(true));
        convertTab.setOnClickListener(v -> mode(true));
        root.addView(tabs);
        rule(root);
        buildHome();
        root.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> compact());
        if (state == null) acceptShare(getIntent());
        navigate(showSaved);
    }
    @Override protected void onDestroy() {
        previews.shutdownNow();
        bitmaps.evictAll();
        super.onDestroy();
    }
    @Override protected void onStart() {
        super.onStart();
        if (showSaved) history=controller.history();
        controller.listen(this);
    }
    @Override protected void onStop() { controller.unlisten(this); super.onStop(); }
    @Override protected void onSaveInstanceState(Bundle state) {
        state.putBoolean("saved", showSaved);
        state.putBoolean("selecting", selecting);
        state.putStringArrayList("marked", new ArrayList<>(marked));
        super.onSaveInstanceState(state);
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
        if (!urls.isEmpty()) { mode(false); input.setText(String.join(" ", urls)); closeKeyboard(); }
    }
    private void buildHome() {
        linkRow = row();
        linkRow.setPadding(0,dp(18),0,dp(8));
        LinearLayout field = row();
        field.setBackground(shape(BG,BORDER));
        field.setPadding(dp(10),0,0,0);
        if (getResources().getConfiguration().screenWidthDp >= 360) {
            ImageView chain = new ImageView(this);
            chain.setImageResource(R.drawable.ic_link);
            field.addView(chain);
            field.addView(new Space(this),new LinearLayout.LayoutParams(dp(6),1));
        }
        input = new EditText(this);
        input.setId(R.id.post_link);
        input.setSaveEnabled(false);
        input.setTextSize(14);
        input.setSingleLine();
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setTextColor(INK);
        input.setHintTextColor(MUTED);
        input.setHint("Post links");
        input.setPadding(0,0,0,0);
        input.setBackground(null);
        input.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_GO);
        input.setOnEditorActionListener((v, action, event) -> { findVideo(); return true; });
        field.addView(input,new LinearLayout.LayoutParams(0,dp(46),1));
        summary = text("",14,INK);
        summary.setGravity(Gravity.CENTER_VERTICAL);
        summary.setSingleLine();
        summary.setEllipsize(android.text.TextUtils.TruncateAt.END);
        summary.setOnClickListener(v -> {
            summary.setVisibility(View.GONE);
            input.setVisibility(View.VISIBLE);
            input.requestFocus();
            input.selectAll();
            input.post(() -> getSystemService(InputMethodManager.class).showSoftInput(input,0));
        });
        field.addView(summary,new LinearLayout.LayoutParams(0,dp(46),1));
        input.setOnFocusChangeListener((v,focus) -> {
            if (!focus) collapseLinks();
            compact();
        });
        input.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                if (!editing) controller.editLink(s.toString());
            }
            public void afterTextChanged(Editable s) {}
        });
        editing = true;
        input.setText(controller.link);
        editing = false;
        paste = iconButton(R.drawable.ic_paste,"Paste links");
        paste.setId(R.id.paste_links);
        field.addView(paste,new LinearLayout.LayoutParams(dp(48),dp(48)));
        linkRow.addView(field,flex());
        paste.setOnClickListener(v -> {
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
                    closeKeyboard();
                }
            }
        });
        find = button("Find media");
        find.setId(R.id.find_video);
        find.setPadding(dp(10),0,0,0);
        find.setOnClickListener(v -> findVideo());
        LinearLayout.LayoutParams findParams = new LinearLayout.LayoutParams(-2,dp(48));
        linkRow.addView(find,findParams);
        root.addView(linkRow);
        fileRow = row();
        fileRow.setPadding(0,dp(16),0,dp(8));
        fileCount = text("",15,INK);
        fileRow.addView(fileCount,flex());
        pick = button("Choose files");
        pick.setId(R.id.pick_media);
        pick.setPadding(0,0,0,0);
        pick.setCompoundDrawablesWithIntrinsicBounds(R.drawable.ic_folder,0,0,0);
        pick.setCompoundDrawablePadding(dp(9));
        pick.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        pick.setOnClickListener(v -> chooseLocal());
        fileRow.addView(pick,new LinearLayout.LayoutParams(-2,dp(48)));
        root.addView(fileRow);
        toolbar = row();
        all = check("Select all");
        all.setId(R.id.select_all);
        all.setText("Select all");
        all.setTextSize(14);
        all.setTextColor(MUTED);
        all.setPadding(dp(7),0,0,0);
        all.setOnClickListener(v -> {
            if (!showSaved && controller.busy) return;
            boolean select = all.isChecked();
            if (showSaved) marked.clear();
            for (int i=0; i<items().length(); i++) {
                if (!showSaved) controller.batch.check(i,select);
                else if (select) marked.add(items().optJSONObject(i).optString("uri"));
            }
            refreshRows();
        });
        toolbar.addView(all,flex());
        columnTitle = text("Format",14,MUTED);
        toolbar.addView(columnTitle,flex());
        columnTitle.setGravity(Gravity.END);
        selectMode=button("Select");
        selectMode.setPadding(dp(12),0,0,0);
        selectMode.setOnClickListener(v -> setSelecting(!selecting));
        toolbar.addView(selectMode);
        root.addView(toolbar,new LinearLayout.LayoutParams(-1,dp(46)));
        listRule=rule(root);
        list = new ListView(this);
        list.setId(R.id.media_list);
        list.setSaveEnabled(false);
        list.setDivider(new android.graphics.drawable.ColorDrawable(LINE));
        list.setDividerHeight(1);
        list.setSelector(new android.graphics.drawable.ColorDrawable(Color.TRANSPARENT));
        list.setItemsCanFocus(true);
        adapter = new MediaAdapter();
        list.setAdapter(adapter);
        root.addView(list,new LinearLayout.LayoutParams(-1,0,1));
        progress = new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(GREEN));
        progress.setIndeterminateTintList(android.content.res.ColorStateList.valueOf(GREEN));
        root.addView(progress,new LinearLayout.LayoutParams(-1,dp(5)));
        stateRow = row();
        status = text("",13,MUTED);
        status.setId(R.id.job_status);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        status.setPadding(0,dp(8),0,dp(8));
        status.setMaxLines(4);
        status.setEllipsize(android.text.TextUtils.TruncateAt.END);
        status.setOnClickListener(v -> new AlertDialog.Builder(this).setMessage(status.getText())
            .setPositiveButton("OK",null).show());
        stateRow.addView(status,flex());
        cancel = button("Cancel");
        cancel.setOnClickListener(v -> controller.cancel());
        stateRow.addView(cancel);
        root.addView(stateRow);
        footer = column();
        rule(footer);
        formatNote = text("",13,MUTED);
        formatNote.setPadding(0,dp(8),0,0);
        footer.addView(formatNote);
        actions = row();
        actions.setPadding(0,dp(6),0,0);
        selectionCount=text("",15,INK);
        selectionCount.setId(R.id.selection_count);
        actions.addView(selectionCount,flex());
        download=actionIcon(R.drawable.ic_save_media,"Download");
        download.setOnClickListener(v -> {
            if (!showSaved && !controller.batch.selection.isEmpty()) controller.requestDownload();
        });
        shareSelected = actionIcon(R.drawable.ic_share,"Share");
        shareSelected.setId(R.id.share_current);
        shareSelected.setOnClickListener(v -> {
            ArrayList<String> files=selectedFiles();
            if (!files.isEmpty()) shareFiles(files);
        });
        deleteSelected=actionIcon(R.drawable.ic_delete,"Delete");
        deleteSelected.setId(R.id.delete_selected);
        deleteSelected.setOnClickListener(v -> confirmDeletion());
        more=actionIcon(R.drawable.ic_more,"More");
        more.setOnClickListener(v -> {
            AppController.Batch owner=controller.batch;
            PopupMenu menu=new PopupMenu(this,v);
            if (owner.selectedFiles().size()>1) {
                menu.getMenu().add("Save ZIP").setOnMenuItemClickListener(item -> {
                    if (!showSaved && owner==controller.batch) controller.requestZip();
                    return true;
                });
            }
            menu.getMenu().add("Clear selection").setOnMenuItemClickListener(item -> {
                if (!showSaved && !controller.busy && owner==controller.batch) {
                    for (int i=0;i<owner.videos.length();i++) owner.check(i,false);
                    refreshRows();
                }
                return true;
            });
            menu.show();
        });
        footer.addView(actions);
        footer.setPadding(0,0,0,dp(8));
        root.addView(footer);
        collapseLinks();
    }
    private ImageButton iconButton(int icon,String label) {
        ImageButton button=new ImageButton(this);
        button.setContentDescription(label);
        button.setTooltipText(label);
        button.setImageResource(icon);
        button.setBackground(buttonSurface(BG,0));
        button.setPadding(0,0,0,0);
        return button;
    }
    private ImageButton actionIcon(int icon,String label) {
        ImageButton button=iconButton(icon,label);
        actions.addView(button,new LinearLayout.LayoutParams(dp(52),dp(50)));
        return button;
    }
    private void setSelecting(boolean enabled) {
        selecting=enabled;
        if (!enabled) marked.clear();
        refreshRows();
    }
    @Override public void onBackPressed() {
        if (showSaved && selecting) setSelecting(false);
        else super.onBackPressed();
    }
    private void confirmDeletion() {
        if (!showSaved || controller.busy || sharing || marked.isEmpty()) return;
        ArrayList<String> targets=new ArrayList<>(marked);
        StringBuilder names=new StringBuilder();
        int shown=0;
        for (int i=0; i<history.length(); i++) {
            JSONObject item=history.optJSONObject(i);
            if (!targets.contains(item.optString("uri"))) continue;
            if (++shown>3) { names.append("\n…"); break; }
            if (shown>1) names.append('\n');
            names.append(item.optString("name").replaceAll("[\\p{Cntrl}\\p{Cf}]",""));
        }
        AlertDialog dialog=new AlertDialog.Builder(this)
            .setTitle(targets.size()==1?"Delete file?":"Delete "+targets.size()+" files?")
            .setMessage(names+"\n\nThis permanently deletes the selected files from your phone and removes them from Saved.")
            .setNegativeButton("Cancel",null)
            .setPositiveButton("Delete",(d,which)->{
                if (showSaved && !sharing && !controller.busy && targets.equals(new ArrayList<>(marked)))
                    controller.deleteSaved(targets);
            }).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(0xffab342f);
    }
    private void compact() {
        int height = root.getHeight() - root.getPaddingTop() - root.getPaddingBottom();
        if (height <= 0) return;
        boolean typing = input.hasFocus() && height < dp(480);
        header.setVisibility(height < dp(460) || typing ? View.GONE : View.VISIBLE);
        tabs.setVisibility(typing ? View.GONE : View.VISIBLE);
        if (typing!=compactEditor) {
            compactEditor=typing;
            updateFooter();
        }
    }
    private void collapseLinks() {
        Matcher matcher = LINKS.matcher(input.getText());
        int count = 0;
        while (matcher.find()) count++;
        summary.setText(count + " post links");
        summary.setVisibility(count > 1 ? View.VISIBLE : View.GONE);
        input.setVisibility(count > 1 ? View.GONE : View.VISIBLE);
    }
    private void closeKeyboard() {
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(input.getWindowToken(),0);
        root.requestFocus();
        collapseLinks();
    }
    private void findVideo() {
        closeKeyboard();
        controller.parse();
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
        controller.switchMode(local);
        navigate(false);
    }
    private void navigate(boolean savedPage) {
        closeKeyboard();
        if (!savedPage) { selecting=false; marked.clear(); }
        showSaved = savedPage;
        boolean local = controller.isLocal();
        tab(homeTab,!savedPage && !local);
        tab(convertTab,!savedPage && local);
        tab(savedTab,savedPage);
        linkRow.setVisibility(!savedPage && !local ? View.VISIBLE : View.GONE);
        fileRow.setVisibility(!savedPage && local ? View.VISIBLE : View.GONE);
        if (savedPage) history=controller.history();
        changed();
    }
    private void tab(Button tab,boolean active) {
        tab.setSelected(active);
        tab.setTextColor(active ? GREEN : MUTED);
        tab.setBackground(new android.graphics.drawable.InsetDrawable(
            new android.graphics.drawable.ColorDrawable(active ? GREEN : BG),0,dp(44),0,0));
        tab.setPadding(0,0,0,0);
    }
    private JSONArray items() { return showSaved ? history : controller.batch.videos; }
    @Override public void changed() {
        boolean local=controller.isLocal(), busy=controller.busy;
        if (!controller.deletionNotice.isEmpty()) {
            Toast.makeText(this,controller.deletionNotice,Toast.LENGTH_LONG).show();
            controller.deletionNotice="";
        }
        convertTab.setEnabled(!busy || local);
        homeTab.setEnabled(!busy || !local);
        pick.setEnabled(!busy);
        input.setEnabled(!busy);
        summary.setEnabled(!busy);
        find.setEnabled(!busy);
        paste.setEnabled(!busy);
        settings.setEnabled(!busy);
        find.setText(busy && !controller.downloading ? "Finding…" : controller.batch.retryLinks.isEmpty() ? "Find media" : "Retry links");
        String message=controller.batch.status;
        status.setText(message);
        status.setVisibility(message.isEmpty()?View.GONE:View.VISIBLE);
        status.setTextColor(controller.batch.error?0xffa53e32:MUTED);
        stateRow.setVisibility(!controller.deleting && !showSaved && (busy || !message.isEmpty())?View.VISIBLE:View.GONE);
        cancel.setVisibility(busy?View.VISIBLE:View.GONE);
        cancel.setEnabled(!"Cancelling…".equals(message));
        progress.setVisibility((!showSaved || controller.deleting) && busy?View.VISIBLE:View.GONE);
        progress.setIndeterminate(controller.deleting || controller.progress<0);
        if (controller.progress>=0) progress.setProgress(controller.progress);
        if (showSaved && !busy && (wasBusy || rendered==null)) history=controller.history();
        if (busy && wasBusy && rendered==items()) return;
        wasBusy=busy;
        if (rendered!=items()) {
            rendered=items();
            if (showSaved) {
                java.util.HashSet<String> existing=new java.util.HashSet<>();
                for (int i=0;i<history.length();i++) existing.add(history.optJSONObject(i).optString("uri"));
                if (marked.retainAll(existing) && marked.isEmpty()) selecting=false;
            }
            list.setSelection(0);
        }
        refreshRows();
    }
    private void refreshRows() {
        int n=items().length();
        int count=pendingCount()+selectedFiles().size();
        all.setEnabled(!controller.deleting && (showSaved || !controller.busy));
        all.setChecked(count==n && n>0);
        all.setButtonDrawable(count>0 && count<n?R.drawable.ic_partial:R.drawable.check);

        all.setVisibility(n>0 && (!showSaved || selecting)?View.VISIBLE:View.GONE);
        selectMode.setVisibility(showSaved && n>0?View.VISIBLE:View.GONE);
        selectMode.setText(selecting?"Done":"Select");
        selectMode.setEnabled(!controller.deleting);
        columnTitle.setGravity(showSaved?Gravity.START:Gravity.END);
        toolbar.setVisibility(showSaved || n>0?View.VISIBLE:View.GONE);
        listRule.setVisibility(n>0?View.VISIBLE:View.GONE);
        columnTitle.setVisibility(showSaved && selecting ? View.GONE : View.VISIBLE);
        columnTitle.setText(showSaved ? AppController.OUTPUT_FOLDER : "Format");
        boolean local=controller.isLocal();
        if (local && !showSaved) {
            fileCount.setText(n+(n==1?" file":" files"));
            fileCount.setVisibility(n>0?View.VISIBLE:View.GONE);
            pick.setText(n==0?"Choose files":"Change files");
        }
        adapter.notifyDataSetChanged();
        updateFooter();
    }
    private int pendingCount() { return showSaved ? 0 : controller.batch.selection.size(); }
    private ArrayList<String> selectedFiles() {
        return showSaved ? new ArrayList<>(marked) : controller.batch.selectedFiles();
    }
    private void updateFooter() {
        AppController.Batch batch=controller.batch;
        boolean local=controller.isLocal();
        int count=pendingCount();
        int done=selectedFiles().size();
        boolean enabled=!controller.deleting && (showSaved || !controller.busy);
        footer.setVisibility(!compactEditor && enabled && count+done>0?View.VISIBLE:View.GONE);
        download.setId(showSaved?View.NO_ID:local?R.id.convert_media:R.id.download_video);
        download.setEnabled(count>0);
        download.setVisibility(count>0?View.VISIBLE:View.GONE);
        String action=local?"Convert":"Download";
        download.setImageResource(local?R.drawable.ic_convert:R.drawable.ic_save_media);
        download.setContentDescription(action+" "+count+(count==1?" file":" files"));
        download.setTooltipText(action);
        shareSelected.setVisibility(done>0?View.VISIBLE:View.GONE);
        more.setVisibility(!showSaved && (count>0 || done>1)?View.VISIBLE:View.GONE);
        deleteSelected.setVisibility(showSaved?View.VISIBLE:View.GONE);
        deleteSelected.setEnabled(!controller.busy && !sharing);
        deleteSelected.setAlpha(deleteSelected.isEnabled()?1f:0.4f);
        selectionCount.setText(count>0 && done>0 ? count+" pending · "+done+" saved" : (count+done)+" selected");
        shareSelected.setContentDescription("Share "+done+(done==1?" file":" files"));
        String note=local && !showSaved && count>0?conversionNote():"";
        formatNote.setText(note);
        formatNote.setVisibility(note.isEmpty()?View.GONE:View.VISIBLE);
    }
    private void focusItem(int i) {
        AppController.Batch b=controller.batch;
        b.videoIndex=i;
        b.qualityIndex=b.qualities.getOrDefault(i,0);
        b.lastUri=controller.currentUri();
    }
    private void chooseFormat(int index) {
        if (controller.busy || showSaved) return;
        AppController.Batch owner=controller.batch;
        JSONArray formats=owner.videos.optJSONObject(index).optJSONArray("formats");
        String[] labels=new String[formats.length()];
        for(int j=0;j<labels.length;j++) labels[j]=formats.optJSONObject(j).optString("label");
        int current=owner.qualities.getOrDefault(index,0);
        new AlertDialog.Builder(this).setTitle("Format and quality")
            .setSingleChoiceItems(labels,current,(d,pos)->{
                d.dismiss();
                if (owner!=controller.batch || controller.busy || pos==current) return;
                focusItem(index);
                owner.selection.add(index);
                controller.setQuality(pos);
            }).setNegativeButton("Cancel",null).show();
    }
    private String formatLabel(JSONObject format) {
        String s=format.optString("label").replace("Compress MP4","MP4").replaceAll("\\s+"," ");
        if (s.contains(" · MP4")) return "MP4 · "+s.split(" · ")[0];
        if (s.startsWith("GIF · static")) return "Static GIF";
        if (s.startsWith("GIF · original")) return "GIF";
        if (s.startsWith("Original image")) return "Original";
        return s.replaceFirst(" · [0-9]+ fps$","").replaceFirst(" · (Lossless|Q[0-9]+)$","")
            .replace(" · Original","").replace(" px","px");
    }
    private String metadata(JSONObject item) {
        if (showSaved) {
            String mime=item.optString("mime");
            String ext=mime.substring(mime.indexOf('/')+1).toUpperCase(Locale.ROOT);
            if (item.optBoolean("static")) ext+=" · static";
            return ext+" · "+DateFormat.getDateInstance(DateFormat.SHORT).format(new Date(item.optLong("time")))
                +String.format(Locale.US," · %.1f MB",item.optLong("bytes")/1048576.0);
        }
        String author=item.optString("author");
        long seconds=Math.round(item.optDouble("duration",0));
        String kind=item.optString("kind").replace("animated_gif","GIF").toUpperCase(Locale.ROOT);
        return (author.isEmpty()?"":"@"+author+" · ")+(seconds>0?String.format(Locale.US,"%d:%02d",seconds/60,seconds%60):kind);
    }
    private final class MediaAdapter extends BaseAdapter {
        public int getCount() { return rendered==null?0:rendered.length(); }
        public JSONObject getItem(int position) { return rendered.optJSONObject(position); }
        public long getItemId(int position) { return position; }
        public View getView(int i,View recycled,ViewGroup parent) {
            MediaRow holder=recycled==null?new MediaRow():(MediaRow)recycled.getTag();
            holder.bind(i,getItem(i));
            return holder.line;
        }
    }
    private final class MediaRow {
        final LinearLayout line=row(), detail=column(), meta=row();
        final CheckBox mark=check("");
        final ImageView image=new ImageView(MainActivity.this);
        final TextView name=text("",15,INK), sub=text("",13,MUTED);
        final Button format=button("");
        volatile JSONObject bound;
        Bitmap picture;
        MediaRow() {
            line.setTag(this);
            line.setMinimumHeight(dp(86));
            line.setPadding(0,dp(9),0,dp(9));
            line.addView(mark,new LinearLayout.LayoutParams(dp(30),dp(56)));
            image.setBackground(shape(0xfff1f4f2,0));
            image.setClipToOutline(true);
            line.addView(image,new LinearLayout.LayoutParams(dp(56),dp(56)));
            name.setSingleLine();
            name.setEllipsize(android.text.TextUtils.TruncateAt.END);
            name.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
            sub.setSingleLine();
            sub.setEllipsize(android.text.TextUtils.TruncateAt.END);
            detail.addView(name);
            meta.addView(sub,flex());
            format.setTextSize(13);
            format.setPadding(dp(3),0,0,0);
            format.setMinHeight(0);
            format.setMinimumHeight(0);
            format.setMaxWidth(dp(144));
            format.setSingleLine();
            format.setEllipsize(android.text.TextUtils.TruncateAt.END);
            format.setCompoundDrawablePadding(dp(3));
            meta.addView(format,new LinearLayout.LayoutParams(-2,dp(36)));
            detail.addView(meta);
            LinearLayout.LayoutParams params=flex();
            params.leftMargin=dp(12);
            line.addView(detail,params);
        }
        void bind(int i,JSONObject item) {
            boolean saved=showSaved, editable=!controller.deleting && (saved || !controller.busy);
            String title=item.optString("title","Media");
            String uri=item.optString("uri");
            if (saved && title.isEmpty()) title=item.optString("name");
            mark.setEnabled(editable);
            mark.setVisibility(saved && !selecting?View.GONE:View.VISIBLE);
            mark.setContentDescription("Select "+title);
            mark.setChecked(saved?marked.contains(uri):controller.batch.checked(i));
            mark.setOnClickListener(v->{
                if (saved) {
                    if (mark.isChecked()) marked.add(uri); else marked.remove(uri);
                    if (marked.isEmpty()) selecting=false;
                } else if (!controller.busy) {
                    controller.batch.check(i,mark.isChecked());
                }
                refreshRows();
            });
            name.setText(title);
            name.setOnClickListener(v->{
                if (!editable) return;
                if (saved && !selecting) open(uri);
                else mark.performClick();
            });
            View.OnLongClickListener select=saved && editable?v->{
                if (!selecting) { marked.add(uri); setSelecting(true); }
                else mark.performClick();
                return true;
            }:null;
            for (View target : new View[]{line,name,sub,image}) {
                target.setOnLongClickListener(select);
                target.setLongClickable(select!=null);
            }
            line.setOnClickListener(v->name.performClick());
            sub.setText(metadata(item));
            sub.setOnClickListener(v->name.performClick());
            if (bound!=item) {
                bound=item;
                picture=null;
                image.setScaleType(ImageView.ScaleType.CENTER);
                image.setImageResource(R.drawable.ic_media);
                loadPreview(item,this);
            }
            image.setContentDescription((saved?(selecting?"Select ":"Open "):"Preview ")+title);
            image.setOnClickListener(v->{
                if (saved) { name.performClick(); return; }
                String output=controller.batch.completed.get(i);
                if (output!=null) { open(output); return; }
                AlertDialog.Builder d=new AlertDialog.Builder(MainActivity.this).setTitle(item.optString("title"));
                if (picture!=null) {
                    ImageView full=new ImageView(MainActivity.this);
                    full.setAdjustViewBounds(true);
                    full.setMaxHeight(dp(320));
                    full.setImageBitmap(picture);
                    d.setView(full);
                }
                d.setPositiveButton("OK",null).show();
            });
            String output=saved?uri:controller.batch.completed.get(i);
            format.setEnabled(editable);
            format.setAlpha(editable?1:0.5f);
            format.setVisibility(saved?View.GONE:View.VISIBLE);
            sub.setTextColor(MUTED);
            if (!saved) {
                if (output!=null) {
                    sub.setText("Saved");
                    sub.setTextColor(GREEN);
                }
                JSONObject choice=choice(item,i);
                format.setId(i==0?R.id.output_format:View.NO_ID);
                format.setText(formatLabel(choice));
                format.setContentDescription("Format for "+title+", "+choice.optString("label"));
                format.setCompoundDrawablesWithIntrinsicBounds(0,0,R.drawable.ic_expand,0);
                format.setOnClickListener(v->chooseFormat(i));
            }
        }
        void show(Bitmap bitmap) {
            picture=bitmap;
            image.setScaleType(ImageView.ScaleType.CENTER_CROP);
            image.setImageBitmap(bitmap);
        }
    }
    private JSONObject choice(JSONObject item,int index) {
        return item.optJSONArray("formats").optJSONObject(controller.batch.qualities.getOrDefault(index,0));
    }
    private void loadPreview(JSONObject item,MediaRow holder) {
        String uri=item.optString("uri");
        String encoded=item.optString("thumbnail");
        if (uri.isEmpty() && encoded.isEmpty()) return;
        String key=uri.isEmpty()?item.optString("key"):uri;
        Bitmap cached=bitmaps.get(key);
        if (cached!=null) { holder.show(cached); return; }
        previews.execute(()->{
            if (holder.bound!=item || Thread.currentThread().isInterrupted()) return;
            try {
                Bitmap bitmap;
                if (!uri.isEmpty()) {
                    bitmap=getContentResolver().loadThumbnail(Uri.parse(uri),new android.util.Size(256,256),null);
                } else {
                    byte[] bytes=Base64.decode(encoded,Base64.DEFAULT);
                    BitmapFactory.Options opts=new BitmapFactory.Options();
                    opts.inJustDecodeBounds=true;
                    BitmapFactory.decodeByteArray(bytes,0,bytes.length,opts);
                    opts.inSampleSize=1;
                    while (Math.max(opts.outWidth,opts.outHeight)/opts.inSampleSize>512) opts.inSampleSize*=2;
                    opts.inJustDecodeBounds=false;
                    bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.length,opts);
                }
                if (bitmap!=null) runOnUiThread(()->{
                    if (!isDestroyed() && holder.bound==item) {
                        bitmaps.put(key,bitmap);
                        holder.show(bitmap);
                    }
                });
            } catch (Exception ignored) { /* Keep the placeholder for providers without thumbnails. */ }
        });
    }
    private String conversionNote() {
        AppController.Batch batch = controller.batch;
        java.util.LinkedHashSet<String> notes = new java.util.LinkedHashSet<>();
        java.util.Set<Integer> selected = batch.selection;
        for (int i : selected) {
            String note = batch.videos.optJSONObject(i).optJSONArray("formats")
                .optJSONObject(batch.qualities.getOrDefault(i, 0)).optString("note");
            if (!note.isEmpty()) notes.add(note);
        }
        return String.join("\n", notes);
    }
    private void open(String value) {
        if (value.isEmpty()) return;
        try {
            Uri uri = Uri.parse(value);
            try (android.os.ParcelFileDescriptor ignored = getContentResolver().openFileDescriptor(uri, "r")) { }
            startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri, getContentResolver().getType(uri)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        } catch (Exception e) { Toast.makeText(this, "File unavailable or no compatible viewer installed.", Toast.LENGTH_SHORT).show(); }
    }
    void shareFiles(ArrayList<String> values) {
        if (sharing || controller.deleting) return;
        sharing = true;
        updateFooter();
        ArrayList<String> snapshot = new ArrayList<>(values);
        controller.shareWorker.execute(() -> {
            Intent chooser;
            try { chooser = MediaShare.chooser(getContentResolver(), snapshot, controller.knownSizes()); }
            catch (Exception e) { chooser = null; }
            Intent ready = chooser;
            runOnUiThread(() -> {
                sharing = false;
                if (isFinishing() || isDestroyed() || !isResumedForShare) return;
                updateFooter();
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
        Button choose = button("Choose"), clear = button("Clear");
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
    private int dp(float value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout column() { LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL); return layout; }
    private LinearLayout row() { LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.HORIZONTAL); layout.setGravity(Gravity.CENTER_VERTICAL); return layout; }
    private TextView text(String value, int size, int color) { TextView text = new TextView(this); text.setText(value); text.setTextSize(size); text.setTextColor(color); text.setLineSpacing(dp(2), 1); return text; }
    private LinearLayout.LayoutParams flex() { return new LinearLayout.LayoutParams(0,-2,1); }
    private View rule(LinearLayout owner) {
        View divider=new View(this);
        divider.setBackgroundColor(LINE);
        owner.addView(divider,new LinearLayout.LayoutParams(-1,1));
        return divider;
    }
    private CheckBox check(String description) {
        CheckBox box=new CheckBox(this);
        box.setSaveEnabled(false);
        box.setContentDescription(description);
        box.setPadding(0,0,0,0);
        box.setButtonDrawable(R.drawable.check);
        box.setButtonTintList(null);
        box.setMinHeight(dp(44));
        return box;
    }
    private android.graphics.drawable.RippleDrawable buttonSurface(int color,int stroke) {
        return new android.graphics.drawable.RippleDrawable(
            android.content.res.ColorStateList.valueOf(color==GREEN?0x33ffffff:0x1824593f),shape(color,stroke),null);
    }
    private Button button(String value) {
        Button button=new Button(this);
        button.setAllCaps(false);
        button.setText(value);
        button.setTextSize(14);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setMinHeight(dp(44));
        button.setMinimumHeight(dp(44));
        button.setPadding(dp(12),0,dp(12),0);
        button.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        button.setLetterSpacing(0);
        button.setTextColor(GREEN);
        button.setBackground(buttonSurface(BG,0));
        button.setStateListAnimator(null);
        return button;
    }
    private GradientDrawable shape(int color, int stroke) {
        GradientDrawable drawable = new GradientDrawable(); drawable.setColor(color); drawable.setCornerRadius(dp(7));
        if (stroke != 0) drawable.setStroke(dp(1), stroke); return drawable;
    }
    private void gap(LinearLayout parent, int size) { parent.addView(new View(this), new LinearLayout.LayoutParams(1, dp(size))); }
}

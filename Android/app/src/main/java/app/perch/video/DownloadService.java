package app.perch.video;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.os.IBinder;
import android.os.PowerManager;

public final class DownloadService extends Service {
    private static final String CHANNEL = "downloads";
    private PowerManager.WakeLock wakeLock;
    private AppController controller;
    private boolean completed;
    @Override public void onCreate() {
        super.onCreate();
        controller = ((PerchApplication)getApplication()).controller();
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, "Downloads", NotificationManager.IMPORTANCE_LOW));
    }
    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && "cancel".equals(intent.getAction())) {
            controller.cancel(); return START_NOT_STICKY;
        }
        startForeground(1, notification(-1));
        PowerManager power = getSystemService(PowerManager.class);
        wakeLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Perch:Download");
        wakeLock.acquire(30 * 60 * 1000L);
        controller.download(this);
        return START_NOT_STICKY;
    }
    private Notification notification(int progress) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent cancel = PendingIntent.getService(this, 1, new Intent(this, DownloadService.class).setAction("cancel"), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        String action = controller.isLocal() ? "Converting" : "Downloading";
        return new Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_download)
            .setContentTitle("Perch").setContentText(action + (progress < 0 ? "…" : " · " + progress + "%"))
            .setContentIntent(open).setOnlyAlertOnce(true).setOngoing(true)
            .setProgress(100, Math.max(progress, 0), progress < 0)
            .addAction(new Notification.Action.Builder(null, "Cancel", cancel).build()).build();
    }
    void updateProgress(int value) { startForeground(1, notification(value)); }
    void complete() {
        completed = true;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }
    @Override public void onTimeout(int startId, int type) { controller.cancel(); complete(); }
    @Override public void onDestroy() {
        if (!completed && controller.busy) controller.cancel();
        if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent intent) { return null; }
}

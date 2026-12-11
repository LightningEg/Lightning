package org.lightning.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import com.chaquo.python.Python;

/** Keeps Lightning listening for the PC while the app is in the background and the ledger is away or a pairing is
 *  open, for ten minutes after leaving the app (a hand-back already arriving, up to thirty: background_note decides,
 *  r64 11AG). Shows that it does; stops itself once nothing needs it, or when Android's time limit ends it. */
public final class SyncService extends Service {
    private static final String CHANNEL = "sync";
    private static final String STOP = "org.lightning.app.SYNC_STOP";
    private static volatile boolean running;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private long startedAt;
    private int lastStart;  // the newest start: a stop ends the service only if no newer start is on its way  // when this listening began (elapsed time): background_note ends it after its minutes

    /** The window is back (BT-11AE). A stop sent as a command runs after any start already on its way, so the service
     *  has called startForeground first; stopService could end it before that, which Android punishes by closing the
     *  app. A start still on its way when this runs stops itself at its first check. */
    static void stop(Context context) {
        if (!running) return;
        try {
            context.startService(new Intent(context, SyncService.class).setAction(STOP));
        } catch (RuntimeException refused) {
            // not allowed now: the service's own check stops it within a minute
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        running = true;
    }

    private Notification notification(String text) {
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
        return builder.setSmallIcon(R.drawable.ic_lightning).setContentTitle("Lightning").setContentText(text)
                .setContentIntent(open).setOngoing(true).build();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        lastStart = startId;
        if (Build.VERSION.SDK_INT >= 26) {
            getSystemService(NotificationManager.class).createNotificationChannel(
                    new NotificationChannel(CHANNEL, "Your ledger and your PC", NotificationManager.IMPORTANCE_LOW));
        }
        if (intent != null && STOP.equals(intent.getAction())) {
            finish();
            return START_NOT_STICKY;
        }
        String note = intent != null && intent.getStringExtra("note") != null ? intent.getStringExtra("note") : "";
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(1, notification(note), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            } else {
                startForeground(1, notification(note));
            }
        } catch (RuntimeException refused) {
            // BT-11AE: Android refused (a start from the background, or Android 15's daily data-sync time is used up).
            // The PC hands back the next time Lightning is open here; closing the app would help nobody.
            Log.w("Lightning", "The data-sync service could not start", refused);
            stopSelfResult(startId);
            return START_NOT_STICKY;
        }
        if (startedAt == 0) startedAt = SystemClock.elapsedRealtime();
        handler.removeCallbacksAndMessages(null);
        handler.post(this::check);
        return START_NOT_STICKY;
    }

    /** Every minute: still needed? Update the text, or stop. */
    private void check() {
        new Thread(() -> {
            String note;
            long minutes = (SystemClock.elapsedRealtime() - startedAt) / 60_000;
            try {
                note = Python.getInstance().getModule("lightning_android").callAttr("background_note", minutes).toString();
            } catch (Throwable error) {
                note = "";
            }
            String text = note;  // reminders are ReminderJobService's (IT-11J): this service only moves data
            handler.post(() -> {
                if (text.isEmpty() || MainActivity.inFront) {
                    finish();
                } else {
                    getSystemService(NotificationManager.class).notify(1, notification(text));
                    handler.postDelayed(this::check, 60_000);
                }
            });
        }, "lightning-sync-check").start();
    }

    private void finish() {
        startedAt = 0;
        handler.removeCallbacksAndMessages(null);
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelfResult(lastStart);  // r64: a start queued meanwhile keeps it, so it is never ended before startForeground
    }

    @Override
    public void onTimeout(int startId, int fgsType) {
        stopSelf();  // Android 15's daily limit for data sync: the PC hands back when Lightning is open again
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacksAndMessages(null);
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}

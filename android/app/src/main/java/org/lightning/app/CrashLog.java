package org.lightning.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.util.Log;
import java.io.File;
import java.io.FileOutputStream;
import java.io.FileInputStream;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;

/** BT-11AE: when the app closes on an uncaught error, or SafetyNet sends the window back to Home after one, the stack
 *  trace is kept in app-private storage; the next start offers to send it (the person's choice, by their own mail or
 *  chat app). It holds where the app stopped, the version and the Android release: no amounts, names or profile data.
 *  Without it a crash leaves no trace at all. */
final class CrashLog {
    private static final String FILE = "crash-last.txt";
    private static final long KEEP = 64 * 1024;  // a few traces; an older, longer file starts again
    private static volatile boolean installed;
    private static volatile String version = "?";

    private CrashLog() {
    }

    /** Idempotent; the app class calls it first, before any window or service. */
    static void install(Context context) {
        if (installed) return;
        installed = true;
        Context app = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        version = versionName(app);
        Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
            // One of Lightning's own background threads (each does one self-contained job): its job is lost, the app
            // goes on (owner, 2026-12-11). Any other thread, or a third error in a minute: Android closes the app.
            if (thread != android.os.Looper.getMainLooper().getThread() && thread.getName().startsWith("lightning-")
                    && SafetyNet.take(error)) {
                record(app, thread, error, "Recovered: a background job stopped, the app went on");
                Log.e("Lightning", "A background job stopped: the app goes on", error);
                return;
            }
            record(app, thread, error, "The app closed");
            if (previous != null) previous.uncaughtException(thread, error);
        });
    }

    /** Adds one trace to the file the next start offers. */
    static synchronized void record(Context context, Thread thread, Throwable error, String what) {
        File target = new File(context.getFilesDir(), FILE);
        boolean append = target.length() < KEEP;
        try (FileOutputStream out = new FileOutputStream(target, append)) {
            out.write(details(thread, error, what).getBytes(StandardCharsets.UTF_8));
        } catch (Throwable ignored) {
            // nothing more can be done while the process ends
        }
    }

    static String details(Thread thread, Throwable error, String what) {
        return what + "\nLightning " + version + " · Android " + Build.VERSION.RELEASE + " (API "
                + Build.VERSION.SDK_INT + ") · " + Build.MANUFACTURER + " " + Build.MODEL + "\n" + "Thread: "
                + thread.getName() + " · " + new java.util.Date() + "\n\n" + where(error) + "\n";
    }

    /** Where it stopped: each error's kind and its frames (Python's too, as Chaquopy adds them), never its
     *  message, which can hold a value from the person's data (r64: the Data safety answer rests on this). A
     *  Python error keeps only its type, the word before the colon. */
    static String where(Throwable error) {
        StringBuilder out = new StringBuilder();
        java.util.Set<Throwable> seen = java.util.Collections.newSetFromMap(new java.util.IdentityHashMap<>());
        for (Throwable e = error; e != null && seen.add(e); e = e.getCause()) {
            out.append(e == error ? "" : "Caused by: ").append(e.getClass().getName());
            String message = e.getMessage();
            if (e.getClass().getName().startsWith("com.chaquo.python") && message != null) {
                String kind = message.split(":", 2)[0].trim();
                if (kind.matches("[A-Za-z_][A-Za-z0-9_.]{0,80}")) out.append(" (").append(kind).append(")");
            }
            out.append("\n");
            StackTraceElement[] frames = e.getStackTrace();
            for (int i = 0; i < Math.min(frames.length, 40); i++) out.append("\tat ").append(frames[i]).append("\n");
        }
        return out.toString();
    }

    /** At the next start: "Lightning hit a problem last time. Send the details?" once, then the file is gone. */
    static void offer(Activity activity) {
        File kept = new File(activity.getFilesDir(), FILE);
        if (!kept.isFile()) return;
        String details;
        try (FileInputStream in = new FileInputStream(kept)) {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            for (int read; (read = in.read(chunk)) > 0; ) bytes.write(chunk, 0, read);
            details = new String(bytes.toByteArray(), StandardCharsets.UTF_8);
        } catch (Throwable unreadable) {
            details = "";
        }
        kept.delete();
        if (details.isEmpty()) return;
        boolean arabic = "ar".equals(activity.getResources().getConfiguration().getLocales().get(0).getLanguage());
        String text = details;
        try {
            new AlertDialog.Builder(activity)
                    .setTitle(arabic ? "لايتنينج واجه مشكلة" : "Lightning hit a problem")
                    .setMessage(arabic
                            ? "آخر مرة لايتنينج واجه مشكلة. فلوسك وبياناتك في أمان. تبعتلنا التفاصيل علشان نصلحها؟ مفيهاش مبالغ ولا أسماء، بس المكان اللي حصلت فيه المشكلة."
                            : "Last time, Lightning hit a problem. Your money and data are safe. Send us the details so we can fix it? They hold no amounts or names, only where it happened.")
                    .setPositiveButton(arabic ? "ابعت التفاصيل" : "Send details", (dialog, which) -> send(activity, text))
                    .setNegativeButton(arabic ? "مش دلوقتي" : "Not now", null)
                    .show();
        } catch (RuntimeException closing) {
            // the window is closing: the details are dropped rather than shown later
        }
    }

    static void send(Activity activity, String details) {
        Intent mail = new Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_EMAIL, new String[]{"hello@lightningeg.com"})
                .putExtra(Intent.EXTRA_SUBJECT, "Lightning hit a problem")
                .putExtra(Intent.EXTRA_TEXT, details);
        try {
            activity.startActivity(Intent.createChooser(mail, null));
        } catch (android.content.ActivityNotFoundException none) {
            // no app can send text: nothing to open
        }
    }

    private static String versionName(Context context) {
        try {
            return context.getPackageManager().getPackageInfo(context.getPackageName(), 0).versionName;
        } catch (Exception unknown) {
            return "?";
        }
    }
}

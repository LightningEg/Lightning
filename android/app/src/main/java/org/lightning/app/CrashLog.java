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

/** BT-11AE: when the app closes on an uncaught error, the stack trace is kept in app-private storage; the next start
 *  offers to send it (the person's choice, by their own mail or chat app). It holds where the app stopped, the
 *  version and the Android release: no amounts, names or profile data. Without it a crash leaves no trace at all. */
final class CrashLog {
    private static final String FILE = "crash-last.txt";
    private static volatile boolean installed;

    private CrashLog() {
    }

    /** Idempotent; the app class calls it first, before any window or service. */
    static void install(Context context) {
        if (installed) return;
        installed = true;
        File target = new File(context.getFilesDir(), FILE);
        String version = versionName(context);
        Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
            try (FileOutputStream out = new FileOutputStream(target)) {
                String text = "Lightning " + version + " · Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT
                        + ") · " + Build.MANUFACTURER + " " + Build.MODEL + "\n" + "Thread: " + thread.getName() + " · "
                        + new java.util.Date() + "\n\n" + Log.getStackTraceString(error);
                out.write(text.getBytes(StandardCharsets.UTF_8));
            } catch (Throwable ignored) {
                // nothing more can be done while the process ends
            }
            if (previous != null) previous.uncaughtException(thread, error);
        });
    }

    /** At the next start: "Lightning closed by itself last time. Send the details?" once, then the file is gone. */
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
                    .setTitle(arabic ? "لايتنينج اتقفل لوحده" : "Lightning closed by itself")
                    .setMessage(arabic
                            ? "آخر مرة لايتنينج اتقفل لوحده. فلوسك وبياناتك في أمان. تبعتلنا التفاصيل علشان نصلحه؟ مفيهاش مبالغ ولا أسماء، بس المكان اللي التطبيق وقف فيه."
                            : "Last time, Lightning closed by itself. Your money and data are safe. Send us the details so we can fix it? They hold no amounts or names, only where the app stopped.")
                    .setPositiveButton(arabic ? "ابعت التفاصيل" : "Send details", (dialog, which) -> send(activity, text))
                    .setNegativeButton(arabic ? "مش دلوقتي" : "Not now", null)
                    .show();
        } catch (RuntimeException closing) {
            // the window is closing: the details are dropped rather than shown later
        }
    }

    private static void send(Activity activity, String details) {
        Intent mail = new Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_EMAIL, new String[]{"hello@lightningeg.com"})
                .putExtra(Intent.EXTRA_SUBJECT, "Lightning closed by itself")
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

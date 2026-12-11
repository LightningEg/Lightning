package org.lightning.app;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;

/** BT-11AE (owner, 2026-12-11: "reload Home, limited"). An unexpected error on the screen's thread, or on one of
 *  Lightning's own background threads, is written to the crash log and the window goes back to Home instead of the
 *  app closing. Twice a minute at most: a third error means something is truly broken, and Android closes the app as
 *  it would have (a frozen screen is worse than a closed one). Errors while Android builds a window or a service, and
 *  running out of memory, are never caught: the window would be half made. */
final class SafetyNet {
    private static final int MOST = 2;
    private static final long WINDOW = 60_000;
    private static final long[] recent = new long[MOST];
    private static int next;

    private SafetyNet() {
    }

    /** Runs the screen's thread inside a loop that catches what escapes a task, then goes on with the next one. */
    static void install(Context context) {
        Context app = context.getApplicationContext();
        new Handler(Looper.getMainLooper()).post(() -> {
            while (true) {
                try {
                    Looper.loop();
                    return;  // the main looper never quits while the process lives
                } catch (Throwable error) {
                    if (!take(error)) throw rethrown(error);  // the default handler: crash log, then Android closes it
                    CrashLog.record(app, Thread.currentThread(), error, "Recovered: the window went back to Home");
                    Log.e("Lightning", "An error on the screen's thread: back to Home", error);
                    MainActivity.backHome();
                }
            }
        });
    }

    /** Whether this error may be survived: not while Android builds a component, not out of memory, and not more
     *  than twice in a minute. */
    static synchronized boolean take(Throwable error) {
        if (!survivable(error)) return false;
        long now = SystemClock.elapsedRealtime();
        long oldest = recent[next];
        if (oldest != 0 && now - oldest < WINDOW) return false;
        recent[next] = now;
        next = (next + 1) % MOST;
        return true;
    }

    static boolean survivable(Throwable error) {
        for (Throwable cause = error; cause != null; cause = cause.getCause()) {
            if (cause instanceof OutOfMemoryError) return false;
            for (StackTraceElement frame : cause.getStackTrace()) {
                String type = frame.getClassName();
                String method = frame.getMethodName();
                if (("android.app.ActivityThread".equals(type) && (method.startsWith("handle") || method.startsWith("perform")))
                        || "android.app.Instrumentation".equals(type)) {
                    return false;  // inside onCreate, onResume, a service's start...: the component is half made
                }
            }
            if (cause.getCause() == cause) break;
        }
        return true;
    }

    private static RuntimeException rethrown(Throwable error) {
        if (error instanceof RuntimeException) return (RuntimeException) error;
        if (error instanceof Error) throw (Error) error;
        return new RuntimeException(error);
    }
}

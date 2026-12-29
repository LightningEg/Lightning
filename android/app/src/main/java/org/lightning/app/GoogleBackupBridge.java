package org.lightning.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

/** What GoogleBackupAgent noted, for the Python side (lightning_android.AndroidGoogleBackup). */
public final class GoogleBackupBridge {
    static volatile Context app;

    private GoogleBackupBridge() {}

    /** Android 9 and later encrypt a backup with the phone's screen lock; before that nothing is offered. */
    public static boolean available() {
        return app != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P;
    }

    private static SharedPreferences notes() {
        return app.getSharedPreferences(GoogleBackupAgent.PREFS, Context.MODE_PRIVATE);
    }

    /** When Android last took the folder, in milliseconds, or 0. */
    public static long last() {
        return notes().getLong(GoogleBackupAgent.LAST, 0);
    }

    public static boolean tooBig() {
        return notes().getBoolean(GoogleBackupAgent.TOO_BIG, false);
    }
}

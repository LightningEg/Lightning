package org.lightning.app;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.provider.Telephony;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;

/**
 * Bank SMS for the Python side (lightning.sms_imports.SmsSource, adapted in lightning_android.py): whether
 * Lightning may read SMS, the system's permission question, the inbox since a time, and texts shared into the
 * app. Nothing here keeps a message: Python reads them into the locked profile's review and forgets them.
 */
public final class SmsBridge {
    static final int REQUEST_SMS = 2;
    private static final int MAX_MESSAGES = 500;
    static volatile Activity activity;
    private static final List<String> shared = new ArrayList<>();

    private SmsBridge() {}

    public static String permission() {
        Activity current = activity;
        if (!active(current)) return "unavailable";
        return current.checkSelfPermission(Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED
                ? "granted" : "not_granted";
    }

    private static boolean active(Activity current) {
        return current != null && current == activity && !current.isFinishing() && !current.isDestroyed();
    }

    private static void ask(Activity current) {
        if (!active(current)) return;
        try {
            current.requestPermissions(new String[]{Manifest.permission.READ_SMS}, REQUEST_SMS);
            current.getSharedPreferences("lightning-privacy", Activity.MODE_PRIVATE)
                    .edit().putBoolean("asked_sms", true).apply();
        } catch (RuntimeException unavailable) {
            // The window can close while the WebView request is being delivered. Leave Allow available.
        }
    }

    /** The phone's question, or, once Android stops asking (refused twice, or "Don't ask again"), Lightning's App
     *  info, where SMS is turned on by hand (r64, 11AI: the declaration's reviewer tries refusing). Returns which. */
    public static String request() {
        Activity current = activity;
        if (!active(current)) return "unavailable";
        android.content.SharedPreferences prefs = current.getSharedPreferences("lightning-privacy", Activity.MODE_PRIVATE);
        boolean askedBefore = prefs.getBoolean("asked_sms", false);
        if (askedBefore && !current.shouldShowRequestPermissionRationale(Manifest.permission.READ_SMS)) {
            current.runOnUiThread(() -> {
                if (!active(current)) return;
                try {
                    current.startActivity(new android.content.Intent(
                            android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            android.net.Uri.fromParts("package", current.getPackageName(), null)));
                } catch (RuntimeException none) {
                    ask(current);
                }
            });
            return "settings";
        }
        current.runOnUiThread(() -> ask(current));
        return "asked";
    }

    /** The inbox after `afterMs` from supported financial senders, oldest first, as JSON [[sender, body, receivedMs], …]. */
    public static String since(long afterMs, String[] senders) {
        JSONArray out = new JSONArray();
        Activity current = activity;
        if (current == null || senders.length == 0 || !"granted".equals(permission())) return out.toString();
        String[] columns = {Telephony.Sms.ADDRESS, Telephony.Sms.BODY, Telephony.Sms.DATE};
        String[] args = new String[senders.length + 1];
        args[0] = Long.toString(afterMs);
        System.arraycopy(senders, 0, args, 1, senders.length);
        String selection = "date > ? AND address COLLATE NOCASE IN ("
                + android.text.TextUtils.join(",", java.util.Collections.nCopies(senders.length, "?")) + ")";
        try (Cursor cursor = current.getContentResolver().query(Telephony.Sms.Inbox.CONTENT_URI, columns,
                selection, args, Telephony.Sms.DATE + " ASC")) {
            if (cursor == null) return out.toString();
            while (out.length() < MAX_MESSAGES && cursor.moveToNext()) {
                JSONArray row = new JSONArray();
                row.put(cursor.isNull(0) ? "" : cursor.getString(0));
                String body = cursor.isNull(1) ? "" : cursor.getString(1);
                row.put(body.length() <= 1000 ? body : ""); // Keep the date for the cursor, never a partial message.
                row.put(cursor.getLong(2));
                out.put(row);
            }
        } catch (RuntimeException unavailable) {
            // A revoked permission or a failed provider query must not publish a partial batch.
            return "[]";
        }
        return active(current) && "granted".equals(permission()) ? out.toString() : "[]";
    }

    static void share(String text) {
        if (text == null || text.trim().isEmpty()) return;
        synchronized (shared) {
            if (shared.size() < 50) shared.add(text.length() > 4000 ? text.substring(0, 4000) : text);
        }
    }

    /** Texts shared into Lightning since the last call, as a JSON array; the list is emptied. */
    public static String takeShared() {
        synchronized (shared) {
            JSONArray out = new JSONArray(shared);
            shared.clear();
            return out.toString();
        }
    }
}

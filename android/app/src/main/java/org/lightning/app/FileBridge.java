package org.lightning.app;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.widget.Toast;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Downloads for the Python side (lightning.runtime.phone_files, adapted in lightning_android.py, 2F). The WebView
 * saves nothing a page sends as an attachment, so the server writes the file into the app's own `outgoing/`
 * folder and offers it here; the system's "Save to" screen (works on every Android version, no storage
 * permission) lets the person choose Downloads, Drive or anywhere else. The file is deleted either way.
 */
public final class FileBridge {
    static final int REQUEST_SAVE = 3;
    static volatile Activity activity;
    private static File waiting;

    private FileBridge() {}

    /** Show "Save to" for a file in `outgoing/`; false when there is no screen to show it on. */
    public static boolean offer(String path, String name, String mimeType) {
        Activity current = activity;
        File file = new File(path);
        if (current == null || !outgoing(current, file)) return false;
        current.runOnUiThread(() -> {
            synchronized (FileBridge.class) {
                if (waiting != null) waiting.delete();  // a newer download replaces one still waiting
                waiting = file;
            }
            Intent save = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(mimeType == null || mimeType.isEmpty() ? "application/octet-stream" : mimeType)
                    .putExtra(Intent.EXTRA_TITLE, name);
            try {
                current.startActivityForResult(save, REQUEST_SAVE);
            } catch (android.content.ActivityNotFoundException none) {
                finish(current, null, false);
            }
        });
        return true;
    }

    /** Hand a file in `outgoing/` and one line of text to the app the person picks on Android's share screen (Ask AI).
     *  Android does not say when that app has read it, so the file stays until the next share or start. */
    public static boolean share(String path, String name, String mimeType, String text) {
        Activity current = activity;
        File file = new File(path);
        if (current == null || !outgoing(current, file)) return false;
        Uri address = ShareFiles.offer(current.getPackageName(), file, name, mimeType);
        Intent send = new Intent(Intent.ACTION_SEND).setType(mimeType)
                .putExtra(Intent.EXTRA_STREAM, address).putExtra(Intent.EXTRA_TEXT, text)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        send.setClipData(ClipData.newRawUri(name, address));  // what the read permission is granted through
        current.runOnUiThread(() -> {
            try {
                current.startActivity(Intent.createChooser(send, null));
            } catch (RuntimeException e) {
                CrashLog.record(current, Thread.currentThread(), e, "Recovered: share");
            }
        });
        return true;
    }

    /** Only a file Lightning itself just wrote into its private `outgoing/` folder ever leaves. */
    private static boolean outgoing(Activity current, File file) {
        File folder = new File(current.getFilesDir(), "outgoing");
        try {
            return folder.getCanonicalPath().equals(file.getCanonicalFile().getParent()) && file.isFile();
        } catch (IOException e) {
            return false;
        }
    }

    /** The "Save to" answer: copy the waiting file there, or just forget it; say which in the app's language. */
    static void finish(Activity current, Uri target, boolean arabic) {
        File file;
        synchronized (FileBridge.class) {
            file = waiting;
            waiting = null;
        }
        if (file == null) return;
        // r64, 11AH: copied on a worker, so a slow place (a cloud folder) never freezes the screen, and any error from
        // the place's app says "not saved" instead of closing Lightning.
        final File kept = file;
        new Thread(() -> {
            boolean saved = false;
            if (target != null) {
                try (InputStream in = new FileInputStream(kept);
                     OutputStream out = current.getContentResolver().openOutputStream(target, "w")) {
                    if (out != null) {
                        byte[] buffer = new byte[64 * 1024];
                        for (int read; (read = in.read(buffer)) > 0; ) out.write(buffer, 0, read);
                        saved = true;
                    }
                } catch (IOException | RuntimeException e) {
                    saved = false;
                }
            }
            kept.delete();
            String said = saved ? (arabic ? "اتحفظ." : "Saved.")
                    : target == null ? (arabic ? "متحفظش." : "Not saved.")
                    : (arabic ? "الملف متحفظش. جرّب مكان تاني." : "Could not save the file. Try another place.");
            current.runOnUiThread(() -> Toast.makeText(current.getApplicationContext(), said, Toast.LENGTH_SHORT).show());
        }, "lightning-file-save").start();
    }
}

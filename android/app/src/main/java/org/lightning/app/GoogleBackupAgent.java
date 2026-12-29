package org.lightning.app;

import android.app.backup.BackupAgent;
import android.app.backup.BackupDataInput;
import android.app.backup.BackupDataOutput;
import android.app.backup.FullBackupDataOutput;
import android.content.Context;
import android.os.Build;
import android.os.ParcelFileDescriptor;
import android.util.Base64;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import org.json.JSONObject;

/**
 * Android's nightly Google backup (3.3; `lightning.runtime.google_copy` decides what is in the folder). It takes
 * files/google-backup and nothing else (res/xml/data_extraction_rules.xml, backup_rules.xml), and only when Google
 * encrypts it with this phone's screen lock, or straight to a new phone beside this one.
 *
 * Android runs this without the app: no Python, no window. While it reads the folder, the hidden halves of the four
 * numbers lie in keys/, opened from the Keystore, because a Keystore key never leaves the phone. They are deleted after.
 */
public final class GoogleBackupAgent extends BackupAgent {
    static final String PREFS = "lightning-google-backup";
    static final String LAST = "last";
    static final String TOO_BIG = "too-big";
    private static final String BINDING = "lightning/hidden-recovery/v1:";  // four_numbers.HiddenKeys

    @Override
    public void onFullBackup(FullBackupDataOutput out) throws IOException {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return;  // no end-to-end encryption before Android 9
        int flags = out.getTransportFlags();
        boolean encrypted = (flags & FLAG_CLIENT_SIDE_ENCRYPTION_ENABLED) != 0;
        if (!encrypted && (flags & FLAG_DEVICE_TO_DEVICE_TRANSFER) == 0) return;
        File folder = new File(getFilesDir(), "google-backup");
        File halves = new File(folder, "keys");
        try {
            String[] copies = folder.list((where, name) -> name.endsWith(".lightning"));
            boolean kept = copies != null && copies.length > 0;
            if (kept) open(halves);
            super.onFullBackup(out);
            if (encrypted) note(kept ? System.currentTimeMillis() : 0, false);
        } finally {
            clear(halves);
        }
    }

    @Override
    public void onQuotaExceeded(long size, long quota) {
        note(0, true);
    }

    /** Each hidden half this phone can open, under its own name. One that does not open is left out: the password works. */
    private void open(File halves) throws IOException {
        File[] sealed = new File(getFilesDir(), "appdata/recovery").listFiles((where, name) -> name.endsWith(".json"));
        if (sealed == null) return;
        clear(halves);
        if (!halves.mkdirs()) throw new IOException("No room for the backup");
        for (File file : sealed) {
            String name = file.getName().substring(0, file.getName().length() - ".json".length());
            try {
                if (file.length() > 65536) continue;
                String payload = new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8))
                        .getString("sealed");
                String binding = Base64.encodeToString((BINDING + name).getBytes(StandardCharsets.US_ASCII), Base64.NO_WRAP);
                String data = new JSONObject(DeviceCredentialBridge.unprotect(payload, binding)).getString("data");
                try (FileOutputStream half = new FileOutputStream(new File(halves, name))) {
                    half.write(Base64.decode(data, Base64.NO_WRAP));
                }
            } catch (org.json.JSONException | IOException unreadable) {
                // Left out.
            }
        }
    }

    private static void clear(File halves) {
        File[] files = halves.listFiles();
        if (files != null) for (File file : files) file.delete();
        halves.delete();
    }

    /** What Settings › Backups says. These preferences are not in the backup. */
    private void note(long at, boolean tooBig) {
        getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putLong(LAST, at).putBoolean(TOO_BIG, tooBig).commit();
    }

    @Override
    public void onBackup(ParcelFileDescriptor before, BackupDataOutput data, ParcelFileDescriptor after) {}

    @Override
    public void onRestore(BackupDataInput data, int version, ParcelFileDescriptor after) {}
}

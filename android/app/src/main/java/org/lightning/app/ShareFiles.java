package org.lightning.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;
import java.security.SecureRandom;
import java.util.List;
import java.util.Locale;

/**
 * The one file the person is sharing (Ask AI's Excel file), readable only by the app they picked on Android's share
 * screen. The provider is not exported: an app can open this address only with the read permission that the share
 * itself grants. Nothing else of Lightning's can be reached here, and nothing can be written.
 */
public final class ShareFiles extends ContentProvider {
    private static File file;
    private static String key = "", name = "", type = "";

    /** Make `next` the shared file and give its address; the one shared before it is deleted. */
    static synchronized Uri offer(String packageName, File next, String nextName, String nextType) {
        if (file != null && !file.equals(next)) file.delete();
        byte[] random = new byte[16];
        new SecureRandom().nextBytes(random);
        StringBuilder text = new StringBuilder();
        for (byte b : random) text.append(String.format(Locale.ROOT, "%02x", b));
        file = next;
        key = text.toString();
        name = nextName;
        type = nextType;
        return new Uri.Builder().scheme("content").authority(packageName + ".share").appendPath(key).appendPath(name).build();
    }

    private static synchronized File at(Uri uri) {
        List<String> parts = uri.getPathSegments();
        return file != null && parts.size() == 2 && parts.get(0).equals(key) && file.isFile() ? file : null;
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public String getType(Uri uri) {
        return at(uri) == null ? null : type;
    }

    @Override
    public Cursor query(Uri uri, String[] columns, String where, String[] args, String order) {
        File shared = at(uri);
        String[] wanted = columns == null ? new String[] {OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE} : columns;
        MatrixCursor answer = new MatrixCursor(wanted, 1);
        if (shared == null) return answer;
        Object[] row = new Object[wanted.length];
        for (int i = 0; i < wanted.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(wanted[i])) row[i] = name;
            else if (OpenableColumns.SIZE.equals(wanted[i])) row[i] = shared.length();
        }
        answer.addRow(row);
        return answer;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File shared = at(uri);
        if (shared == null || !"r".equals(mode)) throw new FileNotFoundException("Not shared");
        return ParcelFileDescriptor.open(shared, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("Read only");
    }

    @Override
    public int delete(Uri uri, String where, String[] args) {
        throw new UnsupportedOperationException("Read only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String where, String[] args) {
        throw new UnsupportedOperationException("Read only");
    }
}

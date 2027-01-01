package online.zgcc.easydesk;

import android.content.*;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.UUID;

/** A private, read-only provider for the single current clipboard image. */
public final class ClipboardProvider extends ContentProvider {
    private static final String AUTHORITY = "online.zgcc.easydesk.clipboard";
    private static final String NAME = "[0-9a-f-]{36}\\.png";

    private static File directory(Context context) {
        return new File(context.getCacheDir(), "clipboard");
    }
    static Uri put(Context context, byte[] png) throws IOException {
        File dir = directory(context);
        if (!dir.isDirectory() && !dir.mkdir()) throw new IOException();
        File image = new File(dir, UUID.randomUUID()+".png");
        try (FileOutputStream stream = new FileOutputStream(image)) {
            stream.write(png);
        } catch (IOException e) {
            image.delete();
            throw e;
        }
        return new Uri.Builder().scheme("content").authority(AUTHORITY)
                .appendPath(image.getName()).build();
    }
    static void discardOlder(Context context, Uri current) {
        File[] entries = directory(context).listFiles();
        if (entries == null) return;
        for (File f : entries) {
            if (f.getName().matches(NAME) && (current == null || !f.getName().equals(current.getLastPathSegment())))
                f.delete();
        }
    }
    private File locate(Uri uri) {
        if (!AUTHORITY.equals(uri.getAuthority()) || uri.getPathSegments().size()!=1) return null;
        String leaf = uri.getLastPathSegment();
        if (leaf == null || !leaf.matches(NAME)) return null;
        File image = new File(directory(getContext()), leaf);
        return image.isFile() ? image : null;
    }
    @Override public boolean onCreate() { return true; }
    @Override public String getType(Uri uri) { return locate(uri)==null ? null : "image/png"; }
    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File image = locate(uri);
        if (!"r".equals(mode) || image == null) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(image, ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public Cursor query(Uri uri, String[] columns, String selection, String[] args, String order) {
        File image = locate(uri);
        if (image == null) return null;
        if (columns == null) columns = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor result = new MatrixCursor(columns);
        MatrixCursor.RowBuilder row = result.newRow();
        for (String col:columns) {
            if (OpenableColumns.DISPLAY_NAME.equals(col)) row.add("EasyDesk.png");
            else if (OpenableColumns.SIZE.equals(col)) row.add(image.length());
            else row.add(null);
        }
        return result;
    }
    @Override public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri, ContentValues v, String s, String[] a) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String s, String[] a) { throw new UnsupportedOperationException(); }
}

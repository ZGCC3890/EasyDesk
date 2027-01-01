package online.zgcc.easydesk;

import android.content.*;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

/** Observe new text and images only during a negotiated, foreground remote desktop. */
final class ClipboardSource implements ClipboardManager.OnPrimaryClipChangedListener {
    private static final int TEXT_LIMIT = 192 * 1024, IMAGE_LIMIT = 16 * 1024 * 1024;
    private final MainActivity owner;
    private final ClipboardManager board;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ThreadPoolExecutor worker = new ThreadPoolExecutor(1, 1, 10, TimeUnit.SECONDS,
        new ArrayBlockingQueue<>(1), new ThreadPoolExecutor.DiscardOldestPolicy());
    private volatile int epoch, revision;
    private volatile byte[] payload;
    private long observed, since;
    private boolean listening, session;

    ClipboardSource(MainActivity owner) {
        this.owner = owner;
        board = owner.getSystemService(ClipboardManager.class);
        worker.allowCoreThreadTimeOut(true);
    }

    void session(boolean enabled) {
        session = enabled;
        since = System.currentTimeMillis();
        observed = 0;
        subscribe(0);
    }

    void subscribe(int id) {
        if (listening) board.removePrimaryClipChangedListener(this);
        epoch = session ? id : 0;
        revision++;
        payload = null;
        worker.getQueue().clear();
        listening = epoch > 0;
        if (listening) {
            board.addPrimaryClipChangedListener(this);
            // Catch a copy made while switching apps. Never import pre-session history.
            inspect(false);
        }
    }

    @Override public void onPrimaryClipChanged() { inspect(false); }

    void inspect(boolean manual) {
        if (epoch <= 0 || !listening || !owner.hasWindowFocus()) return;
        try {
            ClipDescription description = board.getPrimaryClipDescription();
            if (description == null) { if (manual) report("empty"); return; }
            long stamp = description.getTimestamp();
            if (!manual && (stamp < since || stamp <= observed)) return;
            observed = stamp;
            int serial = ++revision, id = epoch;
            payload = null;
            if (description.getExtras() != null &&
                description.getExtras().getBoolean(ClipDescription.EXTRA_IS_SENSITIVE, false)) {
                if (manual) report("sensitive");
                return;
            }
            if (!manual && ClipboardReceiver.isRemote(description)) return;
            if (description.hasMimeType("text/uri-list")) {
                if (manual) report("unsupported");
                return;
            }
            boolean image = description.hasMimeType("image/*");
            if (!image && !description.hasMimeType("text/plain")) {
                if (manual) report("unsupported");
                return;
            }
            ClipData clip = board.getPrimaryClip();
            if (clip == null || clip.getItemCount() != 1 || clip.getItemAt(0).getIntent() != null
                    || clip.getDescription().getTimestamp() != stamp) {
                if (manual) report("unsupported");
                return;
            }
            ClipData.Item item = clip.getItemAt(0);
            Uri uri = item.getUri();
            if (uri == null && item.getText() != null) {
                byte[] bytes = item.getText().toString().getBytes(StandardCharsets.UTF_8);
                if (bytes.length > TEXT_LIMIT) report("size");
                else if (bytes.length > 0) publish(id, serial, 1, bytes);
                else if (manual) report("empty");
            } else if (image && uri != null && "content".equals(uri.getScheme())) {
                worker.execute(() -> image(uri, id, serial));
            } else if (manual) report("unsupported");
        } catch (RuntimeException e) { report("format"); }
    }

    private void image(Uri uri, int id, int serial) {
        try (InputStream in = owner.getContentResolver().openInputStream(uri);
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            if (in == null) throw new IOException();
            byte[] buffer = new byte[32768];
            for (int n; (n = in.read(buffer)) >= 0;) {
                if (serial != revision || epoch != id) return;
                if (out.size() + n > IMAGE_LIMIT) throw new TooLarge();
                out.write(buffer, 0, n);
            }
            byte[] raw = out.toByteArray();
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(raw, 0, raw.length, opts);
            if (opts.outWidth <= 0 || opts.outHeight <= 0) throw new IOException();
            if ((long)opts.outWidth * opts.outHeight > 24000000L) throw new TooLarge();
            if (!"image/png".equals(opts.outMimeType)) {
                Bitmap bitmap = BitmapFactory.decodeByteArray(raw, 0, raw.length);
                if (bitmap == null) throw new IOException();
                out.reset();
                try {
                    if (!bitmap.compress(Bitmap.CompressFormat.PNG, 100, out)) throw new IOException();
                    if (out.size() > IMAGE_LIMIT) throw new TooLarge();
                    raw = out.toByteArray();
                } finally { bitmap.recycle(); }
            }
            byte[] png = raw;
            main.post(() -> publish(id, serial, 2, png));
        } catch (IOException | RuntimeException e) {
            main.post(() -> {
                if (serial == revision && epoch == id) report(e instanceof TooLarge ? "size" : "format");
            });
        }
    }

    private static final class TooLarge extends IOException {}

    private void report(String reason) {
        owner.js("window.nativeClipStatus?.("+epoch+",'"+reason+"')");
    }

    private void publish(int id, int serial, int kind, byte[] data) {
        if (serial != revision || epoch != id || !owner.hasWindowFocus()) return;
        payload = data;
        owner.js("window.nativeClip?.("+id+","+serial+","+kind+","+data.length+")");
    }

    // Pulled in bounded blocks by the JS bridge. Plaintext never enters executable JS source.
    String read(int id, int serial, int offset) {
        byte[] bytes = payload;
        if (id != epoch || serial != revision || bytes == null || offset < 0 || offset >= bytes.length)
            return "";
        int count = Math.min(49152, bytes.length - offset);
        String result = Base64.encodeToString(bytes, offset, count, Base64.NO_WRAP);
        if (offset + count == bytes.length && serial == revision && bytes == payload) payload = null;
        return result;
    }

    void close() { session(false); worker.shutdownNow(); }
}

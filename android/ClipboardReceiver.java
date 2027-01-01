package online.zgcc.easydesk;

import android.content.ClipData;
import android.content.ClipDescription;
import android.os.PersistableBundle;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.util.Base64;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;

/** Only the foreground desktop subscription can write the Android system clipboard. */
final class ClipboardReceiver {
    private static final String ORIGIN = "online.zgcc.easydesk.remote";

    static boolean isRemote(ClipDescription description) {
        PersistableBundle extras = description.getExtras();
        return extras != null && extras.getBoolean(ORIGIN, false);
    }

    private final Context app;
    private volatile boolean focused;
    private volatile int epoch;
    private byte[] pending;
    private int offset, kind;

    ClipboardReceiver(Context context) { app = context.getApplicationContext(); }

    void focus(boolean value) {
        focused = value;
        if (!value) subscribe(0);
    }

    synchronized boolean subscribe(int id) {
        pending = null;
        offset = 0;
        epoch = focused ? id : 0;
        return id == epoch;
    }

    synchronized boolean receive(int id, int type, int length, int position, String encoded) {
        if (!focused || id<=0 || id!=epoch || encoded.length()>65536) return false;
        int limit = type==1 ? 192*1024 : type==2 ? 16*1024*1024 : 0;
        if (length<=0 || length>limit || position<0) return false;
        try {
            if (position==0) {
                pending = new byte[length];
                kind = type;
                offset = 0;
            }
            if (pending==null || kind!=type || offset!=position || length!=pending.length) return false;
            byte[] block = Base64.decode(encoded, Base64.NO_WRAP);
            if (block.length==0 || block.length>length-offset) return false;
            System.arraycopy(block, 0, pending, offset, block.length);
            offset += block.length;
            if (offset!=length) return true;
            byte[] complete = pending;
            pending = null;
            ClipData clip;
            Uri uri = null;
            if (kind==1) {
                String text = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(complete)).toString();
                clip = ClipData.newPlainText("EasyDesk", text);
            } else {
                BitmapFactory.Options opts = new BitmapFactory.Options();
                opts.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(complete, 0, complete.length, opts);
                if (!"image/png".equals(opts.outMimeType) || opts.outWidth<=0 || opts.outHeight<=0
                    || (long)opts.outWidth*opts.outHeight>24000000L) return false;
                uri = ClipboardProvider.put(app, complete);
                clip = ClipData.newUri(app.getContentResolver(), "EasyDesk", uri);
            }
            if (!focused || epoch!=id) return false;
            PersistableBundle metadata = new PersistableBundle();
            metadata.putBoolean(ORIGIN, true);
            clip.getDescription().setExtras(metadata);
            app.getSystemService(ClipboardManager.class).setPrimaryClip(clip);
            ClipboardProvider.discardOlder(app, uri);
            return true;
        } catch (Exception ex) {
            pending = null;
            return false;
        }
    }
}

package online.zgcc.easydesk;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.view.Choreographer;
import android.view.Surface;
import android.webkit.WebView;
import androidx.webkit.WebMessageCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import java.util.Collections;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.widget.FrameLayout;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayDeque;

/** The WebView authenticates and reassembles access units. Only the picture goes
 * to SurfaceView. All codec state and buffer ownership live on one looper. */
final class VideoSurface implements SurfaceHolder.Callback {
    private final MainActivity owner;
    private final View viewport;
    private final SurfaceView view;
    private final HandlerThread thread = new HandlerThread("EasyDeskVideo");
    private final Handler worker;
    private volatile int active;
    private boolean visible;
    private volatile boolean binary;
    private volatile long period = 16_666_667L;
    private Decoder decoder;

    VideoSurface(MainActivity owner, View viewport, FrameLayout frame) {
        this.owner = owner;
        this.viewport = viewport;
        view = new SurfaceView(owner);
        view.setVisibility(View.GONE);
        view.setFocusable(false);
        view.getHolder().addCallback(this);
        frame.addView(view, new FrameLayout.LayoutParams(1, 1));
        thread.start();
        worker = new Handler(thread.getLooper());
    }

    // Restrict the binary endpoint to the bundled top-level application.
    void connect(WebView web) {
        if (Build.VERSION.SDK_INT < 29 ||
                !WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) ||
                !WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_ARRAY_BUFFER)) return;
        String origin = android.net.Uri.parse(MainActivity.ORIGIN).buildUpon().path("").build().toString();
        WebViewCompat.addWebMessageListener(web, "EasyVideo", Collections.singleton(origin),
            (sender, message, source, main, reply) -> {
                if (main && message.getType() == WebMessageCompat.TYPE_ARRAY_BUFFER)
                    submit(message.getArrayBuffer());
            });
        binary = true;
    }

    boolean supported() { return binary; }

    void position(int token, double x, double y, double w, double h) {
        if (token != active || !Double.isFinite(x+y+w+h) || w <= 0 || h <= 0 || w > 32 || h > 32) return;
        if (viewport.getDisplay() != null) {
            float hz = viewport.getDisplay().getRefreshRate();
            if (hz >= 24 && hz <= 480) period = Math.round(1_000_000_000d / hz);
        }
        int width = viewport.getWidth(), height = viewport.getHeight();
        if (width <= 0 || height <= 0) return;
        FrameLayout.LayoutParams p = (FrameLayout.LayoutParams)view.getLayoutParams();
        p.width = Math.max(1, (int)Math.round(width*w));
        p.height = Math.max(1, (int)Math.round(height*h));
        view.setLayoutParams(p);
        view.setTranslationX((float)(x*width));
        view.setTranslationY((float)(y*height));
        if (view.getVisibility() != View.VISIBLE) view.setVisibility(View.VISIBLE);
        if (visible) attach(token, view.getHolder().getSurface());
    }

    void begin(int token, boolean hevc, int width, int height, int angle) {
        // The bridge enqueues begin and all inputs in FIFO order on this looper.
        // Surface creation happens independently on the UI looper.
        active = token;
        worker.post(() -> {
            reset();
            if (active != token) return;
            decoder = new Decoder(token, hevc, width, height, angle);
        });
    }

    private void submit(byte[] data) {
        // Big-endian header in the space previously occupied by the frame envelope.
        if (data == null || data.length < 19 || data.length > 4194304 + 64) return;
        ByteBuffer header = ByteBuffer.wrap(data);
        int token = header.getInt();
        long stamp = (long)header.getDouble();
        int size = header.getInt(), offset = header.getShort() & 0xffff;
        if (token != active || stamp < 0 || offset < 18 || offset > 64 ||
                size < 1 || size > data.length - offset) return;
        worker.post(() -> {
            if (decoder != null && token == active && decoder.token == token)
                decoder.feed(new Unit(stamp, data, offset, size));
        });
    }

    void end(int token) {
        if (active != token) return;
        active = 0;
        view.setVisibility(View.GONE);
        worker.post(this::reset);
    }

    void destroy() {
        active = 0;
        view.getHolder().removeCallback(this);
        worker.post(this::reset);
        thread.quitSafely();
    }

    private void reset() {
        Decoder old = decoder;
        decoder = null;
        if (old != null) old.close();
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        visible = true;
        attach(active, holder.getSurface());
    }

    private void attach(int token, Surface surface) {
        worker.post(() -> {
            if (decoder != null && decoder.token == token && active == token) decoder.start(surface);
        });
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {}

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        visible = false;
        int token = active;
        worker.post(() -> {
            if (decoder != null && decoder.token == token) decoder.fail("surface");
        });
    }

    private static final class Unit {
        final long timestamp;
        final byte[] data;
        final int offset, size;
        Unit(long stamp, byte[] bytes, int offset, int size) {
            timestamp = stamp;
            data = bytes;
            this.offset = offset;
            this.size = size;
        }
    }

    private final class Decoder extends MediaCodec.Callback {
        final int token, width, height, angle;
        final String mime;
        final ArrayDeque<Unit> queue = new ArrayDeque<>();
        final ArrayDeque<Integer> available = new ArrayDeque<>();
        int queuedBytes, pending = -1;
        long pendingStamp;
        final Choreographer vsync = Choreographer.getInstance();
        final Choreographer.FrameCallback flush = at -> flushOutput();
        long lastRender;
        MediaCodec codec;

        Decoder(int token, boolean hevc, int width, int height, int angle) {
            this.token = token;
            this.width = width;
            this.height = height;
            this.angle = angle;
            mime = hevc ? MediaFormat.MIMETYPE_VIDEO_HEVC : MediaFormat.MIMETYPE_VIDEO_AVC;
        }

        void start(Surface surface) {
            if (codec != null || active != token) return;
            try {
                if (!surface.isValid() || Build.VERSION.SDK_INT < 29) { fail("invalid surface"); return; }
                MediaFormat f = MediaFormat.createVideoFormat(mime, width, height);
                f.setInteger(MediaFormat.KEY_PRIORITY, 0);
                f.setInteger(MediaFormat.KEY_ROTATION, angle * 90);
                f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 4194304);
                for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                    if (info.isEncoder() || info.isAlias() || !info.isHardwareAccelerated()) continue;
                    boolean match = false;
                    for (String type : info.getSupportedTypes()) if (type.equalsIgnoreCase(mime)) match = true;
                    if (!match) continue;
                    MediaCodecInfo.CodecCapabilities caps = info.getCapabilitiesForType(mime);
                    if (!caps.getVideoCapabilities().isSizeSupported(width, height)) continue;
                    boolean low = Build.VERSION.SDK_INT >= 30 && caps.isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_LowLatency);
                    if (low) f.setInteger(MediaFormat.KEY_LOW_LATENCY, 1);
                    codec = MediaCodec.createByCodecName(info.getName());
                    codec.setCallback(this, worker);
                    codec.configure(f, surface, null, 0);
                    codec.start();
                    return;
                }
                fail("unsupported codec");
            } catch (IOException | RuntimeException e) { fail("configure " + e.getClass().getSimpleName()); }
        }

        void feed(Unit unit) {
            // Dropping a compressed delta would break the reference chain. Restart
            // with a fresh IDR instead if the Surface or codec stops taking input.
            if (queue.size() >= 24 || queuedBytes + unit.data.length > 8388608) { fail("input backlog"); return; }
            queue.addLast(unit);
            queuedBytes += unit.data.length;
            pump();
        }

        private void pump() {
            try {
                while (!available.isEmpty() && !queue.isEmpty()) {
                    int index = available.removeFirst();
                    Unit u = queue.removeFirst();
                    queuedBytes -= u.data.length;
                    ByteBuffer input = codec.getInputBuffer(index);
                    if (input == null || input.capacity() < u.size) { fail("input size"); return; }
                    input.clear();
                    input.put(u.data, u.offset, u.size);
                    codec.queueInputBuffer(index, 0, u.size, u.timestamp, 0);
                }
            } catch (RuntimeException e) { fail("input " + e.getClass().getSimpleName()); }
        }

        @Override public void onInputBufferAvailable(MediaCodec c, int index) {
            if (c != codec || active != token) return;
            available.addLast(index);
            pump();
        }
        @Override public void onOutputBufferAvailable(MediaCodec c, int index, MediaCodec.BufferInfo info) {
            if (c != codec || active != token) return;
            try {
                if ((info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0) {
                    c.releaseOutputBuffer(index, false);
                    return;
                }
                // Reference frames are always decoded. Only superseded display
                // buffers may be skipped. Never wait for vsync on an idle stream.
                boolean scheduled = pending != -1;
                if (scheduled) {
                    c.releaseOutputBuffer(pending, false);
                    notifyView(pendingStamp, false);
                }
                pending = index;
                pendingStamp = info.presentationTimeUs;
                if (System.nanoTime() - lastRender >= period * 3 / 4) {
                    if (scheduled) vsync.removeFrameCallback(flush);
                    flushOutput();
                } else if (!scheduled) vsync.postFrameCallback(flush);
            } catch (RuntimeException e) { fail("output " + e.getClass().getSimpleName()); }
        }
        void flushOutput() {
            if (codec == null || active != token || pending < 0) return;
            try {
                lastRender = System.nanoTime();
                codec.releaseOutputBuffer(pending, lastRender);
                pending = -1;
                notifyView(pendingStamp, true);
            } catch (RuntimeException e) { fail("render " + e.getClass().getSimpleName()); }
        }
        @Override public void onOutputFormatChanged(MediaCodec c, MediaFormat f) {}
        @Override public void onError(MediaCodec c, MediaCodec.CodecException e) {
            if (codec == c) fail("codec " + e.getErrorCode());
        }
        void notifyView(long stamp, boolean render) {
            owner.runOnUiThread(() -> {
                if (token == active && !owner.isDestroyed())
                    owner.js("window.nativeVideoFrame?.("+token+","+stamp+","+render+")");
            });
        }
        void fail(String reason) {
            if (decoder != this) return;
            android.util.Log.w("EasyDeskVideo", "Decoder reset: " + reason);
            reset();
            notifyView(-1, false);
        }
        void close() {
            vsync.removeFrameCallback(flush);
            if (codec != null) {
                MediaCodec old = codec;
                codec = null;
                try { old.release(); } catch (RuntimeException ignored) {}
            }
            queue.clear();
            available.clear();
        }
    }
}

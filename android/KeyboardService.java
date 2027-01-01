package online.zgcc.easydesk;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.content.Intent;
import android.view.KeyEvent;
import android.view.accessibility.AccessibilityEvent;
import java.lang.ref.WeakReference;

/** Optional pre-policy keyboard stage. Never asks for window data or accessibility events. */
public final class KeyboardService extends AccessibilityService {
    private static volatile KeyboardService service;
    private static WeakReference<KeyCapture> sink = new WeakReference<>(null);
    private boolean requested;

    static boolean connected() { return service != null; }

    static boolean select(String id) {
        KeyboardService current = service;
        if (current == null) return false;
        try { return current.getSoftKeyboardController().switchToInputMethod(id); }
        catch (SecurityException | IllegalStateException unavailable) { return false; }
    }

    // Lifecycle, flag changes and key callbacks all run on the main looper.
    static void route(KeyCapture target, boolean on) {
        if (on) sink = new WeakReference<>(target);
        else if (sink.get() == target) sink.clear();
        if (service != null) service.update();
    }

    private void update() {
        KeyCapture target = sink.get();
        boolean active = target != null && target.active();
        if (active == requested) return;
        AccessibilityServiceInfo info = getServiceInfo();
        if (info == null) return;
        info.eventTypes = 0;
        if (active) info.flags |= AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS;
        else info.flags &= ~AccessibilityServiceInfo.FLAG_REQUEST_FILTER_KEY_EVENTS;
        setServiceInfo(info);
        requested = active;
    }

    @Override public void onServiceConnected() {
        service = this;
        requested = false;
        update();
        LayoutSession.get(this).service(true);
    }

    @Override protected boolean onKeyEvent(KeyEvent event) {
        KeyCapture target = sink.get();
        return requested && target != null && target.accept(event, "priority");
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {}
    @Override public void onInterrupt() {
        KeyCapture target = sink.get();
        if (target != null) target.release();
    }
    private void disconnect() {
        if (service != this) return;
        service = null;
        requested = false;
        onInterrupt();
        LayoutSession.get(this).service(false);
    }

    @Override public boolean onUnbind(Intent intent) {
        disconnect();
        return super.onUnbind(intent);
    }

    @Override public void onDestroy() {
        disconnect();
        super.onDestroy();
    }
}

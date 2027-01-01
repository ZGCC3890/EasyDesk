package online.zgcc.easydesk;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Build;
import android.view.Window;
import android.view.WindowManager;
import android.view.InputDevice;
import android.view.KeyEvent;
import org.json.JSONObject;
import java.util.HashMap;
import java.util.Map;

/** Normalize the Android event once regardless of which input stage received it. */
final class KeyCapture {
    private final MainActivity owner;
    private final boolean windowCapture;
    private boolean enabled, foreground, focused, typing;
    private boolean ready = true;
    private final Map<String, String> held = new HashMap<>();

    KeyCapture(MainActivity owner) {
        this.owner = owner;
        windowCapture = Build.VERSION.SDK_INT >= Build.VERSION_CODES.BAKLAVA
            && Build.VERSION.SDK_INT_FULL >= Build.VERSION_CODES_FULL.BAKLAVA_1
            && owner.checkSelfPermission(Manifest.permission.CAPTURE_KEYBOARD)
                == PackageManager.PERMISSION_GRANTED;
    }

    String mode() {
        if (windowCapture) return "capture";
        return KeyboardService.connected() ? "priority" : "window";
    }

    private boolean inSession() {
        return enabled && foreground && focused && owner.hasWindowFocus() && !owner.isDestroyed();
    }

    boolean active() { return inSession() && !typing; }

    void layoutReady(boolean value) {
        if (ready && !value) release();
        ready = value;
    }

    void typing(boolean value) {
        if (typing == value) return;
        typing = value;
        update();
    }

    void enabled(boolean value) {
        enabled = value;
        update();
    }

    void foreground(boolean value) {
        foreground = value;
        update();
    }

    void focus(boolean value) {
        focused = value;
        update();
    }

    private void update() {
        boolean on = active();
        if (!on) release();
        if (windowCapture) {
            Window window = owner.getWindow();
            WindowManager.LayoutParams attrs = window.getAttributes();
            if (attrs.hasKeyboardCapture() != on) {
                attrs.setKeyboardCaptureEnabled(on);
                window.setAttributes(attrs);
            }
        }
        // Window capture and the user-enabled accessibility filter cover different policy stages.
        KeyboardService.route(this, on);
        LayoutSession.get(owner).request(owner, inSession(), typing);
    }

    void release() {
        if (held.isEmpty()) return;
        held.clear();
        owner.js("window.nativeBlur?.()");
    }

    boolean accept(KeyEvent e, String stage) {
        if (!active()) return false;
        int key = e.getKeyCode(), scan = e.getScanCode();
        int action = e.getAction();
        if (action != KeyEvent.ACTION_DOWN && action != KeyEvent.ACTION_UP) return false;
        if ((e.getFlags() & (KeyEvent.FLAG_SOFT_KEYBOARD | KeyEvent.FLAG_VIRTUAL_HARD_KEY)) != 0)
            return false;
        if (key == KeyEvent.KEYCODE_POWER || (key == KeyEvent.KEYCODE_UNKNOWN && scan == 0))
            return false;

        InputDevice device = e.getDevice();
        boolean keyboard = e.isFromSource(InputDevice.SOURCE_KEYBOARD)
            || (device != null && device.supportsSource(InputDevice.SOURCE_KEYBOARD));
        // Some physical keyboards expose a second consumer-control interface.
        boolean external = device != null && !device.isVirtual() &&
            (android.os.Build.VERSION.SDK_INT < 29 ? keyboard : device.isExternal());
        if (!keyboard && !(external && scan != 0)) return false;
        if (e.isFromSource(InputDevice.SOURCE_MOUSE) || e.isFromSource(InputDevice.SOURCE_TOUCHPAD)) return false;
        // A dock or a built-in keyboard can be non-external. Only real keyboard
        // scancodes enter the remapper. Android back gestures stay local.
        if (key == KeyEvent.KEYCODE_BACK && (scan == 0 || device == null || device.isVirtual()
                || (!external && device.getKeyboardType() != InputDevice.KEYBOARD_TYPE_ALPHABETIC
                    && !device.supportsSource(InputDevice.SOURCE_DPAD)))) return false;

        // Capture stays requested during recovery. Never forward physical events
        // into a remote session while the opted-in keyboard route is incomplete.
        if (!ready) return true;
        String slot = e.getDeviceId()+":"+(scan != 0 ? "s"+scan : "k"+key);
        String descriptor = held.get(slot);
        String phase;
        if (action == KeyEvent.ACTION_UP) {
            if (descriptor == null) return "priority".equals(stage);
            phase = "up";
            held.remove(slot);
        } else if (descriptor != null) {
            if (e.getRepeatCount() == 0) return true;
            phase = "repeat";
        } else {
            if (e.getRepeatCount() != 0) return "priority".equals(stage);
            phase = "down";
            descriptor = device == null ? "device-"+e.getDeviceId() : device.getDescriptor();
            held.put(slot, descriptor);
        }
        // Repeat timing is shared by all control surfaces. Keep Android's repeat stream local.
        if (phase.equals("repeat")) return true;
        String name = KeyEvent.keyCodeToString(key).replaceFirst("^KEYCODE_", "");
        char label = e.getDisplayLabel();
        String display = label == 0 ? "" : String.valueOf(label);
        owner.js("window.nativeKey?.("+JSONObject.quote(descriptor)+","+scan+","+key+","+
            JSONObject.quote(phase)+","+JSONObject.quote(name)+","+JSONObject.quote(display)+","+
            JSONObject.quote(windowCapture && !"priority".equals(stage) ? "capture" : stage)+")");
        return true;
    }
}

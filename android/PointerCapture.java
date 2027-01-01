package online.zgcc.easydesk;

import android.os.Build;
import android.view.*;
import org.json.JSONArray;
import org.json.JSONException;
import static android.view.MotionEvent.*;

/** Handles both Android cursor events and indirect, multi-contact touchpad surfaces. */
final class PointerCapture {
    private final MainActivity owner;
    private final View view;
    private final int[] origin = new int[2];
    private JSONArray excluded;
    private boolean drag, local, padGesture;
    private int buttons;

    PointerCapture(MainActivity owner, View view) {
        this.owner = owner;
        this.view = view;
    }

    void area(String json) {
        try {
            excluded = json.isEmpty() ? null : new JSONArray(json);
        } catch (JSONException ignored) {
            excluded = null;
        }
        if (excluded == null) {
            reset();
            view.setPointerIcon(null);
        }
    }

    void reset() {
        buttons = 0;
        drag = local = padGesture = false;
    }

    boolean remoteArea(MotionEvent event) {
        if (excluded == null || local || !owner.hasWindowFocus()) return false;
        view.getLocationOnScreen(origin);
        return drag || inside((event.getRawX()-origin[0])/view.getWidth(),
                              (event.getRawY()-origin[1])/view.getHeight());
    }

    private boolean inside(float x, float y) {
        if (x < 0 || y < 0 || x >= 1 || y >= 1) return false;
        for (int i=0; i<excluded.length(); i++) {
            JSONArray r = excluded.optJSONArray(i);
            if (r != null && x >= r.optDouble(0) && y >= r.optDouble(1)
                    && x <= r.optDouble(2) && y <= r.optDouble(3)) return false;
        }
        return true;
    }

    boolean accept(MotionEvent e) {
        if (excluded == null || !owner.hasWindowFocus() || view.getWidth() == 0 || view.getHeight() == 0)
            return false;
        boolean pad = e.isFromSource(InputDevice.SOURCE_TOUCHPAD);
        boolean mouse = e.isFromSource(InputDevice.SOURCE_MOUSE) || e.getToolType(0) == TOOL_TYPE_MOUSE;
        if (!mouse && !pad) return false;
        int a = e.getActionMasked();
        boolean swipe = Build.VERSION.SDK_INT >= 34 && e.getClassification() == CLASSIFICATION_TWO_FINGER_SWIPE;
        if (pad && !mouse && e.getToolType(0) == TOOL_TYPE_FINGER && !swipe &&
                e.getButtonState() == 0 && a != ACTION_SCROLL && (padGesture || a == ACTION_DOWN)) {
            padGesture = a != ACTION_UP && a != ACTION_CANCEL;
            int i = a == ACTION_MOVE ? 0 : e.getActionIndex();
            int end = a == ACTION_MOVE ? e.getPointerCount() : i+1;
            for (; i < end; i++) {
                owner.js("window.nativeContact?.("+a+","+e.getPointerId(i)+","+e.getX(i)+","+e.getY(i)+")");
            }
            return true;
        }
        view.getLocationOnScreen(origin);
        float x = (e.getRawX()-origin[0])/view.getWidth();
        float y = (e.getRawY()-origin[1])/view.getHeight();
        if (mouse) {
            PointerIcon icon = remoteArea(e) ? PointerIcon.getSystemIcon(owner, PointerIcon.TYPE_NULL) : null;
            if (icon != view.getPointerIcon()) view.setPointerIcon(icon);
        }
        boolean end = a == ACTION_UP || a == ACTION_CANCEL || a == ACTION_BUTTON_RELEASE;
        if (a == ACTION_DOWN && !drag) local = !inside(x,y);
        if (local || (!drag && !inside(x,y))) {
            if (end) local = false;
            return false;
        }
        float vertical = e.getAxisValue(AXIS_VSCROLL);
        float horizontal = e.getAxisValue(AXIS_HSCROLL);
        if (swipe || a == ACTION_SCROLL) {
            float unit = 32 * view.getResources().getDisplayMetrics().density;
            if (swipe && vertical == 0 && horizontal == 0) {
                vertical = -e.getAxisValue(AXIS_GESTURE_SCROLL_Y_DISTANCE) / unit;
                horizontal = e.getAxisValue(AXIS_GESTURE_SCROLL_X_DISTANCE) / unit;
            }
            // Scroll axes describe a gesture, not a new cursor position.
            if (vertical != 0 || horizontal != 0)
                owner.js("window.nativeWheel?.("+vertical+","+horizontal+")");
            return true;
        } else {
            int state = e.getButtonState() & 7;
            switch (a) {
                case ACTION_DOWN: buttons = state == 0 ? BUTTON_PRIMARY : state; break;
                case ACTION_BUTTON_PRESS: buttons = state | (e.getActionButton() & 7); break;
                case ACTION_BUTTON_RELEASE: buttons = state & ~e.getActionButton(); break;
                case ACTION_UP: case ACTION_CANCEL: buttons = 0; break;
                case ACTION_MOVE: if (state != 0) buttons = state; break;
                case ACTION_HOVER_MOVE: case ACTION_HOVER_ENTER: buttons = state; break;
                default: return false;
            }
            drag = buttons != 0;
        }
        float dx = 0, dy = 0;
        if (a == ACTION_MOVE || a == ACTION_HOVER_MOVE) {
            dx = e.getAxisValue(AXIS_RELATIVE_X);
            dy = e.getAxisValue(AXIS_RELATIVE_Y);
            for (int i = 0; i < e.getHistorySize(); i++) {
                dx += e.getHistoricalAxisValue(AXIS_RELATIVE_X, i);
                dy += e.getHistoricalAxisValue(AXIS_RELATIVE_Y, i);
            }
        }
        owner.js("window.nativePointer?.("+x+","+y+","+buttons+","+
                (dx/view.getWidth())+","+(dy/view.getHeight())+")");
        return true;
    }
}

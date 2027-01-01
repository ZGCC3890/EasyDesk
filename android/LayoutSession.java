package online.zgcc.easydesk;

import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.database.ContentObserver;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.inputmethod.InputMethodInfo;
import android.view.inputmethod.InputMethodManager;
import org.json.JSONObject;
import java.lang.ref.WeakReference;

/** One foreground owner, one saved IME. All transitions run on the main looper. */
final class LayoutSession {
    private static final String PREVIOUS = "previous", AUTO = "auto";
    private static LayoutSession instance;
    private final Context app;
    private final SharedPreferences prefs;
    private final InputMethodManager manager;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final String id;
    private WeakReference<MainActivity> owner = new WeakReference<>(null);
    private LayoutInputMethod input;
    private boolean requested, typing, connected, enabled, physical, relinquished, observing;
    private boolean waiting;
    private enum Phase { IDLE, SWITCHING, ACTIVE, RESTORING, FAILED, RESTORE_FAILED }
    private Phase phase = Phase.IDLE;
    private final Runnable verify = this::verifySwitch;
    // Observe the platform's actual selection, including changes while the window stays focused.
    private final ContentObserver changes = new ContentObserver(main) {
        @Override public void onChange(boolean selfChange, Uri uri) {
            MainActivity activity = owner.get();
            if (observing && activity != null && !activity.isDestroyed()) refresh(activity);
        }
    };

    static LayoutSession get(Context context) {
        if (instance == null) instance = new LayoutSession(context.getApplicationContext());
        return instance;
    }

    private LayoutSession(Context context) {
        app = context;
        prefs = app.getSharedPreferences("layout", Context.MODE_PRIVATE);
        manager = app.getSystemService(InputMethodManager.class);
        id = new ComponentName(app, LayoutInputMethod.class).flattenToShortString();
        connected = KeyboardService.connected();
    }

    private String current() {
        InputMethodInfo info = manager.getCurrentInputMethodInfo();
        return info == null ? "" : info.getId();
    }

    private String previous() { return prefs.getString(PREVIOUS, ""); }
    private boolean auto() { return prefs.getBoolean(AUTO, false); }
    private void forget() {
        if (prefs.contains(PREVIOUS)) prefs.edit().remove(PREVIOUS).apply();
    }

    void refresh(MainActivity activity) {
        if (Build.VERSION.SDK_INT < 36) return;
        if (owner.get() != activity) {
            requested = typing = relinquished = false;
            observe(false);
            owner = new WeakReference<>(activity);
        }
        connected = KeyboardService.connected();
        physical = activity.getResources().getConfiguration().keyboard == Configuration.KEYBOARD_QWERTY;
        enabled = manager.getEnabledInputMethodList().stream().anyMatch(i -> id.equals(i.getId()));
        sync();
    }

    private void observe(boolean on) {
        if (on == observing) return;
        observing = on;
        if (on) {
            for (String key : new String[]{ Settings.Secure.DEFAULT_INPUT_METHOD, Settings.Secure.ENABLED_INPUT_METHODS })
                app.getContentResolver().registerContentObserver(Settings.Secure.getUriFor(key), false, changes);
        } else app.getContentResolver().unregisterContentObserver(changes);
    }

    void request(MainActivity activity, boolean active, boolean editing) {
        if (Build.VERSION.SDK_INT < 36 || owner.get() != activity) return;
        if (requested == active && typing == editing) return;
        if (requested != active) relinquished = false;
        requested = active;
        typing = editing;
        observe(requested);
        sync();
    }

    boolean textMethodReady(MainActivity activity) {
        if (Build.VERSION.SDK_INT < 36) return true;
        if (owner.get() != activity || !typing) return false;
        String now = current();
        if (now.isEmpty() || id.equals(now) || phase == Phase.SWITCHING) return false;
        if (phase == Phase.RESTORING) sync();
        return phase == Phase.IDLE;
    }

    void automatic(MainActivity activity, boolean on) {
        if (Build.VERSION.SDK_INT < 36 || owner.get() != activity) return;
        prefs.edit().putBoolean(AUTO, on).apply();
        relinquished = false;
        refresh(activity);
    }

    void service(boolean available) {
        if (Build.VERSION.SDK_INT < 36) return;
        connected = available;
        if (available) relinquished = false;
        sync();
    }

    void attach(LayoutInputMethod ime) { input = ime; }
    void detach(LayoutInputMethod ime) { if (input == ime) input = null; }

    void bound(LayoutInputMethod ime, String client) {
        if (ime != input || !id.equals(current())) return;
        boolean other = client != null && !app.getPackageName().equals(client);
        if (other) relinquished = true;
        if (!wanted() && previous().isEmpty() && client != null) ime.switchToPreviousInputMethod();
        else sync();
    }

    private boolean required() {
        MainActivity activity = owner.get();
        return requested && !typing && auto() && physical && activity != null
            && activity.hasWindowFocus() && !activity.isDestroyed();
    }

    private boolean wanted() {
        return required() && enabled && connected && !relinquished;
    }

    private void transition(Phase next) {
        if (phase == next) return;
        phase = next;
        main.removeCallbacks(verify);
        waiting = phase == Phase.SWITCHING || phase == Phase.RESTORING;
        if (waiting) main.postDelayed(verify, 450);
    }

    private void verifySwitch() {
        waiting = false;
        sync();
    }

    private void sync() {
        if (Build.VERSION.SDK_INT < 36) return;
        String now = current();
        boolean ours = id.equals(now);
        boolean want = wanted();
        // A switch is asynchronous. Keep the saved method and the original deadline
        // across fast focus changes, IME configuration callbacks and editor toggles.
        if (waiting && ((phase == Phase.SWITCHING && !ours) || (phase == Phase.RESTORING && ours))) {
            report();
            return;
        }
        if (ours && want) {
            transition(Phase.ACTIVE);
        } else if (ours) {
            String saved = previous();
            if (phase == Phase.RESTORING) {
                transition(Phase.RESTORE_FAILED);
                if (input != null && !saved.isEmpty()) input.restore(saved);
            } else if (phase != Phase.RESTORE_FAILED && !saved.isEmpty()) {
                transition(Phase.RESTORING);
                if (!KeyboardService.select(saved) && input != null) input.restore(saved);
            } else if (saved.isEmpty() && typing && input != null) {
                input.switchToPreviousInputMethod();
            }
        } else if (!want) {
            if (!now.isEmpty()) forget();
            transition(Phase.IDLE);
        } else if (phase == Phase.SWITCHING) {
            forget();
            transition(Phase.FAILED);
        } else if (phase == Phase.ACTIVE && !now.isEmpty()) {
            // Respect a deliberate user selection. Reclaim only on an explicit retry or a new session.
            forget();
            relinquished = true;
            transition(Phase.IDLE);
        } else if (now.isEmpty() || !prefs.edit().putString(PREVIOUS, now).commit()) {
            transition(Phase.FAILED);
        } else {
            transition(Phase.SWITCHING);
            if (!KeyboardService.select(id)) {
                forget();
                transition(Phase.FAILED);
            }
        }
        report();
    }

    private void report() {
        MainActivity activity = owner.get();
        if (activity == null || activity.isDestroyed()) return;
        boolean guard = required();
        String status;
        if (guard && !connected) status = "serviceOff";
        else if (guard && !enabled) status = "imeOff";
        else if (guard && relinquished) status = "manual";
        else switch (phase) {
            case ACTIVE: status = guard ? "active" : ""; break;
            case SWITCHING: status = "switching"; break;
            case RESTORING: status = "restoring"; break;
            case FAILED: status = "failed"; break;
            case RESTORE_FAILED: status = "restoreFailed"; break;
            default: status = "";
        }
        activity.layoutReady(!guard || "active".equals(status));
        activity.js("window.nativeLayout?.(" + auto()+","+connected+","+enabled+","+physical+","
                +JSONObject.quote(status)+","+guard+")");
    }
}

package online.zgcc.easydesk;

import android.inputmethodservice.InputMethodService;
import android.view.inputmethod.EditorInfo;

/** Carries a physical layout only. No input view, text retrieval or key handling. */
public final class LayoutInputMethod extends InputMethodService {
    @Override public void onCreate() {
        super.onCreate();
        LayoutSession.get(this).attach(this);
    }
    @Override public boolean onEvaluateInputViewShown() { return false; }
    @Override public boolean onEvaluateFullscreenMode() { return false; }
    @Override public void onBindInput() {
        super.onBindInput();
        LayoutSession.get(this).bound(this, null);
    }
    @Override public void onStartInput(EditorInfo info, boolean restarting) {
        super.onStartInput(info, restarting);
        LayoutSession.get(this).bound(this, info.packageName);
    }
    void restore(String saved) {
        try { switchInputMethod(saved); }
        catch (IllegalArgumentException unavailable) { switchToPreviousInputMethod(); }
    }
    @Override public void onDestroy() {
        LayoutSession.get(this).detach(this);
        super.onDestroy();
    }
}

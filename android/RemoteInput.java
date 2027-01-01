package online.zgcc.easydesk;

import android.content.Context;
import android.os.Build;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.*;
import org.json.JSONObject;

/** Focusable editor for the platform IME. Only committed text crosses the session boundary. */
final class RemoteInput extends View {
    private final MainActivity owner;
    private final View web;
    private final InputMethodManager manager;
    private final KeyCapture keys;
    private enum State { CLOSED, RESTORING, OPENING, SHOWN }
    private State state = State.CLOSED;
    private int generation, session;
    private final Runnable waitForMethod = this::openWhenReady;
    private final Runnable timeout = () -> {
        if (state == State.CLOSED || state == State.SHOWN) return;
        String error = state == State.RESTORING
            ? "未能恢复日常输入法，请检查系统输入法设置"
            : "系统没有显示输入法，请检查实体键盘的屏幕键盘设置";
        close(true);
        ownerMessage(error);
    };

    private void ownerMessage(String error) {
        owner.js("window.nativeImeError?.(" + JSONObject.quote(error) + ")");
    }

    RemoteInput(MainActivity owner, View web, KeyCapture keys) {
        super(owner);
        this.owner = owner;
        this.web = web;
        this.keys = keys;
        manager = (InputMethodManager) owner.getSystemService(Context.INPUT_METHOD_SERVICE);
        setFocusableInTouchMode(true);
        setImportantForAutofill(IMPORTANT_FOR_AUTOFILL_NO);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    @Override public boolean onCheckIsTextEditor() { return editing(); }

    private boolean editing() { return state == State.OPENING || state == State.SHOWN; }

    void show(boolean on) {
        if (!on) {
            close(true);
            return;
        }
        if (state != State.CLOSED || !hasWindowFocus()) return;
        state = State.RESTORING;
        keys.typing(true);
        owner.js("window.nativeIme?.(true)");
        postDelayed(timeout, 2500);
        post(waitForMethod);
    }

    private void openWhenReady() {
        if (state != State.RESTORING) return;
        if (!hasWindowFocus() || !isAttachedToWindow()) {
            close(false);
            return;
        }
        if (!LayoutSession.get(owner).textMethodReady(owner)) {
            postDelayed(waitForMethod, 40);
            return;
        }
        state = State.OPENING;
        if (!requestFocus()) {
            close(false);
            return;
        }
        final int ticket = session;
        post(() -> {
            if (ticket != session || !editing() || !isFocused() || !hasWindowFocus()) return;
            manager.restartInput(this);
            if (Build.VERSION.SDK_INT >= 30 && getWindowInsetsController() != null)
                getWindowInsetsController().show(WindowInsets.Type.ime());
            else manager.showSoftInput(this, 0);
        });
    }

    private void close(boolean hide) {
        if (state == State.CLOSED) return;
        boolean hadEditor = editing();
        state = State.CLOSED;
        session++;
        generation++;
        removeCallbacks(waitForMethod);
        removeCallbacks(timeout);
        if (hide && hadEditor) manager.hideSoftInputFromWindow(getWindowToken(), 0);
        if (isFocused()) web.requestFocus();
        keys.typing(false);
        owner.js("window.nativeIme?.(false)");
    }

    void update(boolean visible) {
        // A false inset while the old IME unbinds is not a dismissal.
        if (visible && state == State.OPENING) {
            state = State.SHOWN;
            removeCallbacks(timeout);
        } else if (!visible && state == State.SHOWN) {
            close(false);
        }
    }

    @Override protected void onFocusChanged(boolean focused, int direction, android.graphics.Rect previous) {
        super.onFocusChanged(focused, direction, previous);
        if (!focused && editing()) close(true);
    }

    @Override public InputConnection onCreateInputConnection(EditorInfo info) {
        if (!editing() || !LayoutSession.get(owner).textMethodReady(owner)) return null;
        info.inputType = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                       | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS;
        info.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_FULLSCREEN
                        | EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING | EditorInfo.IME_ACTION_NONE;
        info.initialSelStart = info.initialSelEnd = 0;
        final int id = ++generation;
        return new BaseInputConnection(this, true) {
            private boolean active() {
                return id == generation && editing() && hasWindowFocus() && isFocused();
            }
            private void submit(CharSequence text) {
                if (active() && text != null && text.length() != 0)
                    owner.js("window.nativeText?.("+JSONObject.quote(text.toString())+")");
                getEditable().clear();
            }
            @Override public boolean commitText(CharSequence text, int cursor) {
                submit(text);
                return true;
            }
            @Override public boolean finishComposingText() {
                submit(getEditable().toString());
                return super.finishComposingText();
            }
            @Override public boolean deleteSurroundingText(int before, int after) {
                if (getEditable().length() > 0) return super.deleteSurroundingText(before,after);
                if (active()) owner.js("window.nativeDelete?.("+before+","+after+")");
                return true;
            }
            @Override public boolean deleteSurroundingTextInCodePoints(int before, int after) {
                return deleteSurroundingText(before,after);
            }
            @Override public boolean performEditorAction(int action) {
                if (active()) owner.js("window.nativeText?.('\\n')");
                return true;
            }
            @Override public boolean sendKeyEvent(KeyEvent event) {
                if (!active()) return false;
                if (event.getAction() == KeyEvent.ACTION_MULTIPLE) submit(event.getCharacters());
                else owner.js("window.nativeSoftKey?.("+event.getKeyCode()+","+event.getAction()+","+
                              event.getRepeatCount()+")");
                return true;
            }
        };
    }
}

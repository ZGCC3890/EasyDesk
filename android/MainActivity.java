package online.zgcc.easydesk;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.view.*;
import android.webkit.*;
import org.json.JSONObject;
import java.io.*;
import java.util.*;

public final class MainActivity extends Activity {
    static final String ORIGIN = "https://appassets.androidplatform.net/";
    private WebView view;
    private VideoSurface video;
    private KeyCapture keys;
    private ClipboardReceiver clips;
    private ClipboardSource outgoing;
    private RemoteInput editor;
    private PointerCapture pointer;
    private boolean immersive, resumed;
    private WifiManager.WifiLock streamingWifi;
    private LocalTree tree;
    private SharedPreferences relay;
    private Updates updates;


    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        relay = getSharedPreferences("relay", MODE_PRIVATE);
        keys = new KeyCapture(this);
        clips = new ClipboardReceiver(this);
        outgoing = new ClipboardSource(this);
        tree = new LocalTree(this);
        view = new WebView(this) {
            @Override public PointerIcon onResolvePointerIcon(MotionEvent event,int index) {
                if (pointer != null && pointer.remoteArea(event))
                    return PointerIcon.getSystemIcon(getContext(),PointerIcon.TYPE_NULL);
                return super.onResolvePointerIcon(event,index);
            }
        };
        pointer = new PointerCapture(this,view);
        editor = new RemoteInput(this, view, keys);
        android.widget.FrameLayout frame=new android.widget.FrameLayout(this) {
            @Override public PointerIcon onResolvePointerIcon(MotionEvent event,int index) {
                if (pointer.remoteArea(event))
                    return PointerIcon.getSystemIcon(getContext(),PointerIcon.TYPE_NULL);
                return super.onResolvePointerIcon(event,index);
            }
            @Override public boolean dispatchKeyEventPreIme(KeyEvent event) {
                return keys.accept(event,"preIme") || super.dispatchKeyEventPreIme(event);
            }
        };
        frame.setBackgroundColor(0xff080d18);
        view.setBackgroundColor(android.graphics.Color.TRANSPARENT);
        video = new VideoSurface(this,view,frame);
        frame.addView(view);
        frame.addView(editor,new android.widget.FrameLayout.LayoutParams(1,1,Gravity.BOTTOM));
        view.requestFocus();
        setContentView(frame);
        getWindow().setStatusBarColor(0xfff5f7fb);
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            if(getWindow().getInsetsController()!=null)getWindow().getInsetsController().setSystemBarsAppearance(
                WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS,WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS);
            frame.setOnApplyWindowInsetsListener((v,insets)->{
                android.graphics.Insets p=insets.getInsets(WindowInsets.Type.systemBars()
                    |WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(p.left,p.top,p.right,p.bottom);
                editor.update(insets.isVisible(WindowInsets.Type.ime()));
                return WindowInsets.CONSUMED;
            });
        }
        if(Build.VERSION.SDK_INT<30)frame.getViewTreeObserver().addOnGlobalLayoutListener(()->{
            android.graphics.Rect r=new android.graphics.Rect();
            frame.getWindowVisibleDisplayFrame(r);
            editor.update(r.height()<frame.getRootView().getHeight()*0.78f);
        });
        WebSettings cfg=view.getSettings();
        cfg.setJavaScriptEnabled(true);
        cfg.setDomStorageEnabled(true);
        cfg.setAllowFileAccess(false);
        cfg.setAllowContentAccess(false);
        cfg.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        view.setOverScrollMode(View.OVER_SCROLL_NEVER);
        Bridge bridge = new Bridge();
        updates = new Updates(this, bridge.appVersion());
        view.addJavascriptInterface(bridge,"EasyNative");
        video.connect(view);
        view.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req){return true;}
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest req) {
                String url=req.getUrl().toString();
                if(url.startsWith(ORIGIN)){
                    String path=url.substring(ORIGIN.length());
                    if(path.matches("[a-z]+\\.(js|css|html|svg|json)")){
                        String mime=path.endsWith(".json")?"application/json":path.endsWith(".svg")?"image/svg+xml":path.endsWith(".css")?"text/css":
                            path.endsWith(".js")?"text/javascript":"text/html";
                        try {
                            Map<String,String> headers=new HashMap<>();
                            headers.put("Cache-Control", "no-store");
                            String origin = relay.getString("origin", "");
                            headers.put("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' " + origin + "; img-src 'self' blob:; frame-src 'none'; object-src 'none'");
                            return new WebResourceResponse(mime,"UTF-8",200,"OK",headers,getAssets().open(path));
                        } catch(IOException ignored){}
                    }
                }
                return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",null,null);
            }
        });
        view.setWebChromeClient(new WebChromeClient(){
            @Override public void onShowCustomView(View v,CustomViewCallback cb) {cb.onCustomViewHidden();}
        });
        view.loadUrl(ORIGIN+"index.html");
    }
    void js(String code){view.evaluateJavascript(code,null);}
    void layoutReady(boolean ready) { keys.layoutReady(ready); }
    @Override public boolean dispatchTouchEvent(MotionEvent e){
        return pointer.accept(e) || super.dispatchTouchEvent(e);
    }
    @Override public boolean dispatchGenericMotionEvent(MotionEvent e){
        return pointer.accept(e) || super.dispatchGenericMotionEvent(e);
    }
    @Override public boolean dispatchKeyEvent(KeyEvent e){
        return keys.accept(e,"window") || super.dispatchKeyEvent(e);
    }
    @Override public boolean dispatchKeyShortcutEvent(KeyEvent e){
        return keys.accept(e,"shortcut") || super.dispatchKeyShortcutEvent(e);
    }
    @Override protected void onResume(){
        super.onResume();
        resumed = true;
        updateStreamingWifi();
        keys.foreground(true);
        syncFocus(hasWindowFocus());
    }
    @Override protected void onPause(){
        resumed = false;
        updateStreamingWifi();
        keys.foreground(false);
        editor.show(false);
        syncFocus(false);
        super.onPause();
    }
    private void syncFocus(boolean focused){
        if (focused) LayoutSession.get(this).refresh(this);
        keys.focus(focused);
        if (!focused && pointer!=null) pointer.area("");
        if (focused && immersive) bars(true);
        else updateStreamingWifi();
        if(clips!=null)clips.focus(focused);
        if(!focused && outgoing!=null)outgoing.subscribe(0);
        if(view!=null)js("window.nativeFocus?.("+focused+")");
    }
    @Override public void onWindowFocusChanged(boolean focused){
        super.onWindowFocusChanged(focused);
        syncFocus(focused);
    }
    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config);
        if (hasWindowFocus()) LayoutSession.get(this).refresh(this);
    }
    @Override public void onBackPressed(){js("window.nativeBack?.()");}
    @Override protected void onDestroy(){
        updates.close();
        keys.foreground(false);editor.show(false);clips.focus(false);outgoing.close();tree.close();video.destroy();view.destroy();super.onDestroy();
    }
    @Override protected void onActivityResult(int id,int result,Intent data){
        super.onActivityResult(id,result,data);
        Uri u=(result==RESULT_OK&&data!=null)?data.getData():null;
        if(id==2) tree.select(u);
    }
    private void updateStreamingWifi() {
        if (Build.VERSION.SDK_INT < 29) return;
        boolean needed = resumed && immersive && hasWindowFocus();
        try {
            if (needed && streamingWifi == null) {
                WifiManager wifi = getApplicationContext().getSystemService(WifiManager.class);
                if (wifi == null) return;
                streamingWifi = wifi.createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "EasyDesk:Video");
                streamingWifi.setReferenceCounted(false);
            }
            if (streamingWifi == null || streamingWifi.isHeld() == needed) return;
            if (needed) streamingWifi.acquire();
            else streamingWifi.release();
        } catch (SecurityException | UnsupportedOperationException unavailable) {
            // Low-latency Wi-Fi is optional. Never change the device's radio or screen settings.
        }
    }
    private void bars(boolean yes){
        immersive=yes;
        updateStreamingWifi();
        if(Build.VERSION.SDK_INT>=30){
            WindowInsetsController ctl=getWindow().getInsetsController();
            if(ctl!=null){
                ctl.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                if(yes)ctl.hide(WindowInsets.Type.systemBars());else ctl.show(WindowInsets.Type.systemBars());
            }
        }else view.setSystemUiVisibility(yes?5894:0);
    }
    public final class Bridge {
        @JavascriptInterface public String update(String action) { return updates.action(action); }
        @JavascriptInterface public String relayOrigin() {
            return relay.getString("origin", "");
        }
        @JavascriptInterface public void reloadRelay() {
            view.post(() -> view.loadUrl(ORIGIN + "index.html"));
        }
        @JavascriptInterface public boolean setRelay(String prefix, int port) {
            if (prefix == null || port < 1 || port > 65535 || !prefix.startsWith("wss://")) return false;
            String host = prefix.substring(6);
            if (host.isEmpty() || host.length() > 253) return false;
            for (String part : host.split("\\.", -1)) {
                if (!part.matches("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")) return false;
            }
            String origin = port == 443 ? prefix : prefix + ":" + port;
            return relay.edit().putString("origin", origin).commit();
        }
        @JavascriptInterface public String appVersion() {
            try {
                return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            } catch (android.content.pm.PackageManager.NameNotFoundException unavailable) {
                return "";
            }
        }
        @JavascriptInterface public boolean videoOpen(int token,boolean hevc,int w,int h,int angle){
            if(!video.supported() || token<=0 || w<2 || h<2 || w>8192 || h>8192 || angle<0 || angle>3) return false;
            video.begin(token,hevc,w,h,angle);
            return true;
        }
        @JavascriptInterface public void videoRect(int token,double x,double y,double w,double h){
            runOnUiThread(()->video.position(token,x,y,w,h));
        }
        @JavascriptInterface public void videoClose(int token){runOnUiThread(()->video.end(token));}
        @JavascriptInterface public void pointerArea(String exclusions){
            runOnUiThread(()->pointer.area(exclusions));
        }
        @JavascriptInterface public void ime(boolean show){
            runOnUiThread(()->editor.show(show));
        }
        @JavascriptInterface public void capture(boolean yes){
            runOnUiThread(()->keys.enabled(yes));
        }
        @JavascriptInterface public String keyboardMode(){return keys.mode();}
        @JavascriptInterface public boolean extendedLayouts(){
            return Build.VERSION.SDK_INT >= Build.VERSION_CODES.BAKLAVA;
        }
        @JavascriptInterface public void layoutStatus(){
            runOnUiThread(() -> LayoutSession.get(MainActivity.this).refresh(MainActivity.this));
        }
        @JavascriptInterface public void autoLayout(boolean on){
            runOnUiThread(() -> LayoutSession.get(MainActivity.this).automatic(MainActivity.this, on));
        }
        @JavascriptInterface public void imeSettings(){
            runOnUiThread(() -> {
                try { startActivity(new Intent(android.provider.Settings.ACTION_INPUT_METHOD_SETTINGS)); }
                catch (android.content.ActivityNotFoundException e) {
                    android.widget.Toast.makeText(MainActivity.this, "请在系统设置中搜索管理输入法",
                            android.widget.Toast.LENGTH_LONG).show();
                }
            });
        }
        @JavascriptInterface public void physicalSettings(){
            runOnUiThread(() -> {
                try {
                    startActivity(new Intent(android.provider.Settings.ACTION_HARD_KEYBOARD_SETTINGS));
                } catch (android.content.ActivityNotFoundException unavailable) {
                    android.widget.Toast.makeText(MainActivity.this, "请在系统设置中搜索实体键盘布局",
                            android.widget.Toast.LENGTH_LONG).show();
                }
            });
        }
        @JavascriptInterface public void keyboardSettings(){
            runOnUiThread(() -> {
                try { startActivity(new Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)); }
                catch (android.content.ActivityNotFoundException unavailable) {
                    android.widget.Toast.makeText(MainActivity.this, "请在系统设置中搜索无障碍",
                            android.widget.Toast.LENGTH_LONG).show();
                }
            });
        }
        @JavascriptInterface public void clipboardSession(boolean enabled){
            runOnUiThread(() -> outgoing.session(enabled));
        }
        @JavascriptInterface public boolean clipboardSubscribe(int id){
            if (!clips.subscribe(id)) return false;
            runOnUiThread(() -> outgoing.subscribe(resumed && hasWindowFocus() ? id : 0));
            return true;
        }
        @JavascriptInterface public void clipboardSend(){runOnUiThread(() -> outgoing.inspect(true));}
        @JavascriptInterface public String clipboardRead(int epoch,int serial,int offset){
            return outgoing.read(epoch,serial,offset);
        }
        @JavascriptInterface public boolean clipboardChunk(int id,int kind,int length,int position,String data){
            return clips.receive(id,kind,length,position,data);
        }
        @JavascriptInterface public void minimize(){runOnUiThread(()->moveTaskToBack(true));}
        @JavascriptInterface public void fullscreen(boolean yes){
            runOnUiThread(()->bars(yes));
        }
        @JavascriptInterface public void selectTree(){
            runOnUiThread(() -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION),2));
        }
        @JavascriptInterface public void treeCall(int id,String request){tree.request(id,request);}
    }
}

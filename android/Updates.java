package online.zgcc.easydesk;

import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.provider.Settings;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;

/** Only the stable EasyDesk APK from the project's release feed is eligible. */
final class Updates {
    private static final String REPO = "ZGCC3890/EasyDesk";
    private final MainActivity activity;
    private final String current;
    private final File apk;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Map<String,Object> state = new HashMap<>();
    private String version, url, expected;
    private long size;

    Updates(MainActivity activity, String current) {
        this.activity = activity;
        this.current = current;
        apk = new File(activity.getCacheDir(), "EasyDesk.apk");
        action("check");
    }
    void close() { worker.shutdownNow(); }

    synchronized String action(String action) {
        String phase = (String)state.get("phase");
        if (!"checking".equals(phase) && !"downloading".equals(phase) && !"installing".equals(phase)) {
            if ("check".equals(action)) {
                state.clear();
                state.put("current", current);
                state.put("phase", "checking");
                worker.execute(() -> run(true));
            } else if ("download".equals(action) && "available".equals(phase)) {
                state.put("phase", "downloading");
                state.put("received", 0);
                worker.execute(() -> run(false));
            } else if ("install".equals(action) && "ready".equals(phase)) {
                state.put("phase", "installing");
                activity.runOnUiThread(this::install);
            }
        }
        return new JSONObject(state).toString();
    }
    private synchronized void phase(String name, String message) {
        state.put("phase", name);
        state.put("message", message);
    }
    private void run(boolean check) {
        try {
            if (check) check();
            else download();
        } catch (Exception e) {
            phase("failed", check ? "无法获取 GitHub 正式版，请检查网络后重试。" : "下载或安装包校验失败，请重新检查更新。");
        }
    }
    private InputStream open(String address, boolean asset) throws IOException {
        HttpsURLConnection c = (HttpsURLConnection)new URL(address).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setUseCaches(false);
        c.setRequestProperty("User-Agent", "EasyDesk/" + current);
        c.setRequestProperty("Accept", asset ? "application/octet-stream" : "application/vnd.github+json");
        c.setRequestProperty("Accept-Encoding", "identity");
        if (c.getResponseCode() != 200 || !"https".equals(c.getURL().getProtocol())) {
            c.disconnect();
            throw new IOException();
        }
        return c.getInputStream();
    }
    private boolean newer(String next) {
        String[] a = next.split("\\."), b = current.split("\\.");
        for (int i=0; i<3; i++) {
            int diff = Integer.parseInt(a[i]) - Integer.parseInt(b[i]);
            if (diff != 0) return diff > 0;
        }
        return false;
    }
    private void check() throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = open("https://api.github.com/repos/" + REPO + "/releases/latest", false)) {
            byte[] block = new byte[8192];
            for (int n; (n = in.read(block)) != -1;) {
                if (out.size()+n > 1024*1024) throw new IOException();
                out.write(block,0,n);
            }
        }
        JSONObject data = new JSONObject(out.toString("UTF-8"));
        String tag = data.getString("tag_name");
        if (data.getBoolean("draft") || data.getBoolean("prerelease") ||
            !tag.matches("v\\d{1,6}\\.\\d{1,6}\\.\\d{1,6}")) throw new IOException();
        version = tag.substring(1);
        if (!newer(version)) { phase("current",""); return; }
        String name = "EasyDesk-" + version + ".apk";
        JSONArray assets = data.getJSONArray("assets");
        for (int i=0; i<assets.length(); i++) {
            JSONObject item = assets.getJSONObject(i);
            if (!name.equals(item.getString("name")) || !"uploaded".equals(item.getString("state"))) continue;
            url = "https://api.github.com/repos/" + REPO + "/releases/assets/" + item.getLong("id");
            if (!url.equals(item.getString("url"))) throw new IOException();
            size = item.getLong("size");
            expected = item.getString("digest");
            if (size <= 0 || size > 512L*1024*1024 || !expected.matches("sha256:[a-f0-9]{64}")) throw new IOException();
            String notes = data.optString("body","");
            synchronized (this) {
                state.put("version", version);
                state.put("notes", notes.substring(0, Math.min(12000, notes.length())));
                state.put("size", size);
                phase("available","");
            }
            return;
        }
        throw new IOException();
    }
    private void download() throws Exception {
        File part = new File(activity.getCacheDir(), "EasyDesk.part");
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        long received = 0;
        try {
            try (InputStream in = open(url, true); OutputStream out = new FileOutputStream(part)) {
                byte[] bytes = new byte[65536];
                for (int n; (n = in.read(bytes)) != -1;) {
                    received += n;
                    if (received > size || Thread.currentThread().isInterrupted()) throw new IOException();
                    hash.update(bytes,0,n);
                    out.write(bytes,0,n);
                    synchronized(this) { state.put("received", received); }
                }
            }
            StringBuilder digest = new StringBuilder("sha256:");
            for (byte b : hash.digest()) digest.append(String.format(Locale.ROOT, "%02x", b & 255));
            if (received != size || !expected.equals(digest.toString())) throw new IOException();
            if (!part.renameTo(apk)) throw new IOException();
            PackageManager pm = activity.getPackageManager();
            PackageInfo next = pm.getPackageArchiveInfo(apk.getPath(), PackageManager.GET_SIGNATURES);
            PackageInfo installed = pm.getPackageInfo(activity.getPackageName(), PackageManager.GET_SIGNATURES);
            if (next == null || !installed.packageName.equals(next.packageName) || !version.equals(next.versionName)
                    || next.versionCode <= installed.versionCode || next.signatures == null || next.signatures.length == 0
                    || !Arrays.equals(installed.signatures, next.signatures)) throw new IOException();
            phase("ready","");
        } finally {
            if (part.exists()) part.delete();
        }
    }
    private void install() {
        try {
            if (!activity.getPackageManager().canRequestPackageInstalls()) {
                activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + activity.getPackageName())));
                phase("ready","授权后请返回这里，再点一次安装。");
                return;
            }
            Intent intent = new Intent(Intent.ACTION_VIEW).setDataAndType(UpdateProvider.URI, UpdateProvider.TYPE);
            activity.startActivity(intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
            phase("ready","请在系统安装界面确认更新。");
        } catch (RuntimeException e) {
            phase("failed","无法打开系统安装程序。");
        }
    }
}

package online.zgcc.easydesk;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.util.Base64;
import java.io.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONArray;
import org.json.JSONObject;

/** All document IDs come from traversing the user-selected tree. No storage permission. */
final class LocalTree {
    private final MainActivity owner;
    private final ContentResolver resolver;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Uri root, pending;
    private InputStream input;
    private OutputStream output;
    private static final String[] COLUMNS = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE};
    private static final String DIR = Document.MIME_TYPE_DIR;

    LocalTree(MainActivity activity) {
        owner = activity;
        resolver = owner.getContentResolver();
    }
    void select(Uri tree) {
        worker.execute(() -> {
            if (tree != null) {
                abort();
                root = tree;
            }
            owner.runOnUiThread(() -> owner.js("window.treeChosen?.("+(tree!=null)+")"));
        });
    }
    private Cursor children(Uri dir) throws IOException {
        Uri uri = DocumentsContract.buildChildDocumentsUriUsingTree(root, DocumentsContract.getDocumentId(dir));
        Cursor cursor = resolver.query(uri, COLUMNS, null, null, null);
        if (cursor == null) throw new IOException("无法读取本地目录");
        return cursor;
    }
    private Uri child(Uri dir, String name) throws IOException {
        try (Cursor c = children(dir)) {
            while (c.moveToNext()) {
                if (name.equals(c.getString(1)))
                    return DocumentsContract.buildDocumentUriUsingTree(root, c.getString(0));
            }
        }
        return null;
    }
    private Uri resolve(String path, String createType) throws Exception {
        if (root == null) throw new IOException("请先选择本地文件夹");
        Uri current = DocumentsContract.buildDocumentUriUsingTree(root, DocumentsContract.getTreeDocumentId(root));
        if (path.isEmpty() && createType==null) return current;
        String[] parts=path.split("/",-1);
        for (int i=0;i<parts.length;i++) {
            String name=parts[i];
            if (name.isEmpty() || name.equals(".") || name.equals("..") || name.contains("\\"))
                throw new IOException("无效的文件名");
            Uri found=child(current,name);
            if (i==parts.length-1 && createType!=null) {
                if (found!=null) throw new IOException("本地已有同名文件");
                found=DocumentsContract.createDocument(resolver,current,createType,name);
            }
            if (found==null) throw new IOException("文件不存在或无法创建");
            current=found;
        }
        return current;
    }
    private void abort() {
        try { if (input!=null) input.close(); } catch(IOException ignored) {}
        try { if (output!=null) output.close(); } catch(IOException ignored) {}
        if (pending!=null) {
            try { DocumentsContract.deleteDocument(resolver,pending); } catch(Exception ignored) {}
        }
        input=null; output=null; pending=null;
    }
    private JSONObject call(JSONObject m) throws Exception {
        String path=m.optString("path");
        JSONObject result=new JSONObject();
        switch(m.getString("op")) {
            case "list":
                JSONArray rows=new JSONArray();
                try(Cursor c=children(resolve(path,null))) {
                    while (c.moveToNext()) {
                        if (rows.length()>=10000) throw new IOException("目录条目超过一万");
                        String name=c.getString(1);
                        if (name==null || name.contains("/")) continue;
                        rows.put(new JSONArray().put(name).put(DIR.equals(c.getString(2)))
                                .put(c.isNull(3) ? -1 : c.getLong(3)));
                    }
                }
                return result.put("items",rows);
            case "mkdir": resolve(path,DIR); break;
            case "source":
                abort();
                input=resolver.openInputStream(resolve(path,null));
                if (input==null) throw new IOException("无法打开本地文件");
                break;
            case "read":
                byte[] bytes=new byte[Math.min(m.getInt("size"),192*1024)];
                int count=input.read(bytes);
                if(count<=0) throw new IOException("本地文件已变化");
                result.put("data",Base64.encodeToString(bytes,0,count,Base64.NO_WRAP));
                break;
            case "target":
                abort();
                pending=resolve(path,"application/octet-stream");
                output=resolver.openOutputStream(pending,"w");
                if (output==null) throw new IOException("无法创建本地文件");
                break;
            case "write":
                output.write(Base64.decode(m.getString("data"),Base64.NO_WRAP));
                break;
            case "finish":
                if(output!=null) output.close();
                pending=null;
                abort();
                break;
            case "cancel": abort(); break;
            default: throw new IOException("不支持的文件操作");
        }
        return result;
    }
    void request(int id,String data) {
        worker.execute(() -> {
            String result;
            try {result=call(new JSONObject(data)).toString();}
            catch(Exception ex) {
                result="{\"error\":"+JSONObject.quote(ex instanceof IOException?ex.getMessage():"无法访问所选目录")+"}";
            }
            String callback="window.treeResult?.("+id+","+result+")";
            owner.runOnUiThread(() -> {if (!owner.isDestroyed()) owner.js(callback);});
        });
    }
    void close() {
        worker.execute(this::abort);
        worker.shutdown();
    }
}

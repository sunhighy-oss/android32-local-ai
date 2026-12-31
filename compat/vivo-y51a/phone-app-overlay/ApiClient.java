package local.phone.assistant;

import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Only the user's own loopback backend is reachable. Never follow redirects. */
final class ApiClient {
    synchronized void downloadBackup(String id,java.io.File file)throws Exception{
        if(!id.matches("[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\\.zip"))throw new Exception("备份编号无效");
        for(int attempt=0;attempt<2;attempt++){
            if(token.isEmpty())token=exchange("api/bootstrap",null).getString("token");
            HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/maintenance/export?id="+id).openConnection();
            conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4000);conn.setReadTimeout(180000);conn.setRequestProperty("X-Assistant-Token",token);
            try{
                int code=conn.getResponseCode();if(code==401&&attempt==0){token="";continue;}
                if(code!=200)throw new Exception(backupResponse(conn).optString("error","备份下载失败"));
                long expected=conn.getContentLength();String hash=conn.getHeaderField("X-Backup-SHA256");
                if(expected<=0||expected>BackupIO.MAX_BYTES||hash==null||!hash.matches("[0-9a-f]{64}"))throw new Exception("备份响应长度或校验值无效");
                java.security.MessageDigest digest=java.security.MessageDigest.getInstance("SHA-256");long count;
                try(InputStream in=conn.getInputStream();OutputStream out=new java.io.FileOutputStream(file)){count=BackupIO.copy(in,out,BackupIO.MAX_BYTES,digest);}
                if(count!=expected||!BackupIO.hex(digest.digest()).equals(hash))throw new Exception("备份下载校验失败，请重试");
                return;
            }finally{conn.disconnect();}
        }
        throw new Exception("备份下载授权失效");
    }
    synchronized JSONObject uploadBackup(java.io.File file)throws Exception{
        if(!file.isFile()||file.length()<=0||file.length()>BackupIO.MAX_BYTES)throw new Exception("备份文件大小无效");
        for(int attempt=0;attempt<2;attempt++){
            if(token.isEmpty())token=exchange("api/bootstrap",null).getString("token");
            HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/maintenance/import").openConnection();
            conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4000);conn.setReadTimeout(180000);
            try{
                conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Content-Type","application/zip");conn.setRequestProperty("X-Assistant-Token",token);conn.setFixedLengthStreamingMode(file.length());
                try(InputStream in=new java.io.FileInputStream(file);OutputStream out=conn.getOutputStream()){BackupIO.copy(in,out,BackupIO.MAX_BYTES,null);}
                int code=conn.getResponseCode();if(code==401&&attempt==0){token="";continue;}
                JSONObject result=backupResponse(conn);
                if(code<200||code>=300)throw new Exception(result.optString("error","导入失败"));return result;
            }finally{conn.disconnect();}
        }
        throw new Exception("备份导入授权失效");
    }
    private JSONObject backupResponse(HttpURLConnection conn)throws Exception{
        InputStream stream=conn.getResponseCode()>=400?conn.getErrorStream():conn.getInputStream();ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        if(stream!=null)try(InputStream in=stream){BackupIO.copy(in,bytes,1024*1024,null);}
        try{return new JSONObject(bytes.toString("UTF-8"));}catch(Exception error){throw new Exception("备份接口响应无效");}
    }
    private String base;
    private String token = "";
    ApiClient(int port) { setPort(port); }
    synchronized void setPort(int port) {
        if (port < 1024 || port > 65535) throw new IllegalArgumentException("端口须为1024到65535");
        base = "http://127.0.0.1:" + port + "/"; token = "";
    }
    synchronized String base() { return base; }
    synchronized JSONObject request(String path, JSONObject data) throws Exception {
        if (!path.startsWith("api/") || path.contains("..")) throw new IllegalArgumentException("接口路径无效");
        // Refresh before mutations: API22 streamed POST may throw before exposing HTTP401.
        if (data != null || path.equals("api/diagnostics")) token = exchange("api/bootstrap", null).getString("token");
        try { return exchange(path, data); }
        catch (ExpiredToken expired) {
            token = exchange("api/bootstrap", null).getString("token");
            return exchange(path, data); // 401 is rejected before execution, so retry is safe.
        }
    }
    private JSONObject exchange(String path, JSONObject data) throws Exception {
        HttpURLConnection conn = (HttpURLConnection)new URL(base + path).openConnection();
        conn.setInstanceFollowRedirects(false); conn.setConnectTimeout(4000); conn.setReadTimeout(20000);
        try {
            if(!token.isEmpty())conn.setRequestProperty("X-Assistant-Token",token);
            if (data != null) {
                byte[] body = data.toString().getBytes("UTF-8");
                conn.setRequestMethod("POST"); conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setRequestProperty("X-Assistant-Token", token);
                conn.setFixedLengthStreamingMode(body.length);
                try (OutputStream out = conn.getOutputStream()) { out.write(body); }
            }
            int code = conn.getResponseCode();
            if (code == 401) throw new ExpiredToken();
            InputStream input = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            if (input != null) try (InputStream in = input) {
                byte[] buffer = new byte[8192]; int count;
                while ((count = in.read(buffer)) != -1) {
                    if (bytes.size() + count > 4 * 1024 * 1024) throw new Exception("后台响应过大");
                    bytes.write(buffer, 0, count);
                }
            }
            JSONObject result;
            try { result = new JSONObject(bytes.toString("UTF-8")); }
            catch (Exception error) { throw new Exception("后台响应无效（HTTP " + code + "）"); }
            if (code < 200 || code >= 300) throw new Exception(result.optString("error", "HTTP " + code));
            return result;
        } catch (java.net.HttpRetryException error) {
            if(error.responseCode()==401)throw new ExpiredToken();
            throw error;
        } finally { conn.disconnect(); }
    }
    byte[] image(String path) throws Exception {
        if (!path.matches("/api/files/[0-9a-f]{32}/capture\\.jpg")) throw new Exception("照片路径无效");
        HttpURLConnection conn = (HttpURLConnection)new URL(base() + path.substring(1)).openConnection();
        conn.setInstanceFollowRedirects(false); conn.setConnectTimeout(4000); conn.setReadTimeout(15000);
        try {
            if (conn.getResponseCode() != 200) throw new Exception("照片读取失败");
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            try (InputStream in = conn.getInputStream()) {
                byte[] buffer = new byte[8192]; int count;
                while ((count = in.read(buffer)) != -1) {
                    if (bytes.size() + count > 6 * 1024 * 1024) throw new Exception("照片过大");
                    bytes.write(buffer,0,count);
                }
            }
            return bytes.toByteArray();
        } finally { conn.disconnect(); }
    }
    synchronized void downloadReaderText(String id,java.io.File file)throws Exception{
        if(!id.matches("[0-9a-f]{64}"))throw new Exception("文档编号无效");
        for(int attempt=0;attempt<2;attempt++){
            if(token.isEmpty())token=exchange("api/bootstrap",null).getString("token");
            HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/reader/export?id="+id).openConnection();
            conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4000);conn.setReadTimeout(180000);conn.setRequestProperty("X-Assistant-Token",token);
            try{
                int code=conn.getResponseCode();if(code==401&&attempt==0){token="";continue;}
                if(code!=200)throw new Exception(backupResponse(conn).optString("error","正文导出失败"));
                long expected=conn.getContentLength();String digest=conn.getHeaderField("X-Text-SHA256");
                try(InputStream in=conn.getInputStream();OutputStream out=new java.io.FileOutputStream(file)){ReaderTextTransfer.verifiedCopy(in,out,expected,digest);}
                return;
            }finally{conn.disconnect();}
        }
        throw new Exception("正文导出授权失效");
    }
    synchronized JSONObject uploadDocument(java.io.File file,String name) throws Exception {
        token=exchange("api/bootstrap",null).getString("token");
        HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/reader/import?name="+java.net.URLEncoder.encode(name,"UTF-8")).openConnection();
        conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4000);conn.setReadTimeout(180000);
        try {
            conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Content-Type","application/octet-stream");
            conn.setRequestProperty("X-Assistant-Token",token);conn.setFixedLengthStreamingMode(file.length());
            try (InputStream in=new java.io.FileInputStream(file);OutputStream out=conn.getOutputStream()) {
                byte[] buffer=new byte[65536];int count;while((count=in.read(buffer))!=-1)out.write(buffer,0,count);
            }
            int code=conn.getResponseCode();InputStream stream=code>=400?conn.getErrorStream():conn.getInputStream();
            ByteArrayOutputStream output=new ByteArrayOutputStream();
            if(stream!=null)try(InputStream in=stream){byte[] buffer=new byte[4096];int count;while((count=in.read(buffer))!=-1){if(output.size()+count>1024*1024)throw new Exception("导入响应过大");output.write(buffer,0,count);}}
            JSONObject result=new JSONObject(output.toString("UTF-8"));
            if(code<200||code>=300)throw new Exception(result.optString("error","导入失败"));return result;
        } finally {conn.disconnect();}
    }
    synchronized JSONObject uploadPcm(java.io.File file,String lease,JSONObject metrics) throws Exception {
        if(file==null||file.length()<44||file.length()>400000||lease==null||!lease.matches("[0-9a-f]{32}"))throw new Exception("PCM录音或会话无效");
        if(token.isEmpty())token=exchange("api/bootstrap",null).getString("token");
        for(int attempt=0;attempt<2;attempt++){
            HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/voice/pcm").openConnection();
            conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4000);conn.setReadTimeout(30000);
            try{
                conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Content-Type","audio/wav");
                conn.setRequestProperty("X-Assistant-Token",token);conn.setRequestProperty("X-Voice-Lease",lease);
                conn.setRequestProperty("X-PCM-Metrics",android.util.Base64.encodeToString(metrics.toString().getBytes("UTF-8"),android.util.Base64.NO_WRAP));
                conn.setFixedLengthStreamingMode(file.length());
                try(InputStream input=new java.io.FileInputStream(file);OutputStream output=conn.getOutputStream()){
                    byte[] buffer=new byte[16384];int count;while((count=input.read(buffer))!=-1)output.write(buffer,0,count);
                }
                int code=conn.getResponseCode();
                if(code==401&&attempt==0){token=exchange("api/bootstrap",null).getString("token");continue;}
                InputStream stream=code>=400?conn.getErrorStream():conn.getInputStream();ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                if(stream!=null)try(InputStream input=stream){byte[] buffer=new byte[4096];int count;while((count=input.read(buffer))!=-1){if(bytes.size()+count>1024*1024)throw new Exception("PCM响应过大");bytes.write(buffer,0,count);}}
                JSONObject result=new JSONObject(bytes.toString("UTF-8"));
                if(code<200||code>=300)throw new Exception(result.optString("error","PCM提交失败"));
                return result;
            }finally{conn.disconnect();}
        }
        throw new Exception("PCM授权失效，请返回助手重新录音");
    }
    synchronized JSONObject uploadPcmChunk(byte[] body,String lease,int sequence) throws Exception {
        if(body.length==0||body.length>16000||body.length%2!=0)throw new Exception("PCM分块无效");
        Exception last=null;
        for(int attempt=0;attempt<2;attempt++){
            if(token.isEmpty())token=exchange("api/bootstrap",null).getString("token");
            HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/voice/stream").openConnection();
            conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(2000);conn.setReadTimeout(4000);
            try{
                conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Content-Type","application/octet-stream");
                conn.setRequestProperty("X-Assistant-Token",token);conn.setRequestProperty("X-Voice-Lease",lease);conn.setRequestProperty("X-PCM-Sequence",String.valueOf(sequence));conn.setFixedLengthStreamingMode(body.length);
                try(OutputStream output=conn.getOutputStream()){output.write(body);}
                int code=conn.getResponseCode();
                if(code==401){token="";throw new Exception("分块授权失效");}
                InputStream stream=code>=400?conn.getErrorStream():conn.getInputStream();ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                if(stream!=null)try(InputStream input=stream){byte[] block=new byte[1024];int count;while((count=input.read(block))!=-1){if(bytes.size()+count>8192)throw new Exception("分块响应过大");bytes.write(block,0,count);}}
                JSONObject result=new JSONObject(bytes.toString("UTF-8"));
                if(code!=200||result.optInt("sequence",-1)!=sequence)throw new Exception(result.optString("error","PCM分块确认失败"));
                return result;
            }catch(Exception error){last=error;}finally{conn.disconnect();}
        }
        throw last;
    }
    private static class ExpiredToken extends Exception { }
}

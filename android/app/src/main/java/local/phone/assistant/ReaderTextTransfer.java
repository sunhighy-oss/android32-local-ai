package local.phone.assistant;

import java.io.InputStream;
import java.io.OutputStream;
import java.io.IOException;
import java.security.MessageDigest;

final class ReaderTextTransfer {
    static final long MAX_BYTES=8L*1024*1024;
    static void verifiedCopy(InputStream in,OutputStream out,long expected,String sha256)throws Exception {
        if(expected<=0||expected>MAX_BYTES||sha256==null||!sha256.matches("[0-9a-f]{64}"))throw new IOException("正文导出校验信息无效");
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        long actual=BackupIO.copy(in,out,MAX_BYTES,digest);
        if(actual!=expected||!BackupIO.hex(digest.digest()).equals(sha256))throw new IOException("正文传输不完整或校验失败");
    }
}

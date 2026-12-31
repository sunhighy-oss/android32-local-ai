package local.phone.assistant;

import java.io.InputStream;
import java.io.OutputStream;
import java.io.IOException;
import java.security.MessageDigest;

final class BackupIO {
    static final long MAX_BYTES=258L*1024*1024;
    static long copy(InputStream in,OutputStream out,long limit,MessageDigest digest)throws IOException{
        byte[] buffer=new byte[65536];long total=0;int count;
        while((count=in.read(buffer))!=-1){
            if(Thread.currentThread().isInterrupted())throw new IOException("备份传输已中止");
            total+=count;if(total>limit)throw new IOException("备份文件超过允许大小");
            if(digest!=null)digest.update(buffer,0,count);out.write(buffer,0,count);
        }
        return total;
    }
    static String hex(byte[] bytes){
        char[] chars=new char[bytes.length*2];String digits="0123456789abcdef";
        for(int i=0;i<bytes.length;i++){chars[i*2]=digits.charAt((bytes[i]&255)>>>4);chars[i*2+1]=digits.charAt(bytes[i]&15);}
        return new String(chars);
    }
}

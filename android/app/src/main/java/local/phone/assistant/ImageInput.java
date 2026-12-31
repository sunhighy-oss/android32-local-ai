package local.phone.assistant;

import java.io.InputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;

/** Bound provider input before decoding; the caller owns and closes its stream. */
final class ImageInput {
    static final int MAX_BYTES=12*1024*1024;
    static byte[] read(InputStream stream)throws IOException {
        if(stream==null)throw new IOException("无法读取所选图片");
        ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] block=new byte[32768];
        for(int n;(n=stream.read(block))!=-1;){
            if(Thread.currentThread().isInterrupted())throw new IOException("图片读取已取消");
            if(n==0)throw new IOException("图片读取未取得数据，请重新选择");
            if(n>MAX_BYTES-out.size())throw new IOException("图片超过12MB，请先缩小图片");
            out.write(block,0,n);
        }
        if(out.size()==0)throw new IOException("所选图片为空");
        return out.toByteArray();
    }
}

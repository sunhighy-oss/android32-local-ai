package local.phone.assistant;
import java.io.IOException;

final class PlainTextExport {
    static final int MAX_BYTES=4*1024*1024;
    static byte[] encode(String text)throws IOException{
        if(text==null||text.isEmpty())throw new IOException("没有可保存的文字");
        if(text.length()>MAX_BYTES)throw new IOException("文字过长，请分段保存");
        for(int i=0;i<text.length();i++){char c=text.charAt(i);if(Character.isHighSurrogate(c)){if(i+1>=text.length()||!Character.isLowSurrogate(text.charAt(i+1)))throw new IOException("文字含不完整字符，未保存");i++;}else if(Character.isLowSurrogate(c))throw new IOException("文字含不完整字符，未保存");}
        byte[] bytes=text.getBytes("UTF-8");if(bytes.length>MAX_BYTES)throw new IOException("文字超过4MB，请分段保存");return bytes;
    }
}

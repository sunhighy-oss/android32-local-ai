package local.phone.assistant;

import java.io.IOException;
import java.util.Locale;

/** UTF-8 snapshot for the existing document importer, without rewriting body text. */
final class ReaderTextDocument {
    static byte[] encode(String text)throws IOException {
        if(text==null||text.trim().isEmpty())throw new IOException("没有可加入书架的文字");
        return PlainTextExport.encode(text);
    }
    static String name(String title)throws IOException {
        if(title==null)throw new IOException("请填写标题");
        String value=title.trim();
        if(value.isEmpty()||value.length()>80)throw new IOException("标题须为1到80个字符");
        for(int i=0;i<value.length();i++){
            char c=value.charAt(i);
            if(c<32||c==127||c=='/'||c=='\\')throw new IOException("标题不能包含换行或路径符号");
        }
        PlainTextExport.encode(value);
        return value.toLowerCase(Locale.ROOT).endsWith(".txt")?value:value+".txt";
    }
}

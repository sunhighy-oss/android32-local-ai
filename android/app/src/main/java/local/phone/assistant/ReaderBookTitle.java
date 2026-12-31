package local.phone.assistant;

import java.io.IOException;

final class ReaderBookTitle {
    static String checked(String text)throws IOException {
        if(text==null)throw new IOException("请填写标题");
        String title=text.trim();
        if(title.isEmpty()||title.codePointCount(0,title.length())>80)throw new IOException("标题须为1到80字");
        for(int i=0;i<title.length();i++){
            char c=title.charAt(i);
            if(c<32||c==127||c=='/'||c=='\\')throw new IOException("标题不能包含换行或路径符号");
        }
        PlainTextExport.encode(title);
        return title;
    }
}

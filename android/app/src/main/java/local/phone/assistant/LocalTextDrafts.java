package local.phone.assistant;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.*;
import java.util.*;

/** Bounded local text snapshots; no automatic eviction or instruction execution. */
final class LocalTextDrafts {
    static final int MAX_ENTRIES=10,MAX_TEXT=50000,MAX_TOTAL=200000,MAX_BYTES=1024*1024;
    private static final Charset UTF8=Charset.forName("UTF-8");
    static final class Entry {
        final String id,kind,text;final long modified;
        Entry(String id,String kind,String text,long modified){this.id=id;this.kind=kind;this.text=text;this.modified=modified;}
    }
    private final LinkedHashMap<String,Entry> items=new LinkedHashMap<>();
    boolean put(String id,String kind,String text,long modified){
        if(id==null||!id.matches("[0-9a-f]{32}")||!("voice".equals(kind)||"ocr".equals(kind))||text==null||modified<0||text.length()>MAX_TEXT||!UTF8.newEncoder().canEncode(text))return false;
        if(!items.containsKey(id)&&items.size()>=MAX_ENTRIES)return false;
        int total=text.length();for(Entry e:items.values())if(!e.id.equals(id))total+=e.text.length();if(total>MAX_TOTAL)return false;
        items.remove(id);items.put(id,new Entry(id,kind,text,modified));return true;
    }
    void remove(String id){items.remove(id);}
    List<Entry> entries(){ArrayList<Entry> copy=new ArrayList<>(items.values());Collections.reverse(copy);return copy;}
    byte[] encode()throws IOException{
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(bytes);out.writeInt(0x44524631);out.writeInt(items.size());
        for(Entry e:items.values()){byte[] text=e.text.getBytes(UTF8);out.writeUTF(e.id);out.writeByte(e.kind.equals("voice")?1:2);out.writeLong(e.modified);out.writeInt(text.length);out.write(text);}
        out.flush();if(bytes.size()>MAX_BYTES)throw new IOException("草稿内容超过保存上限");return bytes.toByteArray();
    }
    static LocalTextDrafts decode(byte[] bytes)throws IOException{
        LocalTextDrafts result=new LocalTextDrafts();if(bytes==null||bytes.length==0)return result;if(bytes.length>MAX_BYTES)throw new IOException("草稿缓存过大");
        DataInputStream in=new DataInputStream(new ByteArrayInputStream(bytes));if(in.readInt()!=0x44524631)throw new IOException("草稿格式无效");int count=in.readInt();if(count<0||count>MAX_ENTRIES)throw new IOException("草稿数量无效");
        for(int i=0;i<count;i++){
            String id=in.readUTF();int kind=in.readUnsignedByte();long modified=in.readLong();int size=in.readInt();
            if(size<0||size>MAX_TEXT*4||size>in.available()||result.items.containsKey(id))throw new IOException("草稿记录无效");byte[] text=new byte[size];in.readFully(text);
            String value=UTF8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(text)).toString();
            if(!result.put(id,kind==1?"voice":kind==2?"ocr":"",value,modified))throw new IOException("草稿记录超限或无效");
        }
        if(in.available()!=0)throw new IOException("草稿末尾数据无效");return result;
    }
}

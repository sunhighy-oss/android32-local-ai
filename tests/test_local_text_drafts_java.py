from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class LocalTextDraftsTests(unittest.TestCase):
    def test_roundtrip_limits_no_eviction_empty_edits_and_corrupt_cache_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'DraftHarness.java'
            harness.write_text(r'''package local.phone.assistant;
import java.io.*;
import java.util.*;
public class DraftHarness {
 static String id(int i){return String.format(java.util.Locale.ROOT,"%032x",i);}
 static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
 static void invalid(byte[] bytes){try{LocalTextDrafts.decode(bytes);throw new AssertionError("corrupt cache accepted");}catch(IOException expected){}}
 public static void main(String[] args)throws Exception{
  LocalTextDrafts drafts=new LocalTextDrafts();String text="修改后的兰州😀\r\nGreek Ελληνικά  ";
  check(drafts.put(id(1),"voice",text,123),"insert");check(drafts.put(id(2),"ocr","",124),"empty edit");
  LocalTextDrafts restored=LocalTextDrafts.decode(drafts.encode());check(restored.entries().size()==2,"count");check(restored.entries().get(0).text.isEmpty(),"empty edit lost");
  LocalTextDrafts.Entry e=restored.entries().get(1);check(e.text.equals(text)&&e.kind.equals("voice")&&e.modified==123,"roundtrip changed text");
  check(restored.put(id(1),"voice","下一版",125)&&restored.entries().get(0).id.equals(id(1)),"update order");restored.entries().clear();check(restored.entries().size()==2,"list mutation leaked");
  restored.remove(id(2));check(LocalTextDrafts.decode(restored.encode()).entries().size()==1,"remove");
  for(int i=0;i<10;i++)check(drafts.put(id(i+10),"ocr","body",200+i)||i>=8,"capacity setup");
  byte[] before=drafts.encode();check(!drafts.put(id(99),"voice","new",500),"capacity");check(Arrays.equals(before,drafts.encode()),"old drafts evicted");
  String longText=new String(new char[LocalTextDrafts.MAX_TEXT]).replace('\0','文');LocalTextDrafts bounded=new LocalTextDrafts();
  for(int i=0;i<4;i++)check(bounded.put(id(i),"ocr",longText,1),"total setup");
  check(!bounded.put(id(5),"ocr","x",1),"total cap");check(!bounded.put(id(0),"ocr",longText+"x",1),"entry cap");check(LocalTextDrafts.decode(bounded.encode()).entries().size()==4,"large snapshot");
  check(!drafts.put("../file","ocr","x",1)&&!drafts.put(id(1),"bad","x",1)&&!drafts.put(id(1),"voice","\uD800",1),"invalid entry");
  byte[] valid=restored.encode();invalid(Arrays.copyOf(valid,valid.length-1));byte[] extra=Arrays.copyOf(valid,valid.length+1);invalid(extra);byte[] corrupt=valid.clone();corrupt[0]=0;invalid(corrupt);corrupt=valid.clone();corrupt[corrupt.length-1]=(byte)255;invalid(corrupt);
  ByteArrayOutputStream raw=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(raw);out.writeInt(0x44524631);out.writeInt(2);
  for(int i=0;i<2;i++){out.writeUTF(id(1));out.writeByte(1);out.writeLong(1);out.writeInt(1);out.writeByte('x');}invalid(raw.toByteArray());
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/LocalTextDrafts.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.DraftHarness'],check=True,capture_output=True,timeout=30)

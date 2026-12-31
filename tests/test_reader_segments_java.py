from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class ReaderSegmentsTests(unittest.TestCase):
    def test_verbatim_segments_resume_boundaries_and_stale_response_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'ReaderHarness.java'
            harness.write_text('''package local.phone.assistant;
public class ReaderHarness {
 static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
 static void walk(String text,boolean characters){
  int offset=0,count=0;StringBuilder joined=new StringBuilder();
  while(offset<text.length()){
   int end=ReaderSegments.end(text,offset,characters);
   check(end>offset&&end<=text.length(),"bounds");
   check(end-offset<=96,"bounded replay");
   if(end<text.length())check(!(Character.isHighSurrogate(text.charAt(end-1))&&Character.isLowSurrogate(text.charAt(end))),"split surrogate");
   if(characters)check(text.codePointCount(offset,end)==1,"one code point");
   joined.append(text.substring(offset,end));offset=end;count++;
  }
  check(joined.toString().equals(text),"verbatim text lost or duplicated");
  check(text.isEmpty()||count>0,"no segments");
 }
 public static void main(String[] args){
  StringBuilder longText=new StringBuilder();for(int i=0;i<20;i++)longText.append("这是朗读内容，包含标点和空格。 English words and numbers 123. ").appendCodePoint(0x1F680);
  walk(longText.toString(),false);walk(longText.toString(),true);walk("",false);walk("短文。",false);
  StringBuilder edge=new StringBuilder();for(int i=0;i<95;i++)edge.append('中');edge.appendCodePoint(0x1F680).append("结尾");
  walk(edge.toString(),false);check(ReaderSegments.end(edge.toString(),0,false)==95,"emoji boundary");
  check(ReaderSegments.start(edge.toString(),96)==95,"resume inside surrogate");
  check(ReaderSegments.start("文字",-1)==0,"negative resume");check(ReaderSegments.start("文字",99)==2,"past end");
  check(ReaderSegments.current("book",1,2,"book",1,2),"current request");
  check(!ReaderSegments.current("book",1,2,"book",1,3),"stale session after reopen");
  check(!ReaderSegments.current("book",1,2,"other",1,2),"other book");
  check(!ReaderSegments.current("book",1,2,"book",2,2),"other paragraph");
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/ReaderSegments.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.ReaderHarness'],check=True,capture_output=True,timeout=30)

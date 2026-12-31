from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class PhotoEditorJavaTests(unittest.TestCase):
    def test_crop_coordinates_and_verbatim_text_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'EditorHarness.java'
            harness.write_text(r'''package local.phone.assistant;
import java.util.Arrays;
public class EditorHarness {
 static void same(int[] actual,int... wanted){if(!Arrays.equals(actual,wanted))throw new AssertionError(Arrays.toString(actual));}
 public static void main(String[] args)throws Exception{
  same(CropGeometry.pixels(1920,1080,0,0,1,1),0,0,1920,1080);
  same(CropGeometry.pixels(100,80,.8,.75,.2,.25),20,20,60,40);
  same(CropGeometry.pixels(100,80,-1,-1,2,2),0,0,100,80);
  int[] tiny=CropGeometry.pixels(100,80,.5,.5,.50001,.50001);if(tiny[2]<1||tiny[3]<1)throw new AssertionError("empty pixel selection");
  try{CropGeometry.pixels(0,80,0,0,1,1);throw new AssertionError("size");}catch(IllegalArgumentException expected){}
  try{CropGeometry.pixels(100,80,Double.NaN,0,1,1);throw new AssertionError("nan");}catch(IllegalArgumentException expected){}
  try{CropGeometry.pixels(100,80,.2,0,.2,1);throw new AssertionError("empty");}catch(IllegalArgumentException expected){}
  byte[] image=new byte[]{1,2,3};if(!Arrays.equals(ImageInput.read(new java.io.ByteArrayInputStream(image)),image))throw new AssertionError("input rewritten");
  try{ImageInput.read(null);throw new AssertionError("null");}catch(java.io.IOException expected){}
  try{ImageInput.read(new java.io.ByteArrayInputStream(new byte[0]));throw new AssertionError("empty image");}catch(java.io.IOException expected){}
  try{ImageInput.read(new java.io.ByteArrayInputStream(new byte[ImageInput.MAX_BYTES+1]));throw new AssertionError("image limit");}catch(java.io.IOException expected){}
  try{ImageInput.read(new java.io.InputStream(){public int read(){return 0;}public int read(byte[] b){return 0;}});throw new AssertionError("zero progress");}catch(java.io.IOException expected){}
  Thread.currentThread().interrupt();try{ImageInput.read(new java.io.ByteArrayInputStream(image));throw new AssertionError("cancel");}catch(java.io.IOException expected){}finally{Thread.interrupted();}
  if(!ReaderTextDocument.name("  我的笔记  ").equals("我的笔记.txt"))throw new AssertionError("name");
  if(!ReaderTextDocument.name("读物.TXT").equals("读物.TXT"))throw new AssertionError("suffix");
  for(String invalid:new String[]{"", "  ", "../escape", "a\\b", "a\nb"}){try{ReaderTextDocument.name(invalid);throw new AssertionError("invalid title");}catch(java.io.IOException expected){}}
  try{ReaderTextDocument.encode(" \r\n ");throw new AssertionError("blank body");}catch(java.io.IOException expected){}
  if(!ReaderBookTitle.checked("  我的标题😀  ").equals("我的标题😀"))throw new AssertionError("book title");
  for(String invalid:new String[]{"", "../a", "a\nb", "a\\b"}){try{ReaderBookTitle.checked(invalid);throw new AssertionError("invalid book title");}catch(java.io.IOException expected){}}
  if(!ReaderBookTitle.checked(new String(new char[80]).replace('\0','书')).equals(new String(new char[80]).replace('\0','书')))throw new AssertionError("80 title");
  try{ReaderBookTitle.checked(new String(new char[81]).replace('\0','书'));throw new AssertionError("81 title");}catch(java.io.IOException expected){}
  String text="修改后的原文😀\r\nEnglish Ελληνικά العربية\n  保留空格  ";
  if(!new String(ReaderTextDocument.encode(text),"UTF-8").equals(text))throw new AssertionError("text rewritten");
  try{PlainTextExport.encode("");throw new AssertionError("empty text");}catch(java.io.IOException expected){}
  try{PlainTextExport.encode("\uD800");throw new AssertionError("surrogate");}catch(java.io.IOException expected){}
  try{PlainTextExport.encode(new String(new char[PlainTextExport.MAX_BYTES+1]));throw new AssertionError("limit");}catch(java.io.IOException expected){}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source/'ReaderBookTitle.java'),str(source/'ReaderTextDocument.java'),str(source/'ImageInput.java'),str(source/'CropGeometry.java'),str(source/'PlainTextExport.java'),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.EditorHarness'],check=True,capture_output=True,timeout=30)

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class ReaderTextTransferTests(unittest.TestCase):
    def test_exact_bytes_size_and_digest_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'TextTransferHarness.java'
            harness.write_text('''package local.phone.assistant;
import java.io.*;
import java.security.MessageDigest;
import java.util.Arrays;
public class TextTransferHarness {
 public static void main(String[] args)throws Exception{
  byte[] text="原文😀\\nEnglish Greek Ελληνικά  ".getBytes("UTF-8");String hash=BackupIO.hex(MessageDigest.getInstance("SHA-256").digest(text));
  ByteArrayOutputStream out=new ByteArrayOutputStream();ReaderTextTransfer.verifiedCopy(new ByteArrayInputStream(text),out,text.length,hash);if(!Arrays.equals(text,out.toByteArray()))throw new AssertionError("rewritten");
  for(long length:new long[]{0,text.length-1,text.length+1,ReaderTextTransfer.MAX_BYTES+1}){try{ReaderTextTransfer.verifiedCopy(new ByteArrayInputStream(text),new ByteArrayOutputStream(),length,hash);throw new AssertionError("length accepted");}catch(IOException expected){}}
  try{ReaderTextTransfer.verifiedCopy(new ByteArrayInputStream(text),new ByteArrayOutputStream(),text.length,new String(new char[64]).replace('\\0','0'));throw new AssertionError("wrong digest");}catch(IOException expected){}
  try{ReaderTextTransfer.verifiedCopy(new ByteArrayInputStream(text),new ByteArrayOutputStream(),text.length,null);throw new AssertionError("missing digest");}catch(IOException expected){}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source/'BackupIO.java'),str(source/'ReaderTextTransfer.java'),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.TextTransferHarness'],check=True,capture_output=True,timeout=30)

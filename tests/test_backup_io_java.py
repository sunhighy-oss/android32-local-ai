from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class BackupIOTests(unittest.TestCase):
    def test_stream_copy_limits_interruption_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'BackupHarness.java'
            harness.write_text('''package local.phone.assistant;
import java.io.*;
import java.security.MessageDigest;
import java.util.Arrays;
public class BackupHarness {
 public static void main(String[] args)throws Exception{
  byte[] data=new byte[200001];for(int i=0;i<data.length;i++)data[i]=(byte)i;
  ByteArrayOutputStream out=new ByteArrayOutputStream();MessageDigest digest=MessageDigest.getInstance("SHA-256");
  long count=BackupIO.copy(new ByteArrayInputStream(data),out,data.length,digest);
  if(count!=data.length||!Arrays.equals(data,out.toByteArray()))throw new AssertionError("copy changed bytes");
  String actual=BackupIO.hex(digest.digest());String expected=BackupIO.hex(MessageDigest.getInstance("SHA-256").digest(data));
  if(!actual.equals(expected)||!actual.matches("[0-9a-f]{64}"))throw new AssertionError("digest");
  try{BackupIO.copy(new ByteArrayInputStream(data),new ByteArrayOutputStream(),data.length-1,null);throw new AssertionError("limit");}catch(IOException expectedError){}
  Thread.currentThread().interrupt();
  try{BackupIO.copy(new ByteArrayInputStream(data),new ByteArrayOutputStream(),data.length,null);throw new AssertionError("interruption");}catch(IOException expectedError){}finally{Thread.interrupted();}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/BackupIO.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.BackupHarness'],check=True,capture_output=True,timeout=30)

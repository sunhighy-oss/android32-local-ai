from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'
@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class SenderTests(unittest.TestCase):
    def test_capture_queue_preserves_bytes_order_and_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);harness=root/'SenderHarness.java'
            harness.write_text('''package local.phone.assistant;
import java.io.ByteArrayOutputStream;
class ApiClient {
 ByteArrayOutputStream bytes=new ByteArrayOutputStream();int expected=0;boolean fail;
 void uploadPcmChunk(byte[] data,String lease,int sequence) throws Exception {
  if(fail)throw new Exception("test failure");
  if(sequence!=expected++||data.length>16000)throw new Exception("invalid sequence");bytes.write(data);
 }
}
public class SenderHarness {
 public static void main(String[] args) throws Exception {
  ApiClient api=new ApiClient();PcmStreamSender sender=new PcmStreamSender(api,"lease");
  byte[] block=new byte[640];for(int i=0;i<block.length;i++)block[i]=(byte)i;
  for(int i=0;i<67;i++)sender.add(block);
  sender.finishAndWait();sender.finishAndWait();
  if(!sender.completed()||api.bytes.size()!=67*640)throw new AssertionError("missing data");
  byte[] result=api.bytes.toByteArray();for(int i=0;i<result.length;i++)if(result[i]!=block[i%640])throw new AssertionError("sample changed");
  sender.cancel();
  ApiClient bad=new ApiClient();bad.fail=true;PcmStreamSender broken=new PcmStreamSender(bad,"lease");
  broken.add(new byte[6400]);
  try{broken.finishAndWait();throw new AssertionError("failure ignored");}catch(Exception expected){}finally{broken.cancel();}
 }
}''')
            subprocess.run([str(JDK/'javac'),'-d',str(root),str(ROOT/'android/app/src/main/java/local/phone/assistant/PcmStreamSender.java'),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(root),'local.phone.assistant.SenderHarness'],check=True,capture_output=True,timeout=30)

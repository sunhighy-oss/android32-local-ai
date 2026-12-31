from pathlib import Path
import subprocess
import tempfile
import unittest
import wave

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class PcmJavaInteropTests(unittest.TestCase):
    def test_android_pcm_packager_produces_standard_wav_without_changing_samples(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);harness=folder/'PcmHarness.java'
            harness.write_text('''package local.phone.assistant;
import java.io.File;
public class PcmHarness {
 public static void main(String[] args) throws Exception {
  byte[] bytes=new byte[8000];bytes[0]=1;bytes[1]=(byte)128;bytes[2]=(byte)255;bytes[3]=127;
  PcmWave.write(new File(args[0]),bytes);
  try { PcmWave.write(new File(args[1]),new byte[8001]);throw new RuntimeException("odd length accepted"); }
  catch(java.io.IOException expected){}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/PcmWave.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            result=folder/'capture.wav'
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.PcmHarness',str(result),str(folder/'invalid.wav')],check=True,capture_output=True,timeout=30)
            with wave.open(str(result),'rb') as audio:
                self.assertEqual((audio.getframerate(),audio.getnchannels(),audio.getsampwidth(),audio.getnframes()),(16000,1,2,4000))
                self.assertEqual(audio.readframes(2),b'\x01\x80\xff\x7f')
            self.assertFalse((folder/'invalid.wav').exists())

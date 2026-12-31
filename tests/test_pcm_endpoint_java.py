from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class EndpointTests(unittest.TestCase):
    def test_energy_endpoint_handles_quiet_pauses_and_continuous_input(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);harness=folder/'EndpointHarness.java'
            harness.write_text('''package local.phone.assistant;
import java.util.Arrays;
public class EndpointHarness {
 static short[] block(int amplitude){short[] b=new short[320];Arrays.fill(b,(short)amplitude);return b;}
 static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
 public static void main(String[] args){
  PcmEndpoint quiet=new PcmEndpoint();
  for(int i=0;i<300;i++)check(!quiet.accept(block(40),320),"silence must not claim speech end");
  check(!quiet.speechDetected(),"quiet labelled speech");
  PcmEndpoint shortNoise=new PcmEndpoint();
  for(int i=0;i<300;i++)check(!shortNoise.accept(block(i%40==0?2000:40),320),"isolated impulse must not endpoint");
  PcmEndpoint speech=new PcmEndpoint();
  for(int i=0;i<10;i++)check(!speech.accept(block(1000),320),"cue guard");
  for(int i=0;i<30;i++)check(!speech.accept(block(1000),320),"speaking");
  check(speech.speechDetected(),"sustained energy not found");
  for(int i=0;i<40;i++)check(!speech.accept(block(40),320),"0.8 second pause cut speech");
  for(int i=0;i<10;i++)check(!speech.accept(block(1000),320),"resumed speech");
  for(int i=0;i<59;i++)check(!speech.accept(block(40),320),"ended before 1.2 seconds quiet");
  check(speech.accept(block(40),320),"did not end after quiet");
  PcmEndpoint longVoice=new PcmEndpoint();
  for(int i=0;i<300;i++)check(!longVoice.accept(block(1000),320),"continuous input must rely on outer time limit");
  try{longVoice.accept(block(1),321);throw new AssertionError("invalid block accepted");}catch(IllegalArgumentException expected){}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/PcmEndpoint.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.EndpointHarness'],check=True,capture_output=True,timeout=30)

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class ReaderTimerJavaTests(unittest.TestCase):
    def test_elapsed_deadline_ownership_cancel_replace_and_overflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'TimerHarness.java'
            harness.write_text('''package local.phone.assistant;
public class TimerHarness {
 static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
 public static void main(String[] args){
  ReaderSleepTimer timer=new ReaderSleepTimer();check(!timer.active()&&!timer.due("book",999999),"inactive");
  timer.set("book",1,1000);check(timer.remainingSeconds(1000)==60,"start");check(timer.remainingSeconds(1001)==60,"ceiling");
  check(timer.remainingSeconds(60999)==1&&!timer.due("book",60999),"before deadline");check(timer.due("book",61000)&&timer.remainingSeconds(61000)==0,"exact deadline");
  check(!timer.due("other",61000),"different document");timer.cancel();check(!timer.active()&&timer.remainingSeconds(0)==0&&!timer.due("book",61000),"cancel");
  timer.set("book",5,1000);timer.set("other",10,2000);check(!timer.matches("book")&&timer.matches("other")&&timer.remainingSeconds(2000)==600,"replace");
  for(int invalid:new int[]{0,-1,2,61,Integer.MAX_VALUE}){try{timer.set("bad",invalid,0);throw new AssertionError("invalid duration");}catch(IllegalArgumentException expected){}}
  check(timer.matches("other")&&timer.remainingSeconds(2000)==600,"invalid request changed timer");
  try{timer.set("",1,0);throw new AssertionError("owner");}catch(IllegalArgumentException expected){}
  try{timer.set("book",1,-1);throw new AssertionError("clock");}catch(IllegalArgumentException expected){}
  try{timer.set("book",1,Long.MAX_VALUE-59999);throw new AssertionError("overflow");}catch(IllegalArgumentException expected){}
  timer.set("book",1,Long.MAX_VALUE-60000);check(timer.remainingSeconds(Long.MAX_VALUE-60000)==60&&timer.due("book",Long.MAX_VALUE),"near maximum");
  for(int minutes:new int[]{1,5,10,20,30,60}){timer.set("book",minutes,0);check(timer.remainingSeconds(0)==minutes*60,"preset");}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/ReaderSleepTimer.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.TimerHarness'],check=True,capture_output=True,timeout=30)

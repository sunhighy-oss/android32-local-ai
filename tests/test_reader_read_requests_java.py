from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class ReaderReadRequestsTests(unittest.TestCase):
    def test_queue_coalescing_stale_results_invalidation_and_independent_audio_fifo(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'ReadQueueHarness.java'
            harness.write_text('''package local.phone.assistant;
import java.util.*;
import java.util.concurrent.*;
public class ReadQueueHarness {
 static void waitFor(CountDownLatch latch){try{if(!latch.await(10,TimeUnit.SECONDS))throw new AssertionError("latch timeout");}catch(InterruptedException error){Thread.currentThread().interrupt();throw new AssertionError(error);}}
 static void check(boolean value,String message){if(!value)throw new AssertionError(message);}
 public static void main(String[] args)throws Exception{
  ExecutorService data=Executors.newSingleThreadExecutor(),audio=Executors.newSingleThreadExecutor();
  CountDownLatch blocked=new CountDownLatch(1),release=new CountDownLatch(1),started=new CountDownLatch(1),finish=new CountDownLatch(1);
  try{
   ReaderReadRequests reads=new ReaderReadRequests();List<String> calls=new ArrayList<>(),results=new ArrayList<>(),ownership=new ArrayList<>();
   data.execute(()->{blocked.countDown();waitFor(release);});waitFor(blocked);
   for(int i=0;i<3;i++){final int request=i;reads.submit(data,ticket->{calls.add("read"+request);if(reads.current(ticket))results.add("read"+request);});}
   audio.submit(()->ownership.add("begin")).get(10,TimeUnit.SECONDS);
   audio.submit(()->ownership.add("end")).get(10,TimeUnit.SECONDS);
   audio.submit(()->ownership.add("begin")).get(10,TimeUnit.SECONDS);
   check(calls.isEmpty(),"blocked data queue ran");check(ownership.equals(Arrays.asList("begin","end","begin")),"audio lost order or blocked on data");
   release.countDown();data.submit(()->{}).get(10,TimeUnit.SECONDS);check(calls.equals(Arrays.asList("read2"))&&results.equals(calls),"obsolete queued reads executed");
   calls.clear();results.clear();reads.submit(data,ticket->{calls.add("running");started.countDown();waitFor(finish);if(reads.current(ticket))results.add("running");});waitFor(started);
   reads.submit(data,ticket->{calls.add("latest");if(reads.current(ticket))results.add("latest");});finish.countDown();data.submit(()->{}).get(10,TimeUnit.SECONDS);
   check(calls.equals(Arrays.asList("running","latest")),"in-flight work lost");check(results.equals(Arrays.asList("latest")),"stale response published");
   ArrayDeque<Runnable> queued=new ArrayDeque<>();reads.submit(queued::add,ticket->{throw new AssertionError("invalidated work executed");});reads.invalidate();queued.remove().run();
  }finally{release.countDown();finish.countDown();data.shutdownNow();audio.shutdownNow();}
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/ReaderReadRequests.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.ReadQueueHarness'],check=True,capture_output=True,timeout=30)

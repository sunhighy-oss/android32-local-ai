from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.android-tools/jdk/Contents/Home/bin'

@unittest.skipUnless((JDK/'javac').is_file() and (JDK/'java').is_file(),'host JDK cache required')
class TaskPresentationTests(unittest.TestCase):
    def test_real_presentation_handles_recording_review_failure_and_speech(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);harness=folder/'PresentationHarness.java'
            harness.write_text('''package local.phone.assistant;
public class PresentationHarness {
 static void has(String actual,String expected){if(!actual.contains(expected))throw new AssertionError(actual+" != "+expected);}
 public static void main(String[] args){
  has(TaskPresentation.label("running","preparing_recording","",false,false,false),"等待开始提示音");
  has(TaskPresentation.label("running","recognizing","",false,false,false),"已结束收音");
  has(TaskPresentation.label("succeeded","review_transcript","not_requested",true,false,false),"尚未执行");
  has(TaskPresentation.label("succeeded","review_transcript","not_requested",true,true,false),"已发送");
  has(TaskPresentation.label("cancelled","speaking","speaking",false,false,false),"已取消");
  has(TaskPresentation.label("failed","speaking_remaining","speaking",false,false,false),"未完成");
  has(TaskPresentation.label("running","generating_and_speaking","queued",false,false,false),"正在生成回答");
  has(TaskPresentation.label("running","generating_and_speaking","speaking",false,false,false),"分句播报");
  has(TaskPresentation.label("succeeded","speaking_remaining","partial_failed",false,false,false),"播报未完整完成");
  has(TaskPresentation.recovery("模型流式回答中断",true),"已收到的文字保留");
  has(TaskPresentation.recovery("麦克风尚未释放",false),"关闭录音窗口");
  has(TaskPresentation.recovery("未识别到文字",false),"开始提示音");
  has(TaskPresentation.recovery("未知错误",false),"不会自动重复执行");
  has(TaskPresentation.recovery("任务已取消",true),"不会自动重新执行");
  if(!TaskPresentation.recovery("",false).isEmpty())throw new AssertionError("empty error");
 }
}''')
            source=ROOT/'android/app/src/main/java/local/phone/assistant/TaskPresentation.java'
            subprocess.run([str(JDK/'javac'),'-d',str(folder),str(source),str(harness)],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(folder),'local.phone.assistant.PresentationHarness'],check=True,capture_output=True,timeout=30)

import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,AssistantError

class VoiceReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.engine=Engine(load(Path(self.temp.name)/'config.json'))
    def tearDown(self):self.engine.close();self.temp.cleanup()
    def test_preview_does_not_execute_llm_camera_music_or_speech(self):
        for text in ('南州是哪个省的城市','拍照','清空对话','播放月光'):
            task={'id':'a'*32,'mode':'voice','text':'','options':{'review_transcript':True},'cancel':threading.Event()}
            history=list(self.engine.history)
            with patch.object(self.engine,'record',return_value=text),patch.object(self.engine,'llm') as llm,patch.object(self.engine,'capture') as camera,patch.object(self.engine.music,'play') as music,patch.object(self.engine,'speak') as speak:
                result=self.engine.execute(task)
                for method in (llm,camera,music,speak):method.assert_not_called()
            self.assertTrue(task['transcript_only']);self.assertEqual(task['text'],text)
            self.assertIn('尚未执行',result);self.assertEqual(self.engine.history,history)
    def test_confirm_uses_edited_text_once_and_remembers_source(self):
        source='a'*32
        self.engine.tasks[source]={'id':source,'state':'succeeded','mode':'voice','text':'南州','transcript_only':True,'cancel':threading.Event()}
        with patch.object(self.engine,'submit') as submit:
            submitted={'id':'b'*32,'state':'queued','text':'兰州是哪个省的城市'};submit.return_value=submitted
            self.engine.tasks[submitted['id']]=dict(submitted,cancel=threading.Event())
            self.assertEqual(self.engine.confirm_voice(source,' 兰州是哪个省的城市 '),submitted)
            self.assertEqual(self.engine.confirm_voice(source,'兰州是哪个省的城市'),submitted)
            submit.assert_called_once_with('兰州是哪个省的城市','text',options={'confirmed_voice_source':source})
            with self.assertRaises(AssistantError):self.engine.confirm_voice(source,'另一个问题')
    def test_confirm_keeps_explicit_detail_preference_without_reexecution(self):
        source='c'*32;self.engine.tasks[source]={'id':source,'state':'succeeded','transcript_only':True,'cancel':threading.Event()}
        with patch.object(self.engine,'submit',return_value={'id':'d'*32}) as submit:
            result=self.engine.confirm_voice(source,'介绍红楼梦',stream_response=True,reply_style='detailed')
            self.engine.tasks[result['id']]=dict(result,cancel=threading.Event())
            submit.assert_called_once_with('介绍红楼梦','text',options={'confirmed_voice_source':source,'stream_response':True,'reply_style':'detailed'})
            self.assertEqual(self.engine.confirm_voice(source,'介绍红楼梦',stream_response=True,reply_style='brief'),result)
            self.assertEqual(submit.call_count,1)
    def test_invalid_pending_or_expired_source_never_submits(self):
        with patch.object(self.engine,'submit') as submit:
            for text in ('',None,'x'*4001):
                with self.assertRaises(AssistantError):self.engine.confirm_voice('a'*32,text)
            for source in ({'state':'running','transcript_only':True},{'state':'succeeded','mode':'text'}):
                source['cancel']=threading.Event()
                self.engine.tasks['a'*32]=source
                with self.assertRaises(AssistantError):self.engine.confirm_voice('a'*32,'拍照')
            submit.assert_not_called()
    def test_vosk_override_always_reviews_even_if_option_requests_execution(self):
        task={'id':'a'*32,'mode':'voice','text':'','options':{'asr_engine':'vosk','review_transcript':False},'cancel':threading.Event()}
        with patch.object(self.engine,'record',return_value='拍照') as record,patch.object(self.engine,'capture') as capture,patch.object(self.engine,'speak') as speak:
            self.engine.execute(task)
            self.assertEqual(record.call_args.kwargs['asr_engine'],'vosk')
            self.assertTrue(callable(record.call_args.kwargs['phase']))
            self.assertTrue(task['transcript_only']);capture.assert_not_called();speak.assert_not_called()

    def test_recording_phase_is_reported_before_review_without_execution(self):
        task={'id':'b'*32,'mode':'voice','text':'','options':{'review_transcript':True},'cancel':threading.Event()}
        stages=[]
        def record(folder,cancel,phase=None):
            for value in ('preparing_recording','recording','finalizing_recording','recognizing'):
                phase(value);stages.append(task['stage'])
            return '兰州在哪里'
        with patch.object(self.engine,'record',side_effect=record),patch.object(self.engine,'llm') as llm:
            self.engine.execute(task);llm.assert_not_called()
        self.assertEqual(stages,['preparing_recording','recording','finalizing_recording','recognizing'])
        self.assertEqual(task['stage'],'review_transcript')

    def test_nonstream_speech_failure_keeps_text_and_is_not_marked_completed(self):
        task={'id':'c'*32,'mode':'text','text':'你好','options':{},'cancel':threading.Event()}
        with patch.object(self.engine,'llm',return_value='你好。'),patch.object(self.engine,'speak',side_effect=AssistantError('语音组件不可用')):
            result=self.engine.execute(task)
        self.assertEqual(result,'你好。');self.assertEqual(task['result'],'你好。')
        self.assertEqual(task['tts_status'],'partial_failed')

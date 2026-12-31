import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
from assistant.config import load
from assistant.core import Engine,AssistantError,speech_artifact_reason

class ASRHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.config=load(Path(self.tmp.name)/'config.json');self.config['speak']=False
        self.engine=Engine(self.config);self.token='a'*32
    def tearDown(self):self.engine.close();self.tmp.cleanup()
    def test_cue_ignores_music_player_profile(self):
        path=Path(__file__).resolve().parents[1]/'assets/audio/record-start.wav'
        self.engine.config['record_start_sound']=str(path)
        with patch('assistant.core.run',return_value='') as execute:
            self.assertTrue(self.engine.capture_cue('start',threading.Event()))
        argv=execute.call_args.args[0]
        for option in ('--no-config','--volume=100','--mute=no','--idle=no'):
            self.assertIn(option,argv)
    @patch('assistant.core.run',return_value='{"isRecording":false}')
    def test_exclusive_session_and_explicit_release(self,run):
        self.engine.begin_system_asr(self.token)
        self.assertTrue(self.engine.status()['system_asr_active'])
        with self.assertRaises(AssistantError):self.engine.submit('你好')
        with self.assertRaises(ValueError):self.engine.wake.set_enabled(True,persist=False)
        with self.assertRaises(AssistantError):self.engine.end_system_asr('b'*32)
        self.engine.end_system_asr(self.token)
        self.assertFalse(self.engine.status()['system_asr_active'])
    @patch('assistant.core.run',return_value='{"isRecording":true}')
    def test_other_recorder_refuses_lease(self,run):
        with self.assertRaises(AssistantError):self.engine.begin_system_asr(self.token)
        self.assertIsNone(self.engine.external_asr)
    def test_queued_work_refuses_lease(self):
        self.engine.submit('你好')
        with self.assertRaises(AssistantError):self.engine.begin_system_asr(self.token)

    @patch('assistant.core.run',return_value='{"isRecording":false}')
    def test_abandoned_session_releases_stream_and_rejects_late_data(self,run):
        self.engine.begin_system_asr(self.token)
        abandoned=MagicMock();self.engine.pcm_stream=abandoned
        with self.engine.lock:
            self.engine.external_asr_last_activity-=121
            state=self.engine.status()
        self.assertFalse(state['system_asr_active'])
        self.assertEqual(state['asr_session_recovery']['count'],1)
        abandoned.close.assert_called_once()
        self.assertIsNone(self.engine.pcm_stream)
        with self.assertRaises(AssistantError):self.engine.append_pcm(self.token,0,b'\0\0')
        fresh='b'*32
        self.engine.begin_system_asr(fresh)
        with self.assertRaises(AssistantError):self.engine.end_system_asr(self.token)
        self.assertEqual(self.engine.external_asr,fresh)
        self.assertEqual(self.engine.status()['asr_session_recovery']['count'],1)

    @patch('assistant.core.run',return_value='{"isRecording":false}')
    def test_active_chunks_renew_lease_without_closing_attached_job(self,run):
        self.engine.begin_system_asr(self.token)
        stream=MagicMock();stream.append.return_value={'accepted':True}
        attached=MagicMock();self.engine.pcm_stream=stream
        self.engine.pcm_stream_tasks['job']=attached
        with self.engine.lock:
            self.engine.external_asr_last_activity-=119
            with patch.object(self.engine,'vosk_preview_ready',return_value=True):
                self.assertEqual(self.engine.append_pcm(self.token,0,b'\0\0'),{'accepted':True})
            self.assertTrue(self.engine.status()['system_asr_active'])
            self.engine.external_asr_last_activity-=121
            self.engine.expire_system_asr()
        stream.close.assert_called_once()
        attached.close.assert_not_called()

    @patch('assistant.core.run',return_value='{"isRecording":false}')
    def test_expired_session_allows_fresh_request_but_checks_real_recorder(self,run):
        self.engine.begin_system_asr(self.token)
        with self.engine.lock:
            self.engine.external_asr_last_activity-=121
            run.return_value='{"isRecording":true}'
            with self.assertRaisesRegex(AssistantError,'麦克风尚未释放'):
                self.engine.begin_system_asr('b'*32)
        self.assertIsNone(self.engine.external_asr)

    @patch('assistant.core.run',return_value='{"isRecording":false}')
    def test_idle_worker_recovers_without_app_polling(self,run):
        self.engine.begin_system_asr(self.token)
        released=threading.Event();stream=MagicMock();stream.close.side_effect=released.set
        with self.engine.lock:
            self.engine.pcm_stream=stream
            self.engine.external_asr_last_activity-=121
        self.assertTrue(released.wait(2),'idle worker must recover without a status request')
        with self.engine.lock:self.assertIsNone(self.engine.external_asr)
    def test_capture_readiness_and_cue_order(self):
        folder=Path(self.config['data_dir'])/'capture-test';folder.mkdir();events=[];queries=iter([False,True,False])
        def command(args,**kwargs):
            events.append(str(args[0])+':'+str(args[1]))
            return json.dumps({'isRecording':next(queries)}) if args[1]=='-i' else ''
        cancel=MagicMock();cancel.wait.side_effect=lambda n:events.append('window') or False
        cue=lambda name,c:events.append('cue:'+name) or True
        wav=MagicMock();wav.__enter__.return_value=wav;wav.getnframes.return_value=16000;wav.getframerate.return_value=16000;wav.getnchannels.return_value=1
        with patch('assistant.core.run',side_effect=command),patch('assistant.core.wave.open',return_value=wav),patch.object(self.engine,'capture_cue',side_effect=cue),patch.object(self.engine,'transcribe',return_value='你好'):
            self.assertEqual(self.engine.record(folder,cancel),'你好')
        self.assertLess(events.index('cue:start'),events.index('window'))
        self.assertLess(events.index('termux-microphone-record:-q'),events.index('cue:stop'))
        trace=json.loads((folder/'capture.json').read_text());self.assertEqual(trace['text'],'你好');self.assertTrue(trace['start_cue_played'])
    def test_no_ready_no_start_cue(self):
        folder=Path(self.config['data_dir'])/'not-ready';folder.mkdir();cancel=MagicMock();cancel.wait.return_value=True
        def command(args,**kw):return '{"isRecording":false}' if args[1]=='-i' else ''
        with patch('assistant.core.run',side_effect=command),patch.object(self.engine,'capture_cue') as cue:
            with self.assertRaises(AssistantError):self.engine.record(folder,cancel)
            cue.assert_not_called()
        self.assertIn('error',json.loads((folder/'capture.json').read_text()))

    @patch('assistant.core.run',return_value='{"isRecording":false}')
    def test_dequeued_unfinished_job_still_blocks_handoff(self,run):
        with self.engine.jobs.mutex:self.engine.jobs.unfinished_tasks+=1
        try:
            with self.assertRaises(AssistantError):self.engine.begin_system_asr(self.token)
            run.assert_not_called()
        finally:self.engine.jobs.task_done()

    def test_sound_caption_does_not_become_a_wake_command(self):
        folder=Path(self.config['data_dir'])/'wake-audio';folder.mkdir();self.engine.active=True
        def perform(text):
            queries=iter([False,True,False])
            def command(args,**kw):return json.dumps({'isRecording':next(queries)}) if args[1]=='-i' else ''
            cancel=MagicMock();cancel.wait.return_value=False
            audio=MagicMock();audio.__enter__.return_value=audio;audio.getnframes.return_value=16000;audio.getframerate.return_value=16000;audio.getnchannels.return_value=1
            with patch('assistant.core.run',side_effect=command),patch('assistant.core.wave.open',return_value=audio),patch.object(self.engine,'capture_cue',return_value=False),patch.object(self.engine,'transcribe',return_value=text):
                return self.engine.record(folder,cancel)
        self.assertEqual(perform('(嘆氣)'), '')
        self.assertEqual(perform('(字幕製作:貝爾)'), '')
        self.engine.awaiting_music_choice=True
        self.assertEqual(perform('(字幕制作：贝尔)'), '')
        self.assertEqual(perform('请解释叹气是什么意思'), '请解释叹气是什么意思')
        self.assertEqual(perform('请问字幕制作是什么意思'), '请问字幕制作是什么意思')

    def test_caption_attribution_guard_preserves_ordinary_speech_and_names(self):
        self.assertEqual(speech_artifact_reason(' （字幕製作：貝爾） '),'caption_attribution')
        for text in ('字幕制作是谁负责的','请解释（字幕制作：贝尔）','明报加拿大是什么','字幕君你好','兰州是哪个省的城市'):
            self.assertIsNone(speech_artifact_reason(text))

    def test_command_window_survives_timeout_during_recognition(self):
        self.engine.active=True;seen=[];done=threading.Event()
        def record(*args,**kwargs):self.engine.active=False;return '你好'
        def submit(text,mode):
            seen.append((text,mode));self.engine.wake.enabled.clear();done.set();return {'id':'test'}
        with patch.object(self.engine,'record',side_effect=record),patch.object(self.engine,'submit',side_effect=submit):
            self.engine.wake.set_enabled(True,persist=False)
            self.assertTrue(done.wait(2))
        self.assertEqual(seen,[('你好','wake_text')])

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock
from assistant.config import load
from assistant.core import Engine,AssistantError


class AudioSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();config=load(Path(self.tmp.name)/'config.json');config.update(speak=False,llm_prewarm=False);self.engine=Engine(config)
    def tearDown(self):self.engine.close();self.tmp.cleanup()
    def test_stale_end_renew_legacy_and_stop_cannot_steal_new_session(self):
        e=self.engine;a,b,c='a'*32,'b'*32,'c'*32
        e.reader_session(True,a)
        with self.assertRaises(AssistantError):e.reader_session(True,b)
        with self.assertRaises(AssistantError):e.submit('test')
        self.assertTrue(e.jobs.empty())
        e.reader_session(False,a);e.reader_session(True,b);until=e.reader_until
        self.assertFalse(e.reader_session(False,a)['released']);e.reader_session(False)
        self.assertEqual((e.reader_token,e.reader_until),(b,until))
        with self.assertRaises(AssistantError):e.reader_session(True,a)
        self.assertTrue(e.reader_session(True,b)['session_owned']);e.stop_all()
        with self.assertRaises(AssistantError):e.reader_session(True,b)
        self.assertTrue(e.reader_session(True,c)['session_owned']);self.assertTrue(e.reader_session(True,c,renew=True)['session_owned'])
        e.reader_token=None;e.reader_until=0
        with self.assertRaises(AssistantError):e.reader_session(True,c,renew=True)
    def test_expiry_native_recording_and_music_pause(self):
        e=self.engine;e.external_asr='x'*32
        with self.assertRaises(AssistantError):e.reader_session(True,'a'*32)
        e.external_asr=None;e.music.process=Mock();e.music.process.poll.return_value=None
        e.music.state=Mock(return_value={'path':'track','paused':False});e.music.control=Mock()
        e.reader_session(True,'a'*32);e.reader_session(True,'a'*32);e.music.control.assert_called_once_with('pause')
        e.reader_until=time.monotonic()-1
        with self.assertRaises(AssistantError):e.reader_session(True,'a'*32)
        e.music.process=None;e.reader_session(True,'b'*32)
        for i in range(140):e.retire_reader(format(i,'032x'))
        self.assertLessEqual(len(e.ended_reader_tokens),128)
    def test_cancel_pending_handoff_for_token_and_legacy(self):
        e=self.engine
        for token in ('a'*32,None):
            held=threading.Event();release=threading.Event();done=threading.Event();errors=[]
            def holder():
                with e.execution_lock:held.set();release.wait(5)
            def begin():
                try:e.reader_session(True,token)
                except Exception as error:errors.append(error)
                finally:done.set()
            t=threading.Thread(target=holder);t.start();self.assertTrue(held.wait(2));worker=threading.Thread(target=begin);worker.start()
            try:
                deadline=time.monotonic()+2
                while e.reader_starting is None and time.monotonic()<deadline:time.sleep(.01)
                self.assertIsNotNone(e.reader_starting)
                with self.assertRaises(AssistantError):e.submit('queued command')
                e.reader_session(False,token);release.set();self.assertTrue(done.wait(3));self.assertTrue(errors);self.assertIsNone(e.reader_token);self.assertEqual(e.reader_until,0)
            finally:release.set();t.join(5);worker.join(5)

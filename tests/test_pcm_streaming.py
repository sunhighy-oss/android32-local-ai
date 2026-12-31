import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,AssistantError
from test_pcm_capture import wav_bytes

class PCMStreamingTests(unittest.TestCase):
    def test_stream_order_duplicate_final_equality_and_review(self):
        with tempfile.TemporaryDirectory() as temp:
            engine=Engine(load(Path(temp)/'config.json'));engine.external_asr='a'*32
            started=threading.Event()
            def decode(audio,folder,cancel,**kwargs):
                self.assertTrue(kwargs['growing']);started.set()
                while not Path(audio).with_suffix('.done').exists():
                    if cancel.wait(.01):raise RuntimeError('cancelled')
                return {'completed':True,'model_reused':True,'model_load_s':0,'samples':[{'vosk':{'text':'拍照','pcm_bytes':16000,'decode_s':.1,'stream_wall_s':.2,'first_decode_before_final':True,'first_decode_unix_s':time.time()-1}}]}
            try:
                with patch.object(engine,'vosk_preview_ready',return_value=True),patch.object(engine.vosk_runtime,'transcribe',side_effect=decode),patch.object(engine,'capture') as camera,patch.object(engine,'llm') as llm:
                    raw=b'\0\0'*8000
                    first=engine.append_pcm('a'*32,0,raw[:6400]);self.assertTrue(started.wait(1))
                    self.assertFalse(first['duplicate']);self.assertTrue(engine.append_pcm('a'*32,0,raw[:6400])['duplicate'])
                    with self.assertRaises(ValueError):engine.append_pcm('a'*32,0,b'\1\1'*3200)
                    with self.assertRaises(ValueError):engine.append_pcm('a'*32,2,raw[6400:12800])
                    with self.assertRaises(AssistantError):engine.append_pcm('b'*32,1,raw[6400:12800])
                    engine.append_pcm('a'*32,1,raw[6400:12800]);engine.append_pcm('a'*32,2,raw[12800:])
                    with self.assertRaises(ValueError):engine.submit_pcm('a'*32,wav_bytes(frames=9000),{'streaming_enabled':True})
                    task=engine.submit_pcm('a'*32,wav_bytes(),{'streaming_enabled':True,'capture_ended_unix_ms':int(time.time()*1000)})
                    deadline=time.monotonic()+2
                    while engine.tasks[task['id']]['state'] not in ('succeeded','failed') and time.monotonic()<deadline:time.sleep(.01)
                    result=engine.tasks[task['id']];self.assertEqual(result['state'],'succeeded',result)
                    self.assertTrue(result['transcript_only']);self.assertEqual(result['vosk_timings']['runtime'],'streaming_resident')
                    self.assertTrue(result['vosk_timings']['decode_started_during_capture']);self.assertIn('post_capture_wait_s',result['timings']);camera.assert_not_called();llm.assert_not_called()
                    self.assertFalse(list(Path(engine.config['data_dir']).glob('.pcm-stream-*')))
                    report=json.loads((Path(engine.config['data_dir'])/task['id']/'vosk-result.json').read_text());self.assertEqual(report['samples'][0]['task'],task['id'])
            finally:engine.close()
    def test_release_cancels_decode_and_no_task_is_created(self):
        with tempfile.TemporaryDirectory() as temp:
            engine=Engine(load(Path(temp)/'config.json'));engine.external_asr='b'*32
            def wait(audio,folder,cancel,**kwargs):
                cancel.wait(2);raise RuntimeError('cancelled')
            try:
                with patch.object(engine,'vosk_preview_ready',return_value=True),patch.object(engine.vosk_runtime,'transcribe',side_effect=wait):
                    engine.append_pcm('b'*32,0,b'\0\0'*3200)
                    engine.end_system_asr('b'*32)
                    self.assertIsNone(engine.pcm_stream);self.assertFalse(engine.tasks)
                    self.assertFalse(list(Path(engine.config['data_dir']).glob('.pcm-stream-*')))
            finally:engine.close()
    def test_growing_native_protocol_starts_before_final_marker(self):
        spec=importlib.util.spec_from_file_location('growing_worker',Path('scripts/offline-asr-worker.py'))
        worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
        class FakeLib:
            def __init__(self):self.total=0;self.started=threading.Event();self.freed=False
            def vosk_recognizer_new(self,*args):return 1
            def vosk_recognizer_accept_waveform(self,handle,data,size):self.total+=size;self.started.set();return 0
            def vosk_recognizer_final_result(self,*args):return b'{"text":"test"}'
            def vosk_recognizer_free(self,*args):self.freed=True
        with tempfile.TemporaryDirectory() as temp:
            audio=Path(temp)/'input.pcm';audio.write_bytes(b'\0'*8000)
            lib=FakeLib();engine=type('Fake',(),{'lib':lib,'model':1})();result=[]
            thread=threading.Thread(target=lambda:result.append(worker.transcribe_growing(engine,audio)));thread.start()
            self.assertTrue(lib.started.wait(1))
            with audio.open('ab') as stream:stream.write(b'\0'*8000)
            audio.with_suffix('.done').write_text('{"bytes":16000}')
            thread.join(2);self.assertFalse(thread.is_alive());self.assertTrue(lib.freed)
            self.assertIsInstance(result[0]['first_decode_unix_s'],float);self.assertEqual(lib.total,16000);self.assertTrue(result[0]['first_decode_before_final']);self.assertEqual(result[0]['pcm_bytes'],16000)

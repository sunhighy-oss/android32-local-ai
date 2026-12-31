import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from assistant.vosk_runtime import VoskRuntime

class RuntimeTests(unittest.TestCase):
    def test_native_model_is_shared_but_recognition_results_are_per_request(self):
        spec=importlib.util.spec_from_file_location('resident_worker',Path('scripts/offline-asr-worker.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);audio=root/'data'/'task'/'input.wav';audio.parent.mkdir(parents=True);audio.write_bytes(b'fixture')
            target=audio.parent/'vosk-result.json';args=SimpleNamespace(config=str(root/'config.json'),library='lib',model_dir='model')
            requests=''.join(json.dumps({'id':c*32,'audio':str(audio),'output':str(target)})+'\n' for c in ('a','b'))
            with patch('sys.stdin',io.StringIO(requests)),patch('select.select',return_value=([1],[],[])),patch.object(module,'VoskTrial') as trial:
                trial.return_value.transcribe.return_value={'text':'兰州','decode_s':1}
                module.resident(args)
                trial.assert_called_once();self.assertEqual(trial.return_value.transcribe.call_count,2);trial.return_value.close.assert_called_once()
            result=json.loads(target.read_text());self.assertTrue(result['model_reused']);self.assertEqual(result['model_load_s'],0);self.assertEqual(result['resident_request_id'],'b'*32)
    def test_idle_exit_releases_native_model(self):
        spec=importlib.util.spec_from_file_location('idle_worker',Path('scripts/offline-asr-worker.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);audio=root/'data'/'task'/'input.wav';audio.parent.mkdir(parents=True);audio.write_bytes(b'fixture')
            request=json.dumps({'id':'c'*32,'audio':str(audio),'output':str(audio.parent/'vosk-result.json')})+'\n'
            args=SimpleNamespace(config=str(root/'config.json'),library='lib',model_dir='model')
            with patch('sys.stdin',io.StringIO(request)),patch('select.select',side_effect=[([1],[],[]),([],[],[])]),patch.object(module,'VoskTrial') as trial:
                trial.return_value.transcribe.return_value={'text':'兰州','decode_s':1}
                module.resident(args);trial.return_value.close.assert_called_once()

    def test_process_reuse_cancellation_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);worker=root/'fake.py'
            worker.write_text('''import sys,json,os
from pathlib import Path
print('native diagnostic not JSON',flush=True)
for line in sys.stdin:
 r=json.loads(line)
 if Path(r['audio']).name=='wait.wav':continue
 p=Path(r['output']);q=p.with_suffix('.incoming')
 q.write_text(json.dumps({'resident_request_id':r['id'],'pid':os.getpid(),'completed':True}))
 os.replace(q,p)
''')
            runtime=VoskRuntime(dict(data_dir=str(root),config_file=str(root/'config.json'),vosk_library='lib',vosk_model='model',vosk_model_archive='zip'),worker)
            cancel=threading.Event()
            try:
                first=runtime.transcribe(root/'a.wav',root,cancel)
                second=runtime.transcribe(root/'b.wav',root,cancel)
                self.assertEqual(first['pid'],second['pid'])
                timer=threading.Timer(.1,cancel.set);timer.start()
                with self.assertRaisesRegex(RuntimeError,'取消'):runtime.transcribe(root/'wait.wav',root,cancel)
                timer.join();self.assertIsNone(runtime.process)
                cancel.clear();third=runtime.transcribe(root/'c.wav',root,cancel)
                self.assertNotEqual(first['pid'],third['pid'])
            finally:runtime.close()
            self.assertIsNone(runtime.process)
    def test_timeout_kills_worker_and_closed_runtime_rejects_new_work(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);worker=root/'wait.py';worker.write_text('import time;time.sleep(30)')
            runtime=VoskRuntime(dict(data_dir=temp,config_file='config',vosk_library='lib',vosk_model='model',vosk_model_archive='zip'),worker)
            try:
                with self.assertRaisesRegex(RuntimeError,'超时'):runtime.transcribe(root/'a.wav',root,threading.Event(),timeout=.1)
                self.assertIsNone(runtime.process)
            finally:runtime.close()
            with self.assertRaisesRegex(RuntimeError,'取消'):runtime.transcribe(root/'a.wav',root,threading.Event())

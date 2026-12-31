import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,AssistantError

spec=importlib.util.spec_from_file_location('configure_vosk',Path(__file__).resolve().parents[1]/'scripts/configure-vosk-preview.py')
configurer=importlib.util.module_from_spec(spec);spec.loader.exec_module(configurer)

class VoskPreviewTests(unittest.TestCase):
    def resources(self,folder):
        root=folder/'resources';(root/'lib').mkdir(parents=True);model=root/'model/vosk-model-small-cn-0.22';(model/'am').mkdir(parents=True);(model/'conf').mkdir()
        (model/'am/final.mdl').write_bytes(b'model');(model/'conf/model.conf').write_text('test')
        manifest={}
        for name in ['lib/libvosk.so','model.zip']:
            (root/name).write_bytes(name.encode());manifest[name]=hashlib.sha256(name.encode()).hexdigest()
        (root/'model/model-receipt.json').write_text(json.dumps({'archive_sha256':manifest['model.zip']}))
        return root,manifest
    def test_configuration_preserves_global_engine_and_backups_original(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);root,manifest=self.resources(folder);config=folder/'config.json';original={'asr_mode':'cli','speak':True,'wake_enabled':False,'asr_audio_ctx':512};config.write_text(json.dumps(original))
            result=configurer.configure(config,root,manifest)
            self.assertEqual(json.loads(Path(result['backup']).read_text()),original)
            updated=json.loads(config.read_text())
            for key,value in original.items():self.assertEqual(updated[key],value)
            self.assertFalse(configurer.configure(config,root,manifest)['changed'])
    def test_corrupt_library_does_not_modify_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);root,manifest=self.resources(folder);config=folder/'config.json';config.write_text('{"asr_mode":"cli"}');before=config.read_bytes();(root/'lib/libvosk.so').write_bytes(b'changed')
            with self.assertRaises(ValueError):configurer.configure(config,root,manifest)
            self.assertEqual(config.read_bytes(),before)
    def test_transcription_is_process_isolated_and_empty_result_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);root,manifest=self.resources(folder);config=folder/'config.json';load(config);configurer.configure(config,root,manifest)
            engine=Engine(load(config));output=folder/'output';output.mkdir()
            try:
                for text in ['兰州是哪个省的城市','']:
                    result={'completed':True,'model_load_s':1.0,'samples':[{'audio_path':str(folder/'input.wav'),'vosk':{'text':text,'decode_s':2.0}}]}
                    def invoke(*args,**kwargs):
                        (output/'vosk-result.json').write_text(json.dumps(result))
                        return json.dumps(result)+'\nEXTRA native output\n'
                    with patch('assistant.core.run',side_effect=invoke) as command:
                        if text:self.assertEqual(engine.transcribe(folder/'input.wav',output,threading.Event(),engine_override='vosk'),text)
                        else:
                            with self.assertRaises(AssistantError):engine.transcribe(folder/'input.wav',output,threading.Event(),engine_override='vosk')
                        self.assertIn('--single-audio',command.call_args.args[0])
                        self.assertIn('offline-asr-worker.py',str(command.call_args.args[0][1]))
                self.assertEqual(engine.config.get('asr_mode','cli'),'cli')
            finally:engine.close()
    def test_missing_result_cannot_reuse_a_stale_transcript(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);root,manifest=self.resources(folder);config=folder/'config.json';load(config);configurer.configure(config,root,manifest)
            engine=Engine(load(config));output=folder/'output';output.mkdir();(output/'vosk-result.json').write_text('{"completed":true}')
            try:
                with patch('assistant.core.run',return_value='{"text":"过期结果"}'):
                    with self.assertRaisesRegex(AssistantError,'有效结果文件'):engine.transcribe(folder/'input.wav',output,threading.Event(),engine_override='vosk')
                self.assertFalse((output/'vosk-result.json').exists())
            finally:engine.close()
    def test_pcm_uses_resident_but_config_can_restore_single_process(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);root,manifest=self.resources(folder);config=folder/'config.json';load(config);configurer.configure(config,root,manifest)
            engine=Engine(load(config));output=folder/'output';output.mkdir();audio=folder/'input.wav'
            engine.current='pcm';engine.tasks['pcm']={'mode':'voice_pcm','cancel':threading.Event()}
            report={'completed':True,'model_load_s':0.0,'model_reused':True,'samples':[{'audio_path':str(audio),'vosk':{'text':'兰州','decode_s':2.0}}]}
            try:
                with patch.object(engine.vosk_runtime,'transcribe',return_value=report) as resident,patch('assistant.core.run') as single:
                    self.assertEqual(engine.transcribe(audio,output,threading.Event(),engine_override='vosk'),'兰州')
                    resident.assert_called_once();single.assert_not_called()
                    self.assertEqual(engine.tasks['pcm']['vosk_timings']['runtime'],'resident')
                engine.config['vosk_pcm_resident']=False
                def invoke(*args,**kwargs):
                    (output/'vosk-result.json').write_text(json.dumps(report));return 'diagnostic'
                with patch.object(engine.vosk_runtime,'transcribe') as resident,patch('assistant.core.run',side_effect=invoke):
                    self.assertEqual(engine.transcribe(audio,output,threading.Event(),engine_override='vosk'),'兰州');resident.assert_not_called()
            finally:engine.close()

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock,patch
import wave
import zipfile

ROOT=Path(__file__).resolve().parents[1]
def module(name,file):
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/file)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
worker=module('offline_worker','offline-asr-worker.py')
trial=module('offline_trial','trial-offline-asr.py')

class OfflineASRTests(unittest.TestCase):
    def test_replay_uses_fixed_audio_not_latest_and_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);ident='a'*32;data=folder/'data'/ident;data.mkdir(parents=True);self.wav(data/'input.wav')
            selection=[{'task':ident,'audio_sha256':worker.digest(data/'input.wav'),'previous_asr_text':'南州'}]
            rows=worker.samples(folder/'config.json',3,selection)
            self.assertEqual(rows[0]['task'],ident);self.assertIsNone(rows[0]['reference_text'])
            (data/'input.wav').write_bytes(b'changed')
            with self.assertRaises(ValueError):worker.samples(folder/'config.json',3,selection)
    def test_whisper_boundary_uses_integer_sample_count(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);audio=folder/'input.wav'
            with wave.open(str(audio),'wb') as output:
                output.setnchannels(1);output.setsampwidth(2);output.setframerate(16000);output.writeframes(b'\0\0'*143360)
            config=folder/'config.json';config.write_text(json.dumps({'whisper_bin':'whisper','whisper_model':'model','asr_audio_ctx':512}))
            sample={'task':'a'*32,'audio_path':str(audio),'audio_sha256':worker.digest(audio)}
            def invoke(argv,**kwargs):
                self.assertEqual(argv[argv.index('-ac')+1],'512')
                Path(argv[-1]+'.txt').write_text('兰州');return MagicMock(returncode=0,stdout='',stderr='')
            with patch.object(worker.subprocess,'run',side_effect=invoke):
                self.assertEqual(worker.compare_whisper(config,sample,folder)['audio_ctx'],512)
    def wav(self,path,channels=1):
        with wave.open(str(path),'wb') as audio:
            audio.setnchannels(channels);audio.setsampwidth(2);audio.setframerate(16000);audio.writeframes(b'\0\0'*8000*channels)
    def library(self):
        lib=MagicMock();lib.vosk_model_new.return_value=1;lib.vosk_recognizer_new.return_value=2
        lib.vosk_recognizer_accept_waveform.side_effect=[1,0]
        lib.vosk_recognizer_result.return_value=json.dumps({'text':'南 州'},ensure_ascii=False).encode()
        lib.vosk_recognizer_final_result.return_value=json.dumps({'text':'是 中 国 哪 个 省 的 城 市'},ensure_ascii=False).encode()
        return lib
    def test_segments_are_preserved_without_fixing_names_by_substitution(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);audio=folder/'input.wav';self.wav(audio);lib=self.library()
            engine=worker.VoskTrial(folder/'libvosk.so',folder/'model',loader=MagicMock(return_value=lib))
            result=engine.transcribe(audio)
            self.assertEqual(result['text'],'南州是中国哪个省的城市')
            self.assertEqual(len(result['segments']),2)
            lib.vosk_recognizer_free.assert_called_once_with(2)
            engine.close();engine.close();lib.vosk_model_free.assert_called_once_with(1)
    def test_decoder_error_still_frees_recognizer(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);audio=folder/'input.wav';self.wav(audio);lib=self.library();lib.vosk_recognizer_accept_waveform.side_effect=[-1]
            engine=worker.VoskTrial(folder/'libvosk.so',folder/'model',loader=MagicMock(return_value=lib))
            with self.assertRaises(RuntimeError):engine.transcribe(audio)
            lib.vosk_recognizer_free.assert_called_once_with(2);engine.close()
    def test_wrong_audio_format_is_not_silently_changed(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);audio=folder/'input.wav';self.wav(audio,2);lib=self.library()
            engine=worker.VoskTrial(folder/'libvosk.so',folder/'model',loader=MagicMock(return_value=lib))
            with self.assertRaises(ValueError):engine.transcribe(audio)
            lib.vosk_recognizer_new.assert_not_called();engine.close()
    def test_model_zip_cannot_escape_destination(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);archive=folder/'model.zip'
            with zipfile.ZipFile(archive,'w') as bundle:bundle.writestr('vosk-model-small-cn-0.22/../../escape','bad')
            with self.assertRaises(ValueError):worker.unpack_model(archive,folder/'model')
            self.assertFalse((folder/'escape').exists())
    def test_abi_follows_python_process_bitness(self):
        self.assertEqual(trial.abi_for('aarch64',32),'armeabi-v7a')
        self.assertEqual(trial.abi_for('aarch64',64),'arm64-v8a')
        with self.assertRaises(ValueError):trial.abi_for('unknown',64)
    def test_wrong_native_architecture_is_rejected_before_upload(self):
        with tempfile.TemporaryDirectory() as folder:
            archive=Path(folder)/'library.aar';elf=bytearray(32);elf[:6]=b'\x7fELF\x01\x01';elf[18:20]=(40).to_bytes(2,'little')
            with zipfile.ZipFile(archive,'w') as bundle:bundle.writestr('jni/arm64-v8a/libvosk.so',elf)
            with self.assertRaises(ValueError):trial.android_libraries(archive,'arm64-v8a')
    def test_cached_download_cannot_be_re_pinned_after_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'model.zip';path.write_bytes(b'original');url='https://example.invalid/model.zip'
            receipt=path.with_suffix('.zip.receipt.json');receipt.write_text(json.dumps({'url':url,'sha256':hashlib.sha256(b'original').hexdigest()}))
            path.write_bytes(b'changed')
            with patch.object(trial,'urlopen',side_effect=AssertionError('must not download')):
                with self.assertRaises(ValueError):trial.download(url,path)
            self.assertEqual(path.read_bytes(),b'changed')
    def test_previous_asr_text_does_not_become_gold_reference(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);data=folder/'data';data.mkdir();ident='a'*32;(data/ident).mkdir();self.wav(data/ident/'input.wav')
            (data/'tasks.jsonl').write_text(json.dumps({'id':ident,'mode':'voice','state':'succeeded','text':'南州'}))
            rows=worker.samples(folder/'config.json',3)
            self.assertEqual(rows[0]['previous_asr_text'],'南州');self.assertIsNone(rows[0]['reference_text'])
            self.assertEqual(rows[0]['audio_sha256'],worker.digest(data/ident/'input.wav'))

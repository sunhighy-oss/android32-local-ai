import base64
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave
from assistant.config import load
from assistant.core import Engine,AssistantError
from assistant.pcm import pcm_info,capture_metrics,MAX_PCM_UPLOAD

def wav_bytes(frames=8000,channels=1,rate=16000):
    output=io.BytesIO()
    with wave.open(output,'wb') as audio:
        audio.setnchannels(channels);audio.setsampwidth(2);audio.setframerate(rate);audio.writeframes(b'\0\0'*frames*channels)
    return output.getvalue()

class PCMValidationTests(unittest.TestCase):
    def test_valid_pcm_and_truncation(self):
        data=wav_bytes();self.assertEqual(pcm_info(data)['frames'],8000)
        for wrong in (data[:-2],wav_bytes(channels=2),wav_bytes(rate=8000),wav_bytes(frames=100),b'x'*(MAX_PCM_UPLOAD+1)):
            with self.assertRaises(ValueError):pcm_info(wrong)
    def test_auto_endpoint_metrics(self):
        info={'auto_stop_enabled':True,'speech_detected':True,'stop_reason':'silence','endpoint_threshold_rms':400}
        self.assertEqual(capture_metrics(info),info)
    def test_metrics_reject_invalid_types_and_ignore_unrelated_keys(self):
        self.assertEqual(capture_metrics({'source':'MIC','session_ms':500,'unrelated':'not retained'}),{'source':'MIC','session_ms':500})
        for bad in ({'session_ms':True},{'session_ms':float('nan')},{'source':'other'},{'start_cue_ok':1},{'stop_reason':'unknown'},{'auto_stop_enabled':1},{'capture_ended_unix_ms':True},{'capture_ended_unix_ms':-1}):
            with self.assertRaises(ValueError):capture_metrics(bad)

class PCMEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.engine=Engine(load(Path(self.temp.name)/'config.json'));self.token='a'*32;self.engine.external_asr=self.token
    def tearDown(self):self.engine.close();self.temp.cleanup()
    def test_upload_is_atomic_deduplicated_and_only_transcribes(self):
        data=wav_bytes()
        with patch.object(self.engine,'vosk_preview_ready',return_value=True),patch.object(self.engine,'transcribe',return_value='拍照') as transcribe,patch.object(self.engine,'record') as record,patch.object(self.engine,'capture') as capture,patch.object(self.engine,'speak') as speak:
            first=self.engine.submit_pcm(self.token,data,{'source':'MIC','session_ms':500})
            deadline=time.monotonic()+2
            while self.engine.tasks[first['id']]['state'] not in ('succeeded','failed') and time.monotonic()<deadline:time.sleep(.01)
            task=self.engine.tasks[first['id']];self.assertEqual(task['state'],'succeeded');self.assertTrue(task['transcript_only'])
            self.assertEqual(task['options']['capture_source'],'android_pcm');self.assertEqual(task['options']['pcm_audio']['frames'],8000)
            self.assertEqual((Path(self.engine.config['data_dir'])/first['id']/'input.wav').read_bytes(),data)
            self.assertIsNone(self.engine.external_asr)
            record.assert_not_called();capture.assert_not_called();speak.assert_not_called();transcribe.assert_called_once()
            self.engine.external_asr='b'*32
            self.assertEqual(self.engine.submit_pcm(self.token,data)['id'],first['id']);self.assertEqual(len(self.engine.tasks),1)
            self.assertEqual(self.engine.external_asr,'b'*32)
            with self.assertRaises(AssistantError):self.engine.submit_pcm(self.token,wav_bytes(frames=9000))
            self.assertNotIn(self.token,json.dumps(self.engine.public(task),ensure_ascii=False))
    def test_invalid_or_queue_failure_preserves_lease_for_retry(self):
        with patch.object(self.engine,'vosk_preview_ready',return_value=True):
            with self.assertRaises(ValueError):self.engine.submit_pcm(self.token,b'bad')
            self.assertEqual(self.engine.external_asr,self.token)
            with patch.object(self.engine,'submit',side_effect=AssistantError('队列满')):
                with self.assertRaises(AssistantError):self.engine.submit_pcm(self.token,wav_bytes())
            self.assertEqual(self.engine.external_asr,self.token);self.assertFalse(self.engine.pcm_completed)
            with self.assertRaises(AssistantError):self.engine.submit_pcm('c'*32,wav_bytes())

import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('asr_score',Path(__file__).resolve().parents[1]/'scripts/score-asr-report.py')
scorer=importlib.util.module_from_spec(spec);spec.loader.exec_module(scorer)

class ASRScoringTests(unittest.TestCase):
    def fixture(self,quality='no_speech',reference=None):
        return ({'benchmark':{'samples':[{'task':'a'*32,'audio_sha256':'1'*64,'vosk':{'text':''},'whisper':{'text':'(字幕製作:貝爾)'}}]}},{'entries':[{'task':'a'*32,'audio_sha256':'1'*64,'quality':quality,'text':reference}]})
    def test_silence_is_scored_separately_without_zero_denominator(self):
        result=scorer.score(*self.fixture())
        self.assertEqual(result['engines']['vosk']['false_activations'],0)
        self.assertEqual(result['engines']['whisper']['false_activations'],1)
        self.assertIsNone(result['engines']['vosk']['cer'])
    def test_unknown_is_excluded_and_mismatched_audio_rejected(self):
        report,refs=self.fixture('unknown');result=scorer.score(report,refs)
        self.assertEqual(result['engines']['whisper']['no_speech_samples'],0)
        refs['entries'][0]['audio_sha256']='2'*64
        with self.assertRaises(ValueError):scorer.score(report,refs)
    def test_stutter_is_not_deleted_and_place_names_are_not_corrected(self):
        report,refs=self.fixture('clear','兰州的，兰州是哪个省市的城市')
        report['benchmark']['samples'][0]['vosk']['text']='兰州的兰州市哪个首次的城市'
        self.assertEqual(scorer.score(report,refs)['engines']['vosk']['character_edits'],3)
        self.assertNotEqual(scorer.normalized('兰州'),scorer.normalized('南州'))

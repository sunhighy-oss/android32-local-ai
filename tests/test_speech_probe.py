import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('speech_probe',Path(__file__).resolve().parents[1]/'scripts/probe-speech-services.py')
probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)

class SpeechProbeTests(unittest.TestCase):
    def test_platform_features_are_version_gated_not_provider_assumptions(self):
        old=probe.platform_capabilities(22);modern=probe.platform_capabilities(31)
        self.assertFalse(old['runtime_microphone_permission_required'])
        self.assertFalse(old['prefer_offline_hint_api_available'])
        self.assertFalse(probe.platform_capabilities(30)['dedicated_on_device_recognizer_api_available'])
        self.assertTrue(modern['dedicated_on_device_recognizer_api_available'])
        for capabilities in (old,modern):
            self.assertFalse(capabilities['service_binding_verified']);self.assertFalse(capabilities['offline_behavior_verified'])
    def test_short_and_full_components_are_normalized_without_duplicates(self):
        self.assertEqual(probe.components('com.iflytek.speechsuite/com.iflytek.iatservice.SpeechService\ncom.baidu.input_huawei/.ImeService\ncom.baidu.input_huawei/com.baidu.input_huawei.ImeService'),['com.iflytek.speechsuite/com.iflytek.iatservice.SpeechService','com.baidu.input_huawei/com.baidu.input_huawei.ImeService'])
    def test_unsupported_query_is_unknown_not_absent(self):
        for code,out,err in [(1,'','Unknown command: query-services'),(0,'Unknown option --brief',''),(0,'','Permission Denial')]:
            result=probe.query_result(code,out,err)
            self.assertFalse(result['query_succeeded']);self.assertEqual(result['availability'],'unknown')
    def test_declared_service_is_not_marked_runtime_usable(self):
        result=probe.query_result(0,'1 services found:\ncom.example.speech/.RecognitionService','')
        self.assertEqual(result['availability'],'declared')
        self.assertNotIn('usable',result)
        self.assertEqual(probe.query_result(0,'No services found','')['availability'],'none_declared')

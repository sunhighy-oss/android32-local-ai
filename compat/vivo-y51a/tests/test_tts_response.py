import importlib.util
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/'api-client.py'
spec=importlib.util.spec_from_file_location('y51a_api_client',path);client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)


class TtsCompletionContractTests(unittest.TestCase):
    def test_empty_success_exit_is_not_confirmation(self):
        with self.assertRaises(RuntimeError):client.checked_tts_response(b'')

    def test_timeout_and_engine_errors_are_failures(self):
        for error in ['tts_initialization_timeout','tts_engine_fell_back','tts_language_unavailable','tts_utterance_failed']:
            with self.subTest(error=error),self.assertRaises(RuntimeError):
                client.checked_tts_response(('{"error":"'+error+'"}').encode())

    def test_requires_a_completed_nonempty_utterance(self):
        for body in [b'{}',b'[]',b'{"status":"completed","utterances":0}',b'{"status":"completed","utterances":true}']:
            with self.subTest(body=body),self.assertRaises(RuntimeError):client.checked_tts_response(body)
        body=b'{"status":"completed","utterances":1}'
        self.assertEqual(client.checked_tts_response(body),body)


if __name__=='__main__':unittest.main()

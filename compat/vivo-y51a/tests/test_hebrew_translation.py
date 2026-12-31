import importlib.util
from pathlib import Path
import threading
import unittest

ROOT = Path(__file__).resolve().parents[3]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


hebrew = module('y51a_hebrew', ROOT / 'compat/vivo-y51a/hebrew_translation.py')
patcher = module('y51a_hebrew_patch', ROOT / 'compat/vivo-y51a/patch-hebrew-backend.py')


class HebrewTranslationTests(unittest.TestCase):
    def test_chunking_preserves_full_mixed_source_and_bounds(self):
        text = ('中文句子。\nEnglish words! שלום 😀 123\n' * 60) + '最后一句'
        parts = hebrew.split_source(text)
        self.assertEqual(''.join(parts), text)
        self.assertTrue(all(0 < len(p) <= 180 and len(p.encode()) <= 360 for p in parts))

    def test_wrong_script_is_not_success(self):
        self.assertFalse(hebrew.is_hebrew_translation('Hello!', '你好'))
        self.assertFalse(hebrew.is_hebrew_translation('你好', '你好'))
        self.assertTrue(hebrew.is_hebrew_translation('שלום', '你好'))
        self.assertTrue(hebrew.is_hebrew_translation('123', '123'))

    def test_cancellation_between_parts_never_returns_partial_success(self):
        from assistant.core import AssistantError
        event = threading.Event()

        class Engine:
            current = 'test'
            tasks = {'test': {}}

            def llm(self, *args, **kwargs):
                event.set()
                return 'שלום'

        engine = Engine()
        with self.assertRaisesRegex(AssistantError, '取消'):
            hebrew.translate(engine, '你好。' * 200, event)
        self.assertEqual(engine.tasks['test']['translation_progress']['completed_parts'], 0)

    def test_all_parts_processed_with_scoped_timeout(self):
        class Engine:
            current = 'test'

            def __init__(self):
                self.tasks = {'test': {}}
                self.calls = []

            def llm(self, messages, cancel, **kwargs):
                self.calls.append((messages, kwargs))
                return 'שלום'

        engine = Engine()
        text = '你好。' * 200
        answer = hebrew.translate(engine, text, threading.Event())
        self.assertEqual(answer.count('שלום'), len(hebrew.split_source(text)))
        self.assertTrue(all(k['require_complete'] and k['request_timeout'] == 600 for _, k in engine.calls))
        self.assertFalse(engine.tasks['test']['translation_progress']['quality_verified'])

    def test_patch_is_atomic_idempotent_and_keeps_other_call_defaults(self):
        original = (ROOT / 'assistant/core.py').read_text()
        result = patcher.patch(original)
        self.assertEqual(patcher.patch(result), result)
        self.assertIn("if require_complete and choice.get('finish_reason')!='stop'", result)
        self.assertIn("if self.translation_target(text,target)=='he'", result)
        with self.assertRaises(ValueError):
            patcher.patch(original.replace('def llm(', 'def unexpected('))


if __name__ == '__main__':
    unittest.main()

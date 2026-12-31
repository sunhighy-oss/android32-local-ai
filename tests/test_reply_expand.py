from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,AssistantError

class ExpansionTests(unittest.TestCase):
    def test_one_expansion_per_source_and_root_question_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            engine=Engine(load(Path(temp)/'config.json'));source='a'*32
            engine.tasks[source]={'id':source,'state':'succeeded','text':'介绍红楼梦','result':'已介绍过的内容。','reply_policy':{'mode':'brief'},'options':{},'cancel':threading.Event()}
            try:
                with patch.object(engine,'submit',return_value={'id':'b'*32,'state':'queued'}) as submit:
                    first=engine.expand_reply(source);engine.tasks[first['id']]=dict(first,cancel=threading.Event())
                    self.assertEqual(engine.expand_reply(source),first);submit.assert_called_once()
                    options=submit.call_args.kwargs['options'];self.assertEqual(options['expand_question'],'介绍红楼梦')
                    self.assertEqual(options['expand_source'],source);self.assertIn('已介绍过的内容',options['previous_answer'])
                    self.assertTrue(options['stream_response']);self.assertEqual(options['reply_style'],'detailed')
                with self.assertRaises(AssistantError):engine.expand_reply('c'*32)
            finally:engine.close()
    def test_detailed_selector_directive_is_kept_for_cache_consistent_history(self):
        with tempfile.TemporaryDirectory() as temp:
            engine=Engine(load(Path(temp)/'config.json'));task={'id':'a'*32,'options':{'reply_style':'detailed'}}
            messages=[{'role':'system','content':'system'},{'role':'user','content':'介绍红楼梦'}]
            try:
                with patch.object(engine,'ensure_llm'),patch('assistant.core.completion_events',return_value=iter([{'type':'delta','text':'新的完整回答。'},{'type':'done'}])),patch.object(engine,'speak'):
                    engine.stream_reply(messages,task,threading.Event())
                self.assertIn('请详细展开',task['llm_effective_user'])
                self.assertEqual(task['llm_effective_user'],messages[-1]['content'])
            finally:engine.close()

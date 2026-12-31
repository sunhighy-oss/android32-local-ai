from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine,route
from assistant.reply_focus import checked_focus,focus_suggestions
from assistant.response_stream import reply_pipeline

class FocusTests(unittest.TestCase):
    def test_topic_hints_and_validation_do_not_require_model(self):
        self.assertEqual(focus_suggestions('介绍红楼梦'),['人物关系','故事主线','写作特色'])
        self.assertEqual(focus_suggestions('解释路由器'),['补充背景','举例说明','解释细节'])
        self.assertEqual(checked_focus(' 人物关系！ ')[1],checked_focus('人物关系')[1])
        self.assertNotEqual(checked_focus('C++')[1],checked_focus('C')[1])
        self.assertNotEqual(checked_focus('C#')[1],checked_focus('C')[1])
        for value in (None,{},'', '!', 'a'*31,'人物\n关系'):
            with self.assertRaises(ValueError):checked_focus(value)
    def test_focus_key_is_deduplicated_but_other_angle_is_allowed(self):
        with tempfile.TemporaryDirectory() as temp:
            config=load(Path(temp)/'config.json');config['llm_prewarm']=False;engine=Engine(config);source='a'*32
            engine.tasks[source]={'id':source,'state':'succeeded','text':'介绍红楼梦','result':'之前已经说明的基本情况。','reply_policy':{'mode':'brief'},'cancel':threading.Event()}
            calls=[]
            def submit(text,mode,options):
                ident=('%032x'%(len(calls)+1));calls.append((text,mode,options))
                task={'id':ident,'state':'queued','text':text,'options':options,'cancel':threading.Event()};engine.tasks[ident]=task
                return engine.public(task)
            try:
                with patch.object(engine,'submit',side_effect=submit):
                    first=engine.expand_reply(source,focus='人物关系')
                    self.assertEqual(engine.expand_reply(source,focus='人物关系！')['id'],first['id'])
                    second=engine.expand_reply(source,focus='故事主线')
                    self.assertNotEqual(first['id'],second['id']);self.assertEqual(len(calls),2)
                    self.assertEqual(calls[0][2]['expand_focus'],'人物关系');self.assertEqual(calls[0][2]['expand_question'],'介绍红楼梦')
                    engine.expand_reply(source,focus='拍照')
                    self.assertEqual(route(calls[-1][0])[0],'chat')
                topics=engine.public(engine.tasks[source])['expansion_topics']
                self.assertEqual(topics[0]['task'],first['id']);self.assertEqual(topics[1]['task'],second['id'])
            finally:engine.close()
    def test_focused_reply_stops_at_two_new_complete_sentences(self):
        with tempfile.TemporaryDirectory() as temp:
            config=load(Path(temp)/'config.json');config.update(llm_prewarm=False,speak=False);engine=Engine(config)
            task={'id':'b'*32,'options':{'reply_style':'detailed','expand_source':'a'*32,'expand_focus':'人物关系'}}
            messages=[{'role':'system','content':'system'},{'role':'user','content':'只补充人物关系'}]
            def events(*args):
                yield {'type':'delta','text':'这里是第一条人物关系。这里是第二条人物关系。这里又重述整本书。'}
                self.fail('focused generation should end after two sentences')
            try:
                with patch.object(engine,'ensure_llm'),patch('assistant.core.completion_events',side_effect=events):
                    result=engine.stream_reply(messages,task,threading.Event())
                self.assertEqual(result,'这里是第一条人物关系。这里是第二条人物关系。')
                self.assertEqual(task['response_limited'],'focused_boundary');self.assertEqual(task['reply_policy']['max_tokens'],128)
            finally:engine.close()
    def test_custom_code_angle_is_not_cut_by_prose_sentence_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            config=load(Path(temp)/'config.json');config.update(llm_prewarm=False,speak=False);engine=Engine(config)
            task={'id':'c'*32,'options':{'reply_style':'detailed','expand_source':'a'*32,'expand_focus':'代码示例'}}
            try:
                with patch.object(engine,'ensure_llm'),patch('assistant.core.completion_events',return_value=iter([{'type':'delta','text':'print(1)'},{'type':'done','finish_reason':'stop'}])):
                    self.assertEqual(engine.stream_reply([{'role':'system','content':''},{'role':'user','content':'请补充代码'}],task,threading.Event()),'print(1)')
                self.assertEqual(task['reply_policy']['focus_strategy'],'structured');self.assertFalse(task['reply_policy']['boundary_stop'])
            finally:engine.close()

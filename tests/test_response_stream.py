import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from assistant.request import stream_events
from assistant.response_stream import reply_pipeline,take_sentence
from assistant.core import Engine
from assistant.config import load

class SSETests(unittest.TestCase):
    def response(self,body):
        stream=io.BytesIO(body);stream.headers={'Content-Type':'text/event-stream; charset=utf-8'};return stream
    def test_role_utf8_finish_usage_and_done(self):
        events=[{'choices':[{'delta':{'role':'assistant'}}]}, {'choices':[{'delta':{'content':'你好。'}}]}, {'choices':[{'delta':{},'finish_reason':'stop'}]}, {'choices':[],'usage':{}}]
        body=b': ping\n\n'+b''.join(('data: '+json.dumps(e,ensure_ascii=False)+'\r\n\r\n').encode() for e in events)+b'data: [DONE]\n\n'
        with patch('assistant.request.urlopen',return_value=self.response(body)):
            result=list(stream_events('http://local',b'{}'))
        self.assertEqual(result,[{'type':'delta','text':'你好。'},{'type':'done','finish_reason':'stop'}])
    def test_truncated_and_oversized_events_are_errors(self):
        for body in [b'data: {"choices":[]}\n\n',b'data: '+b'x'*65537+b'\n\n',b'data: {"error":"bad"}\n\n']:
            with patch('assistant.request.urlopen',return_value=self.response(body)):
                with self.assertRaises(ValueError):list(stream_events('http://local',b'{}'))

class ReplyTests(unittest.TestCase):
    def test_speech_starts_before_generation_finishes_and_no_replay(self):
        speaking=threading.Event();generation_done=threading.Event();spoken=[];task={}
        def events():
            yield {'type':'delta','text':'第一句话。'}
            self.assertTrue(speaking.wait(1),'speech waited for full generation')
            yield {'type':'delta','text':'第二句话。'}
            generation_done.set();yield {'type':'done','finish_reason':'stop'}
        def speak(part,cancel):
            if not spoken:self.assertFalse(generation_done.is_set())
            spoken.append(part);speaking.set()
        result=reply_pipeline(events(),speak,task,threading.Event())
        self.assertEqual(result,'第一句话。第二句话。');self.assertEqual(spoken,['第一句话。','第二句话。'])
        self.assertEqual(task['tts_status'],'completed');self.assertIn('tts_first_dispatch_s',task['timings'])
    def test_http_error_preserves_partial_text_and_stops_future_speech(self):
        heard=threading.Event();spoken=[];task={}
        def events():
            yield {'type':'delta','text':'已经收到的第一句话。'}
            self.assertTrue(heard.wait(1));raise RuntimeError('stream disconnected')
        def speak(part,cancel):spoken.append(part);heard.set()
        with self.assertRaisesRegex(RuntimeError,'disconnected'):reply_pipeline(events(),speak,task,threading.Event())
        self.assertEqual(spoken,['已经收到的第一句话。']);self.assertEqual(task['result'],'已经收到的第一句话。');self.assertEqual(task['tts_status'],'partial_failed')
    def test_cancel_prevents_new_sentence_and_disabled_speech(self):
        cancel=threading.Event();task={};spoken=[]
        def speak(part,stop):spoken.append(part);cancel.set()
        def events():
            yield {'type':'delta','text':'第一句话。'}
            deadline=time.monotonic()+1
            while not cancel.is_set() and time.monotonic()<deadline:time.sleep(.01)
            yield {'type':'delta','text':'不应被播放的第二句。'}
        with self.assertRaisesRegex(RuntimeError,'取消'):reply_pipeline(events(),speak,task,cancel)
        self.assertEqual(spoken,['第一句话。']);self.assertEqual(task['tts_status'],'cancelled')
        with patch('builtins.print'):
            task={};result=reply_pipeline(iter([{'type':'delta','text':'只显示文字。'},{'type':'done'}]),lambda *a:self.fail('speech disabled'),task,threading.Event(),enabled=False)
        self.assertEqual(result,'只显示文字。');self.assertEqual(task['tts_status'],'disabled')
    def test_repeated_sentence_is_limited_and_speech_error_does_not_retry(self):
        sentence='这一句话包含足够多的内容用于检查重复生成。';task={};spoken=[]
        events=iter([{'type':'delta','text':sentence},{'type':'delta','text':sentence},{'type':'done'}])
        result=reply_pipeline(events,lambda p,c:spoken.append(p),task,threading.Event())
        self.assertEqual(result,sentence);self.assertEqual(spoken,[sentence]);self.assertEqual(task['response_limited'],'repeated_sentence')
        task={}
        with patch('builtins.print'):
            def failed(*args):raise RuntimeError('tts unavailable')
            result=reply_pipeline(iter([{'type':'delta','text':'第一句。第二句。'},{'type':'done'}]),failed,task,threading.Event())
        self.assertEqual(result,'第一句。第二句。');self.assertEqual(task['tts_status'],'partial_failed')
    def test_sentence_buffer_keeps_every_character_and_bounds_unpunctuated_output(self):
        text='这是一段没有标点的内容'*20;parts=[]
        while text:
            part,text=take_sentence(text,final=True);parts.append(part)
        self.assertEqual(''.join(parts),'这是一段没有标点的内容'*20);self.assertTrue(all(len(p)<=60 for p in parts))
    def test_engine_chat_stream_is_not_spoken_again_at_completion(self):
        with tempfile.TemporaryDirectory() as temp:
            engine=Engine(load(Path(temp)/'config.json'));task={'id':'a'*32,'mode':'text','text':'你好','options':{'stream_response':True},'cancel':threading.Event()}
            try:
                def reply(messages,task,cancel):task['response_streaming']=True;task['tts_status']='completed';return '你好。'
                with patch.object(engine,'stream_reply',side_effect=reply) as stream,patch.object(engine,'llm') as normal,patch.object(engine,'speak') as speak:
                    self.assertEqual(engine.execute(task),'你好。');stream.assert_called_once();normal.assert_not_called();speak.assert_not_called()
                self.assertEqual(engine.history[-1]['content'],'你好。')
            finally:engine.close()

class StreamProcessTests(unittest.TestCase):
    def test_child_protocol_progress_and_cancellation_are_reaped(self):
        import subprocess
        import sys
        from assistant.response_stream import completion_events
        original=subprocess.Popen;children=[]
        script="import json,time;print(json.dumps({'type':'delta','text':'first'}),flush=True);time.sleep(30)"
        def spawn(command,**kwargs):
            child=original([sys.executable,'-c',script],**kwargs);children.append(child);return child
        with tempfile.TemporaryDirectory() as temp,patch('assistant.response_stream.subprocess.Popen',side_effect=spawn):
            cancel=threading.Event();events=completion_events('http://unused',{},temp,cancel)
            self.assertEqual(next(events),{'type':'delta','text':'first'})
            cancel.set()
            with self.assertRaisesRegex(RuntimeError,'取消'):next(events)
            self.assertIsNotNone(children[0].poll())
    def test_first_clause_can_be_spoken_without_waiting_for_whole_sentence(self):
        text='这是一个已经足够长的起始分句，后面内容仍在生成'
        part,tail=take_sentence(text,first=True)
        self.assertEqual(part+tail,text);self.assertTrue(part.endswith('，'))

class TimingDiagnosticsTests(unittest.TestCase):
    def test_transport_metrics_are_separate_from_content_and_filter_server_fields(self):
        events=[{'id':'chatcmpl-test','usage':None,'choices':[{'delta':{'content':'你好。'}}]},
                {'timings':{'prompt_n':80,'prompt_ms':14000.0,'predicted_n':3,'cache_n':0,'secret':'not copied','predicted_ms':float('inf')},'usage':{'prompt_tokens':80,'completion_tokens':3},'choices':[{'delta':None,'finish_reason':'stop'}]}]
        body=b''.join(('data: '+json.dumps(e,ensure_ascii=False)+'\n\n').encode() for e in events)+b'data: [DONE]\n\n'
        response=io.BytesIO(body);response.headers={'Content-Type':'text/event-stream'}
        with patch('assistant.request.urlopen',return_value=response):result=list(stream_events('http://local',b'{}',diagnostics=True))
        phases=[item['phase'] for item in result if item['type']=='meta']
        self.assertEqual(phases,['request_started','headers_received','first_content','stream_complete'])
        done=result[-2];self.assertEqual(done['server_timings']['prompt_n'],80);self.assertNotIn('secret',done['server_timings']);self.assertNotIn('predicted_ms',done['server_timings'])
        task={};reply_pipeline(iter(result),lambda *a:None,task,threading.Event(),enabled=False)
        self.assertEqual(task['result'],'你好。');self.assertEqual(task['llm_transport']['stream_complete']['usage']['completion_tokens'],3)
        self.assertEqual(task['llm_transport']['stream_complete']['request_id'],'chatcmpl-test')
    def test_prepare_and_prompt_profile_are_measured_without_changing_history(self):
        with tempfile.TemporaryDirectory() as temp:
            engine=Engine(load(Path(temp)/'config.json'));task={'id':'c'*32,'timings':{}}
            messages=[{'role':'system','content':'系统'},{'role':'user','content':'上轮'},{'role':'assistant','content':'回答'},{'role':'user','content':'问题'}]
            try:
                with patch.object(engine,'ensure_llm') as prepare,patch('assistant.core.completion_events',return_value=iter([{'type':'delta','text':'你好。'},{'type':'done'}])),patch.object(engine,'speak'):
                    self.assertEqual(engine.stream_reply(messages,task,threading.Event()),'你好。');prepare.assert_called_once()
                self.assertEqual(task['llm_prompt_profile']['history_messages'],2);self.assertEqual(task['llm_prompt_profile']['history_chars'],4);self.assertIn('llm_prepare_s',task['timings'])
                self.assertEqual(len(messages),4)
            finally:engine.close()

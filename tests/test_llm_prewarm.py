from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch,MagicMock
from urllib.error import URLError,HTTPError
from assistant.config import load
from assistant.core import Engine,AssistantError

class PrewarmTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name)
        config=load(root/'config.json');config['llm_prewarm']=False
        for key,name in [('llama_bin','llama-server'),('llama_model','model.gguf')]:
            path=root/name;path.touch();config[key]=str(path)
        self.engine=Engine(config)
    def tearDown(self):self.engine.close();self.temp.cleanup()
    def healthy(self):
        response=MagicMock();response.__enter__.return_value.status=200;return response
    def test_prewarm_and_foreground_share_single_launch(self):
        ready=threading.Event();process=MagicMock();process.poll.return_value=None
        def url(*args,**kwargs):
            if ready.is_set():return self.healthy()
            raise URLError('not running')
        def spawn(*args,**kwargs):ready.set();return process
        self.engine.config['llm_prewarm']=True
        with patch('assistant.core.urlopen',side_effect=url),patch('assistant.core.subprocess.Popen',side_effect=spawn) as popen:
            self.engine.start_llm_prewarm(delay=0)
            self.engine.ensure_llm(threading.Event())
            self.engine.llm_warm_thread.join(2)
            popen.assert_called_once();self.assertEqual(self.engine.status()['llm_preparation']['phase'],'ready')
        self.engine.llm_process=None
    def test_existing_loading_service_is_not_launched_twice(self):
        loading=HTTPError('http://local/health',503,'loading',{},None)
        with patch('assistant.core.urlopen',side_effect=[loading,self.healthy()]),patch('assistant.core.subprocess.Popen') as spawn:
            self.engine.ensure_llm(threading.Event());spawn.assert_not_called()
        self.assertEqual(self.engine.llm_preparation['phase'],'ready')

    def test_dead_owned_child_does_not_reject_external_loading_service(self):
        dead=MagicMock();dead.poll.return_value=137;self.engine.llm_process=dead
        loading=HTTPError('http://local/health',503,'loading',{},None)
        with patch('assistant.core.urlopen',side_effect=[loading,self.healthy()]),patch('assistant.core.subprocess.Popen') as spawn:
            self.engine.ensure_llm(threading.Event());spawn.assert_not_called()
        dead.wait.assert_called_once();self.assertIsNone(self.engine.llm_process)
        self.assertEqual(self.engine.llm_preparation['phase'],'ready')

    def test_timed_out_owned_child_is_reaped_and_next_request_can_restart(self):
        process=MagicMock();process.poll.return_value=None;clock=[1000.0]
        cancel=MagicMock();cancel.is_set.return_value=False
        def wait(seconds):clock[0]+=181;return False
        cancel.wait.side_effect=wait
        with patch('assistant.core.time.monotonic',side_effect=lambda:clock[0]),patch('assistant.core.urlopen',side_effect=URLError('unavailable')),patch('assistant.core.subprocess.Popen',return_value=process) as spawn:
            with self.assertRaisesRegex(AssistantError,'加载超时'):self.engine.ensure_llm(cancel)
            spawn.assert_called_once()
        process.terminate.assert_called_once();process.wait.assert_called_once_with(3)
        self.assertIsNone(self.engine.llm_process)
        self.assertEqual(self.engine.llm_preparation['phase'],'error')
        replacement=MagicMock();replacement.poll.return_value=None
        with patch('assistant.core.urlopen',side_effect=[URLError('not running'),self.healthy()]),patch('assistant.core.subprocess.Popen',return_value=replacement) as spawn:
            self.engine.ensure_llm(threading.Event());spawn.assert_called_once()
        self.assertEqual(self.engine.llm_preparation['phase'],'ready')
        self.engine.llm_process=None

    def test_external_loading_timeout_does_not_launch_or_kill_service(self):
        clock=[1000.0];cancel=MagicMock();cancel.is_set.return_value=False
        def wait(seconds):clock[0]+=181;return False
        cancel.wait.side_effect=wait
        def loading(*args,**kwargs):raise HTTPError('http://local/health',503,'loading',{},None)
        with patch('assistant.core.time.monotonic',side_effect=lambda:clock[0]),patch('assistant.core.urlopen',side_effect=loading),patch('assistant.core.subprocess.Popen') as spawn:
            with self.assertRaisesRegex(AssistantError,'加载超时'):self.engine.ensure_llm(cancel)
        spawn.assert_not_called();self.assertIsNone(self.engine.llm_process)
    def test_cancelled_lock_wait_and_shutdown_stop_preparing(self):
        self.engine.llm_prepare_lock.acquire();cancel=threading.Event();cancel.set()
        try:
            with self.assertRaisesRegex(AssistantError,'取消'):self.engine.ensure_llm(cancel)
        finally:self.engine.llm_prepare_lock.release()
        started=threading.Event()
        def prepare(cancel):started.set();cancel.wait(2)
        self.engine.config['llm_prewarm']=True
        with patch.object(self.engine,'_ensure_llm_locked',side_effect=prepare):
            self.engine.start_llm_prewarm(delay=0);self.assertTrue(started.wait(1));self.engine.close()
            self.assertFalse(self.engine.llm_warm_thread.is_alive())
    def test_disabled_or_external_model_is_not_warmed(self):
        self.engine.start_llm_prewarm(delay=0);self.assertIsNone(self.engine.llm_warm_thread)
        self.engine.config.update(llm_prewarm=True,llm_url='http://remote:8081')
        self.engine.start_llm_prewarm(delay=0);self.assertIsNone(self.engine.llm_warm_thread)
    def test_auto_prewarm_respects_physical_memory_and_explicit_override(self):
        self.engine.config.pop('llm_prewarm')
        with patch('assistant.core.Path.read_text',return_value='MemTotal: 2000000 kB\n'):
            self.assertFalse(self.engine.llm_prewarm_enabled())
        with patch('assistant.core.Path.read_text',return_value='MemTotal: 3800000 kB\n'):
            self.assertTrue(self.engine.llm_prewarm_enabled())
        self.engine.config['llm_prewarm']=False;self.assertFalse(self.engine.llm_prewarm_enabled())
    def test_short_prompt_and_verbose_rollback_keep_history(self):
        history=[{'role':'user','content':'兰州在哪里'},{'role':'assistant','content':'甘肃'}]
        self.engine.history=list(history)
        for compact in (True,False):
            self.engine.config['stream_compact_prompt']=compact
            task={'id':('a' if compact else 'b')*32,'mode':'text','text':'它有什么景点','options':{'stream_response':True},'cancel':threading.Event()}
            def reply(messages,*args):
                self.assertEqual(messages[1:3],history)
                self.assertEqual(messages[-1]['content'],'它有什么景点')
                self.assertEqual(len(messages[0]['content'])<40,compact)
                return '景点介绍。'
            with patch.object(self.engine,'stream_reply',side_effect=reply),patch.object(self.engine,'speak'):
                self.engine.execute(task)
            self.engine.history=list(history)

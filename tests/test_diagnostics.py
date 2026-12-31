import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from assistant.config import load
from assistant.core import Engine
from assistant.diagnostics import memory,numeric,snapshot


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.config=load(self.root/'config.json');self.config['llm_prewarm']=False;self.engine=Engine(self.config)
    def tearDown(self):self.engine.close();self.tmp.cleanup()
    def test_snapshot_never_exports_content_paths_ids_or_raw_errors_and_is_readonly(self):
        marker='PRIVATE-PERSON-CONTENT'
        self.engine.config.update(model=marker,secret=marker,llama_model=str(self.root/marker),threads=marker)
        self.engine.llm_preparation={'phase':'error','error':marker}
        self.engine.current=marker;self.engine.external_asr=marker
        self.engine.tasks[marker]={'id':marker,'text':marker,'result':marker,'error':marker,'state':'failed','cancel':threading.Event(),'timings':{'asr_s':2.5,'secret':marker,'llm_s':marker}}
        with patch.object(self.engine,'ensure_llm') as ensure,patch.object(self.engine,'record') as record,patch.object(self.engine,'capture') as camera,patch.object(self.engine,'speak') as speak:
            report=self.engine.diagnostics()
            for operation in (ensure,record,camera,speak):operation.assert_not_called()
        text=json.dumps(report,ensure_ascii=False);self.assertNotIn(marker,text);self.assertNotIn(str(self.root),text)
        self.assertNotIn('tasks',report);self.assertNotIn('config',report)
        self.assertEqual(report['runtime']['recent_numeric_timings'],[{'asr_s':2.5}])
        self.assertEqual(report['runtime']['retained_task_counts']['failed'],1)
        self.assertEqual(report['owned_processes']['llm']['state'],'not_owned')
        self.assertEqual(self.engine.current,marker)
    def test_memory_parser_is_allowlisted_and_handles_unavailable_platform(self):
        path=self.root/'status';path.write_text('Name: PRIVATE\nVmRSS: 120 kB\nVmHWM: 130 kB\nThreads: 4\nOther: 500 kB\n')
        self.assertEqual(memory(path),{'VmRSS':122880,'VmHWM':133120,'Threads':4})
        self.assertEqual(memory(self.root/'missing'),{})
        self.assertIsNone(numeric(float('nan')));self.assertIsNone(numeric(True));self.assertIsNone(numeric('private'))
    def test_startup_checks_do_not_claim_reboot_verified(self):
        home=self.root/'home';(home/'.termux/boot').mkdir(parents=True);(home/'.phone-assistant').mkdir()
        (home/'.termux/boot/20-phone-assistant').write_text('private source')
        (home/'.phone-assistant/autostart.sh').write_text(str(self.config['config_file']))
        report=snapshot(self.config,{}, {},home=home)
        self.assertTrue(report['startup']['configuration_reference_matches']);self.assertFalse(report['startup']['boot_execution_verified'])
        self.assertNotIn(str(home),json.dumps(report))
    def test_observer_records_numeric_samples_and_restarts_without_raw_errors(self):
        spec=importlib.util.spec_from_file_location('observer',Path(__file__).resolve().parents[1]/'scripts/observe-health.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        count=[0]
        def get(port,path,token=''):
            if path=='/api/bootstrap':return {'token':'PRIVATE-TOKEN'}
            count[0]+=1
            if count[0]==2:raise RuntimeError('PRIVATE-ERROR-PATH')
            return {'runtime':{'uptime_s':100 if count[0]==1 else 20,'task_active':False},'raw':'PRIVATE-CONTENT','disk':{'free_bytes':1000}}
        out=self.root/'health.jsonl'
        with patch.object(module,'get',side_effect=get),patch.object(module.time,'sleep') as sleep:module.observe(18765,3,10,out)
        rows=[json.loads(line) for line in out.read_text().splitlines()]
        self.assertFalse(rows[2]['backend_available']);self.assertTrue(rows[3]['uptime_reset_observed'])
        self.assertNotIn('PRIVATE',out.read_text());self.assertEqual(sleep.call_count,2)
        self.assertEqual(out.stat().st_mode&0o777,0o600)
        with self.assertRaises(FileExistsError):module.observe(18765,1,10,out)

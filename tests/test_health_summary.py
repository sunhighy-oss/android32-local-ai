import importlib.util
import base64
import hashlib
import shlex
import subprocess
import sys
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('health_summary',Path(__file__).resolve().parents[1]/'scripts/summarize-health.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class HealthSummaryTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.path=self.root/'health.jsonl'
    def tearDown(self):self.tmp.cleanup()
    def save(self,rows,requested=3):
        header={'schema_version':1,'kind':'manual_health_observations','requested_samples':requested,'interval_s':60}
        self.path.write_text('\n'.join(json.dumps(row) for row in [header]+rows)+'\n')
    def frame(self,data):
        payload={'kind':'health_log_transfer','schema_version':1,'encoding':'base64','bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'data':base64.b64encode(data).decode('ascii')}
        return module.TRANSFER_MARKER+json.dumps(payload).encode()+b'\n'
    def sample(self,i,available=True,uptime=None):
        return {'sample':i,'observed_at':1000+i*60,'backend_available':available,'uptime_s':i*60 if uptime is None else uptime,'backend_rss_bytes':100+i,'system_available_bytes':1000-i,'disk_free_bytes':2000,'PRIVATE':'PRIVATE-TEXT'}
    def test_complete_samples_metrics_privacy_and_no_false_stability_claim(self):
        self.save([self.sample(i) for i in (1,2,3)]);report=module.summarize(self.path)
        self.assertTrue(report['collection_complete']);self.assertEqual(report['result'],'no_outage_or_restart_observed');self.assertEqual(report['observed_span_s'],120)
        self.assertEqual(report['metrics']['backend_rss_bytes']['net_change'],2);self.assertFalse(report['memory_leak_diagnosed']);self.assertFalse(report['continuous_availability_verified']);self.assertFalse(report['reboot_verified']);self.assertNotIn('PRIVATE',json.dumps(report))
        target=self.root/'summary.json';module.write_summary(report,target);self.assertEqual(target.stat().st_mode&0o777,0o600)
        with self.assertRaises(FileExistsError):module.write_summary(report,target)
    def test_outage_recovery_and_reset_are_distinct_observations(self):
        self.save([self.sample(1,uptime=500),self.sample(2,False),self.sample(3,uptime=20)]);report=module.summarize(self.path)
        self.assertEqual(report['unreachable_samples'],1);self.assertEqual(report['reachable_again_samples'],[3]);self.assertEqual(report['uptime_reset_samples'],[3]);self.assertEqual(report['result'],'review_needed')
        self.assertEqual(report['unreachable_spans'],[{'first_sample':2,'last_sample':2,'samples':1}])
    def test_partial_duplicate_clock_regression_and_truncated_line(self):
        self.save([self.sample(1),self.sample(1),self.sample(3)]);report=module.summarize(self.path);self.assertFalse(report['collection_complete']);self.assertIn('invalid_rows',report['warnings']);self.assertIn('nonsequential_samples',report['warnings'])
        rows=[self.sample(1),self.sample(2)];rows[-1]['observed_at']=0;self.save(rows);report=module.summarize(self.path);self.assertEqual(report['wall_clock_regressions'],1);self.assertIsNone(report['observed_span_s'])
        with self.path.open('a') as stream:stream.write('{"PRIVATE":"unfinished')
        report=module.summarize(self.path);self.assertFalse(report['collection_complete']);self.assertIn('unterminated_last_line',report['warnings']);self.assertNotIn('PRIVATE',json.dumps(report))
    def test_latest_device_log_is_read_only_and_unknown_fields_stay_private(self):
        self.save([self.sample(i) for i in (1,2,3)]);calls=[]
        def adb(*parts):
            calls.append(parts)
            if len(parts)==2 and parts[0]=='shell':return b'/data/data/com.termux/files/home/assistant-health-20261229-100000.jsonl\n/data/data/com.termux/files/home/assistant-health-20261229-110000.jsonl\n/private/file\n'
            self.assertEqual(parts[:2],('shell','-T'));self.assertIn('/bin/python -c',parts[-1]);self.assertNotIn('/system/bin/head',parts[-1]);self.assertIn('110000.jsonl',parts[-1]);return self.frame(self.path.read_bytes())
        report=module.collect_latest('device',adb);self.assertEqual(report['source_log'],'assistant-health-20261229-110000.jsonl');self.assertEqual(len(calls),2);self.assertNotIn('PRIVATE',json.dumps(report))
        self.assertTrue(calls[0][1].startswith('run-as com.termux /system/bin/sh -c '));self.assertIn('assistant-health-????????-??????.jsonl',calls[0][1])
    def test_generated_remote_python_reader_and_bom_header_end_to_end(self):
        self.save([self.sample(i) for i in (1,2,3)]);source=self.root/"space and 'quote.jsonl";data=b'\xef\xbb\xbf'+self.path.read_bytes();source.write_bytes(data)
        outer=shlex.split(module.remote_reader(str(source)));self.assertEqual(outer[:4],['run-as','com.termux','/system/bin/sh','-c'])
        inner=shlex.split(outer[-1]);index=inner.index('-c');result=subprocess.run([sys.executable,'-c',inner[index+1],inner[index+2]],capture_output=True,check=True,timeout=10)
        received,notices=module.parse_transfer(result.stdout);self.assertEqual(received,data);self.assertEqual(notices,0)
        self.assertTrue(module.summarize(source)['collection_complete']);self.assertEqual(source.read_bytes(),data)
    def test_transport_warning_integrity_and_tool_error_classification(self):
        self.save([self.sample(1)],requested=1);frame=self.frame(self.path.read_bytes())
        received,notices=module.parse_transfer(b'linker warning\n'+frame+b'tool note\n');self.assertEqual(received,self.path.read_bytes());self.assertEqual(notices,2)
        with self.assertRaisesRegex(ValueError,'采集命令'):module.parse_transfer(b"head: Unknown option 'c'\n")
        with self.assertRaises(ValueError):module.parse_transfer(frame+frame)
        payload=json.loads(frame[len(module.TRANSFER_MARKER):]);payload['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'摘要不匹配'):module.parse_transfer(module.TRANSFER_MARKER+json.dumps(payload).encode())
    def test_invalid_original_log_is_preserved_without_device_write(self):
        original=b'not observation json\n';calls=[]
        def adb(*args):
            calls.append(args)
            if len(args)==2:return b'/data/data/com.termux/files/home/assistant-health-20261229-110000.jsonl\n'
            return self.frame(original)
        with self.assertRaisesRegex(ValueError,'已保留电脑端原始副本'):module.collect_latest('device',adb,failure_dir=self.root)
        saved=list(self.root.glob('health-input-*.jsonl'));self.assertEqual(len(saved),1);self.assertEqual(saved[0].read_bytes(),original);self.assertEqual(saved[0].stat().st_mode&0o777,0o600)
        self.assertTrue(all(args[0]=='shell' for args in calls))
    def test_empty_bad_header_and_overlong_line_are_rejected(self):
        for content in ('','{}\n','x\n'):
            self.path.write_text(content)
            with self.assertRaises(ValueError):module.summarize(self.path)
        self.save([])
        with self.path.open('a') as stream:stream.write('x'*(module.MAX_LINE+1))
        with self.assertRaises(ValueError):module.summarize(self.path)

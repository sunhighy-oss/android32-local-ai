import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('verify_startup',Path(__file__).resolve().parents[1]/'scripts/verify-startup.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class VerifyStartupTests(unittest.TestCase):
    def test_reboot_verification_never_launches_termux(self):
        calls=[];boot_reads=0
        def run(argv,**kwargs):
            nonlocal boot_reads
            calls.append(argv)
            if argv[-1]=='get-state':out='device'
            elif 'pm path' in argv[-1]:out='package:/data/app/boot.apk'
            elif argv[-1]=='cat /proc/sys/kernel/random/boot_id':out='before'
            elif 'getprop sys.boot_completed' in argv[-1]:out='after\n1'
            elif '-T' in argv:out=json.dumps({'port':18765,'wake_enabled':True,'boot_script':True,'launcher':True,'correct_config':True})
            elif 'tcp:0' in argv:out='45555'
            else:out=''
            return subprocess.CompletedProcess(argv,0,out.encode(),b'')
        def urlopen(request,**kwargs):
            data={'service':'phone-assistant'} if request.full_url.endswith('/api/health') else {'wake':{'enabled':True,'phase':'recording_wake'}}
            return io.BytesIO(json.dumps(data).encode())
        with tempfile.TemporaryDirectory() as tmp,patch.object(module,'ROOT',Path(tmp)),patch.object(module.subprocess,'run',side_effect=run),patch.object(module,'urlopen',side_effect=urlopen),patch.object(sys,'argv',['verify','--serial','test-device','--config','/device/config.json','--reboot']):
            self.assertEqual(module.main(),0)
            report=json.loads(next((Path(tmp)/'device-results').glob('startup-*.json')).read_text())
            self.assertTrue(report['boot_verified'])
            self.assertEqual(report['boot_id_after'],'after')
            self.assertFalse(any('am start' in str(c) or 'service.sh start' in str(c) for c in calls))
            self.assertTrue(any('--remove' in c for c in calls))
    def test_missing_boot_addon_prevents_reboot(self):
        calls=[]
        def run(argv,**kwargs):
            calls.append(argv)
            out=b'device' if argv[-1]=='get-state' else (b'package:com.termux\npackage:com.termux.api' if argv[-1]=='pm list packages com.termux' else b'')
            return subprocess.CompletedProcess(argv,1 if argv[-1]=='pm path com.termux.boot' else 0,out,b'')
        with tempfile.TemporaryDirectory() as tmp,patch.object(module,'ROOT',Path(tmp)),patch.object(module.subprocess,'run',side_effect=run),patch.object(sys,'argv',['verify','--serial','test','--config','/device/config.json','--reboot']):
            self.assertEqual(module.main(),1)
            self.assertFalse(any(c[-1]=='reboot' for c in calls))
            report=json.loads(next((Path(tmp)/'device-results').glob('startup-*.json')).read_text())
            self.assertIn('未安装 Termux:Boot',report['error'])

    def test_runtime_only_repairs_missing_forward_without_reboot(self):
        calls=[]; requests=0
        def run(argv,**kwargs):
            calls.append(argv)
            if argv[-1]=='get-state':out='device'
            elif 'pm path' in argv[-1]:out='package:/data/app/boot.apk'
            elif '-T' in argv:out=json.dumps({'port':18765,'wake_enabled':False,'boot_script':True,'launcher':True,'correct_config':True})
            elif 'tcp:0' in argv:out='45555' if sum('tcp:0' in c for c in calls)==1 else '45556'
            else:out=''
            return subprocess.CompletedProcess(argv,0,out.encode(),b'')
        def http(request,**kwargs):
            nonlocal requests
            requests+=1
            if requests==1:raise ConnectionRefusedError('lost forwarding')
            self.assertIn(':45556/',request.full_url)
            return io.BytesIO(json.dumps({'service':'phone-assistant'}).encode())
        with tempfile.TemporaryDirectory() as tmp,patch.object(module,'ROOT',Path(tmp)),patch.object(module.subprocess,'run',side_effect=run),patch.object(module,'urlopen',side_effect=http),patch.object(module.time,'sleep'),patch.object(sys,'argv',['verify','--serial','test','--config','/device/config.json','--runtime-only']):
            self.assertEqual(module.main(),0)
            report=json.loads(next((Path(tmp)/'device-results').glob('startup-*.json')).read_text())
            self.assertFalse(report['boot_verified'])
            self.assertTrue(report['runtime_verified'])
            self.assertFalse(any(c[-1]=='reboot' or 'am start' in str(c) for c in calls))
            self.assertTrue(any(c[-2:]==['--remove','tcp:45556'] for c in calls))

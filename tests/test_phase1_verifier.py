import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location('phase1_verify',Path(__file__).resolve().parents[1]/'scripts/verify-phase1.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class Phase1VerifierTests(unittest.TestCase):
    def test_read_only_checks_and_only_owned_forward_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'dist').mkdir();apk=b'installed apk';(root/'dist/phone-assistant-asr-preview.json').write_text(json.dumps({'apk_sha256':hashlib.sha256(apk).hexdigest()}));calls=[]
            def adb(*args):
                calls.append(args)
                if args==('get-state',):return 'device'
                if args[:3]==('shell','pm','path'):return 'package:/data/app/test/base.apk'
                if args[0]=='pull':Path(args[-1]).write_bytes(apk);return ''
                if args==('forward','tcp:0','tcp:18765'):return '45123'
                if args==('forward','--remove','tcp:45123'):return ''
                raise AssertionError(args)
            def get(local,device,path,token=''):
                self.assertEqual((local,device),(45123,18765))
                if path=='/api/health':return {'ready':True,'service':'phone-assistant'}
                if path=='/api/status':return dict.fromkeys(('voice_review_supported','pcm_capture_supported','pcm_stream_supported','reader_session_supported'),True)|{'tasks':[{'text':'PRIVATE'}]}
                if path.startswith('/api/reader/books'):return dict.fromkeys(('catalog_supported','rename_supported','archive_supported','content_search_supported','book_find_supported','text_export_supported'),True)|{'books':[{'title':'PRIVATE'}]}
                if path=='/api/bootstrap':return {'token':'PRIVATE-TOKEN'}
                if path=='/api/diagnostics':self.assertEqual(token,'PRIVATE-TOKEN');return {'backend_available':True}
                raise AssertionError(path)
            report=module.inspect('device',18765,root,adb,get);self.assertTrue(report['automated_checks_passed']);self.assertEqual(report['manual_acceptance'],'pending');self.assertNotIn('PRIVATE',json.dumps(report));self.assertFalse(report['phone_mutating_tests_run'])
            def fail(*args):raise RuntimeError('offline')
            report=module.inspect('device',18765,root,adb,fail);self.assertFalse(report['automated_checks_passed']);self.assertTrue(report['checks']['own_forward_removed'])

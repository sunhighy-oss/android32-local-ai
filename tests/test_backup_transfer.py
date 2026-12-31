import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import threading
import zipfile
from assistant.config import load
from assistant.core import Engine,AssistantError


class BackupTransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.config=load(Path(self.tmp.name)/'config.json');self.config['llm_prewarm']=False
        self.engine=Engine(self.config);self.m=self.engine.maintenance
    def tearDown(self):self.engine.close();self.tmp.cleanup()
    def test_import_validated_backup_is_renamed_without_restoring_live_data(self):
        saved=self.m.snapshot();source=self.m.archive_path(saved['id']);original=source.read_bytes()
        config=Path(self.config['config_file']);config.write_text('{"marker":"current"}')
        result=self.engine.import_backup_file(source)
        self.assertTrue(result['imported']);self.assertFalse(result['restored']);self.assertNotEqual(result['id'],saved['id'])
        self.assertEqual(self.m.archive_path(result['id']).read_bytes(),original)
        self.assertEqual(json.loads(config.read_text()),{'marker':'current'})
        self.assertEqual(len(self.m.listing()),2)
        self.assertEqual(self.m.archive_path(result['id']).stat().st_mode&0o777,0o600)
    def test_corrupt_traversal_and_invalid_manifest_do_not_add_backups(self):
        upload=Path(self.tmp.name)/'import.zip'
        for entries in ({'../config.json':b'{}','manifest.json':b'{}'},{'manifest.json':b'[]'},{'manifest.json':b'{"version":1,"files":{"config.json":{}}}','config.json':b'{}'}):
            with zipfile.ZipFile(upload,'w') as z:
                for name,body in entries.items():z.writestr(name,body)
            with self.assertRaises(ValueError):self.m.import_archive(upload)
        upload.write_bytes(b'not zip')
        with self.assertRaises(ValueError):self.m.import_archive(upload)
        self.assertEqual(self.m.listing(),[])
    def test_import_rejects_unexpected_database_triggers(self):
        saved=self.m.snapshot();source=self.m.archive_path(saved['id'])
        with zipfile.ZipFile(source) as z:entries={n:z.read(n) for n in z.namelist()}
        dbpath=Path(self.tmp.name)/'injected.sqlite3';dbpath.write_bytes(entries['reading.sqlite3'])
        with sqlite3.connect(dbpath) as db:db.execute('CREATE TRIGGER unexpected AFTER UPDATE ON books BEGIN DELETE FROM chunks; END')
        entries['reading.sqlite3']=dbpath.read_bytes();manifest=json.loads(entries['manifest.json']);body=entries['reading.sqlite3']
        manifest['files']['reading.sqlite3']={'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()};entries['manifest.json']=json.dumps(manifest).encode()
        upload=Path(self.tmp.name)/'import.zip'
        with zipfile.ZipFile(upload,'w') as z:
            for name,body in entries.items():z.writestr(name,body)
        with self.assertRaisesRegex(ValueError,'触发器'):self.m.import_archive(upload)
        self.assertEqual(len(self.m.listing()),1)
    def test_import_during_recording_is_rejected_and_id_cannot_escape_directory(self):
        saved=self.m.snapshot();self.engine.external_asr='a'*32
        with self.assertRaises(AssistantError):self.engine.import_backup_file(self.m.archive_path(saved['id']))
        for ident in ('../config.json','file.zip','/tmp/file',''):
            with self.assertRaises(ValueError):self.m.archive_path(ident)

    def test_status_remains_available_and_submissions_refuse_active_maintenance(self):
        started=threading.Event();release=threading.Event();answered=threading.Event();result=[]
        def hold():
            with self.engine.maintenance_access():started.set();release.wait(3)
        worker=threading.Thread(target=hold);worker.start();self.assertTrue(started.wait(1))
        def status():result.append(self.engine.status());answered.set()
        reader=threading.Thread(target=status);reader.start()
        try:
            self.assertTrue(answered.wait(1),'status must remain responsive during validation')
            self.assertTrue(result[0]['maintenance_active'])
            with self.assertRaises(AssistantError):self.engine.submit('hello')
            with self.assertRaises(ValueError):self.engine.wake.set_enabled(True,persist=False)
        finally:release.set();worker.join(2);reader.join(2)
        self.assertFalse(self.engine.status()['maintenance_active'])

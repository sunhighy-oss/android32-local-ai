import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
import zipfile
from unittest.mock import MagicMock,patch
from assistant.config import load
from assistant.core import Engine,AssistantError
from assistant.maintenance import Maintenance,runtime_lock


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.config=load(Path(self.temp.name)/'config.json');self.config.update(llm_prewarm=False,speak=False)
        self.engine=Engine(self.config);self.m=self.engine.maintenance
    def tearDown(self):self.engine.close();self.temp.cleanup()
    def test_backup_database_roundtrip_and_rollback_snapshot(self):
        book=Path(self.temp.name)/'story.txt';book.write_text('这是需要保存的文档。')
        imported=self.engine.reading.import_file(book,'story.txt')
        self.engine.reading.progress(imported['id'],0,2,'normal')
        saved=self.m.snapshot();self.assertIn('reading.sqlite3',saved['includes'])
        self.engine.reading.progress(imported['id'],0,3,'normal')
        preview=self.m.restore(saved['id']);self.assertTrue(preview['requires_stopped_backend'])
        self.assertEqual(self.engine.reading.book(imported['id'])['offset'],3)
        with runtime_lock(self.config['config_file']):result=self.m.restore(saved['id'],True)
        self.assertEqual(self.engine.reading.book(imported['id'])['offset'],2)
        self.assertNotEqual(result['rollback_backup'],saved['id'])
        self.assertEqual(len(self.m.listing()),2)
        self.assertEqual((self.m.backups/saved['id']).stat().st_mode&0o777,0o600)
    def test_restore_rejects_hash_mismatch_and_path_escape_before_writing(self):
        saved=self.m.snapshot();path=self.m.backups/saved['id'];original=Path(self.config['config_file']).read_bytes()
        with zipfile.ZipFile(path) as z:manifest=z.read('manifest.json');files={n:z.read(n) for n in z.namelist() if n!='manifest.json'}
        files['config.json']=b'{"port":1}'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('manifest.json',manifest)
            for name,body in files.items():z.writestr(name,body)
        with self.assertRaisesRegex(ValueError,'校验失败'):self.m.restore(saved['id'],True)
        self.assertEqual(Path(self.config['config_file']).read_bytes(),original)
        with zipfile.ZipFile(path,'w') as z:z.writestr('../escape','x');z.writestr('manifest.json','{}')
        with self.assertRaises(ValueError):self.m.restore(saved['id'],True)
        self.assertFalse((self.m.data.parent/'escape').exists())
    def test_cleanup_preserves_recent_active_backups_books_and_external_links(self):
        old=self.m.data/('a'*32);old.mkdir();(old/'input.wav').write_bytes(b'old')
        active=self.m.data/('b'*32);active.mkdir();(active/'input.wav').write_bytes(b'active')
        recent=self.m.data/('c'*32);recent.mkdir();(recent/'input.wav').write_bytes(b'recent')
        linked=self.m.data/('d'*32);linked.mkdir();(linked/'link').symlink_to(old/'input.wav')
        for folder in (old,active,linked):
            for f in folder.iterdir():
                if not f.is_symlink():os.utime(f,(1,1))
            os.utime(folder,(1,1))
        saved=self.m.snapshot();plan=self.m.cleanup_preview([active.name]);self.assertEqual([x['id'] for x in plan['folders']],[old.name])
        self.assertTrue(old.exists());self.assertEqual(self.m.cleanup_apply(plan['confirmation'],[active.name])['deleted_folders'],1)
        for p in (active,recent,linked,self.m.data/'reading.sqlite3',self.m.backups/saved['id']):self.assertTrue(p.exists())
        with self.assertRaises(ValueError):self.m.cleanup_apply(plan['confirmation'])
    def test_changed_cleanup_plan_does_not_delete_any_candidate(self):
        folders=[]
        for c in ('a','b'):
            p=self.m.data/(c*32);p.mkdir();(p/'input.wav').write_bytes(b'old');os.utime(p/'input.wav',(1,1));os.utime(p,(1,1));folders.append(p)
        plan=self.m.cleanup_preview();(folders[-1]/'input.wav').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'变化'):self.m.cleanup_apply(plan['confirmation'])
        self.assertTrue(all(p.exists() for p in folders))
    def test_runtime_lock_blocks_restore_while_service_owns_it(self):
        with runtime_lock(self.config['config_file']):
            with self.assertRaisesRegex(ValueError,'后台仍在运行'):
                with runtime_lock(self.config['config_file']):pass
    def test_interrupted_restore_recovers_original_and_is_repeatable(self):
        target=Path(self.config['config_file']);before=target.read_bytes()
        journal=self.m.data/'.restore-journal';journal.mkdir();(journal/'config.json').write_bytes(before)
        (journal/'files.json').write_text(json.dumps({'config.json':True}));target.write_text('{"broken":true}')
        self.m.recover();self.assertEqual(target.read_bytes(),before);self.m.recover()

    def test_restore_write_failure_rolls_back_already_replaced_config(self):
        saved=self.m.snapshot();target=Path(self.config['config_file'])
        original=json.loads(target.read_text());original['test_setting']='keep'
        target.write_text(json.dumps(original));before=target.read_bytes();replace=Path.replace;failed=[False]
        def fail_once(source,dest):
            if source.name.startswith('reading.sqlite3.') and source.name.endswith('.restore-tmp') and not failed[0]:
                failed[0]=True;raise OSError('simulated disk failure')
            return replace(source,dest)
        with patch.object(Path,'replace',fail_once):
            with self.assertRaisesRegex(OSError,'disk failure'):self.m.restore(saved['id'],True)
        self.assertEqual(target.read_bytes(),before);self.assertFalse((self.m.data/'.restore-journal').exists())

    def test_stop_prevents_execution_of_previously_queued_commands(self):
        entered=threading.Event();executed=[]
        def execute(task):
            executed.append(task['id']);entered.set();task['cancel'].wait(2)
            if task['cancel'].is_set():raise AssistantError('任务已取消')
            return 'done'
        with patch.object(self.engine,'execute',side_effect=execute),patch.object(self.engine.music,'close'):
            first=self.engine.submit('first');self.assertTrue(entered.wait(1))
            second=self.engine.submit('second');self.engine.stop_all()
            deadline=time.monotonic()+2
            while self.engine.has_pending_work() and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(executed,[first['id']])
        self.assertEqual(self.engine.tasks[second['id']]['state'],'cancelled')
    def test_maintenance_refuses_microphone_lease_and_wake(self):
        self.engine.external_asr='a'*32
        with self.assertRaises(AssistantError):self.engine.maintain('backup')
        self.engine.external_asr=None;self.engine.wake.enabled.set();self.engine.wake.update(enabled=True)
        with self.assertRaises(AssistantError):self.engine.maintain('cleanup_preview')
        self.engine.wake.enabled.clear();self.engine.wake.update(enabled=False)
    def test_stop_cancels_all_pending_tasks_without_waiting_for_music_lock(self):
        self.engine.tasks={c:{'id':c,'state':s,'cancel':threading.Event()} for c,s in [('a','running'),('b','queued'),('c','succeeded')]}
        stopped=MagicMock();self.engine.pcm_stream=stopped;self.engine.external_asr='a'*32
        with patch.object(self.engine.music,'close') as close:
            result=self.engine.stop_all();close.assert_called_once()
        self.assertEqual(result['cancel_requested'],['a','b']);self.assertFalse(self.engine.tasks['c']['cancel'].is_set())
        stopped.close.assert_called_once();self.assertIsNone(self.engine.external_asr)

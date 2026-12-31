import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import MagicMock,patch
from assistant.media import MediaCatalog,probe_tags

class IncrementalMediaTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.folder=Path(self.tmp.name);self.music=self.folder/'Music';self.music.mkdir()
        self.cat=MediaCatalog(self.music,self.folder)
    def tearDown(self):self.tmp.cleanup()
    def file(self,name):
        p=self.music/name;p.write_bytes(b'test audio placeholder');return p
    def tags(self,path,cancel=None):return {'format':{'tags':{'title':Path(path).stem,'artist':'测试作者'},'duration':'12'}}
    def test_incremental_probe_change_remove_alias_and_restart(self):
        first=self.file('first.mp3');second=self.file('second.mp3')
        with patch('assistant.media.probe_tags',side_effect=self.tags) as probe:
            initial=self.cat.scan();self.assertEqual((initial['added'],initial['probed']),(2,2))
            same=self.cat.scan();self.assertEqual((same['unchanged'],same['probed']),(2,0));self.assertEqual(probe.call_count,2)
            ident=self.cat.search('first')[0]['id'];self.cat.alias(ident,'保留别名')
            same=self.cat.scan();self.assertEqual(same['unchanged'],2);self.assertEqual(same['probed'],0)
            first.write_bytes(b'changed test placeholder');second.unlink();self.file('third.mp3')
            changed=self.cat.scan();self.assertEqual((changed['added'],changed['updated'],changed['removed'],changed['probed']),(1,1,1,2))
            self.assertEqual(self.cat.search('保留别名')[0]['id'],ident)
            again=MediaCatalog(self.music,self.folder);same=again.scan();self.assertEqual(same['probed'],0)
            self.assertEqual(again.info()['last_scan']['unchanged'],2)
            forced=again.scan(force=True);self.assertEqual(forced['probed'],2)
    def test_sidecar_edit_and_delete_do_not_accumulate_old_text(self):
        song=self.file('track.mp3');sidecar=song.with_suffix('.lrc');sidecar.write_text('旧的检索文本')
        with patch('assistant.media.probe_tags',return_value={'format':{'tags':{'lyrics':'内嵌检索文本'}}}) as probe:
            self.cat.scan();self.assertEqual(len(self.cat.search('旧的检索文本')),1)
            sidecar.write_text('更新检索文本');self.cat.scan()
            self.assertEqual(self.cat.search('旧的检索文本'),[]);self.assertEqual(len(self.cat.search('更新检索文本')),1)
            sidecar.unlink();self.cat.scan();self.assertEqual(self.cat.search('更新检索文本'),[])
            self.assertEqual(len(self.cat.search('内嵌检索文本')),1);self.assertEqual(probe.call_count,1)
    def test_cancellation_rolls_back_rows_cache_and_last_summary(self):
        old=self.file('old.mp3')
        with patch('assistant.media.probe_tags',side_effect=self.tags):before=self.cat.scan()
        old.unlink();self.file('new.mp3');cancel=threading.Event()
        def stop(path,token):cancel.set();return self.tags(path)
        with patch('assistant.media.probe_tags',side_effect=stop):
            with self.assertRaisesRegex(ValueError,'已取消'):self.cat.scan(cancel=cancel)
        with self.cat.connect() as db:
            self.assertEqual(db.execute('SELECT title FROM tracks').fetchone()[0],'old')
            self.assertEqual(db.execute('SELECT count(*) FROM scan_cache').fetchone()[0],1)
        self.assertEqual(self.cat.info()['last_scan'],before)
    def test_cancelled_empty_scan_and_walk_failure_preserve_previous_index(self):
        old=self.file('old.mp3');self.cat.scan(metadata=False);old.unlink()
        cancel=threading.Event();cancel.set()
        with self.assertRaises(ValueError):self.cat.scan(cancel=cancel)
        def fail_walk(*args,**kwargs):
            kwargs['onerror'](PermissionError('simulated unreadable folder'))
            return iter(())
        with patch('assistant.media.os.walk',side_effect=fail_walk):
            with self.assertRaisesRegex(ValueError,'保留上次索引'):self.cat.scan()
        self.assertEqual(self.cat.info()['count'],1)
        self.assertEqual(self.cat.scan(metadata=False)['removed'],1)
    def test_failed_probe_is_retried_and_preserves_previous_tags(self):
        p=self.file('old.mp3')
        with patch('assistant.media.probe_tags',return_value={'format':{'tags':{'title':'可搜索标题'}}}):self.cat.scan()
        p.write_bytes(b'changed placeholder')
        with patch('assistant.media.probe_tags',side_effect=ValueError('simulated tag error')):
            report=self.cat.scan();self.assertEqual(report['error_count'],1)
        self.assertEqual(len(self.cat.search('可搜索标题')),1)
        with patch('assistant.media.probe_tags',side_effect=self.tags) as probe:self.cat.scan();probe.assert_called_once()
    def test_cancel_reaps_inflight_metadata_process(self):
        process=MagicMock();process.poll.return_value=None;cancel=threading.Event();cancel.set()
        with patch('assistant.media.subprocess.Popen',return_value=process):
            with self.assertRaisesRegex(ValueError,'已取消'):probe_tags('unused.mp3',cancel)
        process.terminate.assert_called_once();process.wait.assert_called_once_with(1)

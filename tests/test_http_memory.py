"""Exercise real HTTP parsing, routing and response serialization without binding ports."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from assistant.config import load
from assistant.core import Engine
from assistant.server import Handler


class Connection:
    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = bytearray()
    def makefile(self, *args):
        return self.input
    def sendall(self, data):
        self.output.extend(data)


class MemoryHTTPTests(unittest.TestCase):
    def test_reader_audio_owner_is_checked_and_stale_end_is_ignored(self):
        headers={'X-Assistant-Token':'test-token'};a,b='a'*32,'b'*32
        status,_=self.request('/api/reader/session','POST',{'active':True,'token':a});self.assertEqual(status,401)
        status,_=self.request('/api/reader/session','POST',{'active':True,'token':a},headers);self.assertEqual(status,200)
        status,_=self.request('/api/command','POST',{'text':'new command','mode':'text'},headers);self.assertEqual(status,400)
        status,_=self.request('/api/reader/session','POST',{'active':True,'token':b},headers);self.assertEqual(status,400)
        self.request('/api/reader/session','POST',{'active':False,'token':a},headers)
        status,_=self.request('/api/reader/session','POST',{'active':True,'token':b},headers);self.assertEqual(status,200)
        self.request('/api/reader/session','POST',{'active':False,'token':a},headers);self.assertEqual(self.engine.reader_token,b)
        status,_=self.request('/api/reader/session','POST',{'active':True,'token':a},headers);self.assertEqual(status,400)
        _,body=self.request('/api/status');self.assertTrue(json.loads(body)['reader_session_supported']);self.assertNotIn(b'"reader_token"',body)
        status,_=self.request('/api/reader/session','POST',{'active':True,'token':'c'*32,'renew':True},headers);self.assertEqual(status,400)
    def test_reader_export_auth_bytes_digest_and_no_execution(self):
        import hashlib
        from unittest.mock import patch
        path=Path(self.temp.name)/'export.txt';text='导出正文😀。\n保持已有文字。';path.write_text(text);book=self.engine.reading.import_file(path,'export.txt');ident=book['id'];url='/api/reader/export?id='+ident
        status,_=self.request(url);self.assertEqual(status,401)
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,body=self.request(url,headers={'X-Assistant-Token':'test-token'});self.assertEqual(status,200);self.assertEqual(body,text.encode('utf-8'))
            conn=Connection(('GET '+url+' HTTP/1.1\r\nHost: '+self.server.expected_host+'\r\nX-Assistant-Token: test-token\r\n\r\n').encode());Handler(conn,('127.0.0.1',1234),self.server);head=bytes(conn.output).split(b'\r\n\r\n',1)[0]
            self.assertIn(('X-Text-SHA256: '+hashlib.sha256(body).hexdigest()).encode(),head)
            status,_=self.request('/api/reader/export?id=invalid',headers={'X-Assistant-Token':'test-token'});self.assertEqual(status,400)
            submit.assert_not_called();speak.assert_not_called()
        self.assertFalse(list(Path(self.engine.config['data_dir']).glob('*.reader-export')))
    def test_find_in_book_is_read_only_and_validates_cursor(self):
        from unittest.mock import patch
        path=Path(self.temp.name)/'find.txt';path.write_text('word WORD word');book=self.engine.reading.import_file(path,'find.txt');ident=book['id']
        before=self.engine.reading.book(ident)
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,body=self.request('/api/reader/find?id='+ident+'&q=word&limit=2');self.assertEqual(status,200);result=json.loads(body);self.assertTrue(result['has_more']);self.assertEqual(len(result['items']),2)
            status,body=self.request('/api/reader/find?id='+ident+'&q=word&after_position=0&after_offset=5');self.assertEqual(status,200);self.assertEqual(len(json.loads(body)['items']),1)
            for query in ('q=','q=word&limit=51','q=word&after_position=no','q=word&after_position=-2'):
                status,_=self.request('/api/reader/find?id='+ident+'&'+query);self.assertEqual(status,400)
            self.assertEqual(self.engine.reading.book(ident),before);submit.assert_not_called();speak.assert_not_called()
    def test_reader_body_search_preview_and_invalid_scope(self):
        from urllib.parse import quote
        from unittest.mock import patch
        path=Path(self.temp.name)/'body.txt';path.write_text('只在正文出现的检索片段。');book=self.engine.reading.import_file(path,'notes.txt')
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,body=self.request('/api/reader/books?scope=all&q='+quote('检索片段'));self.assertEqual(status,200)
            result=json.loads(body);self.assertTrue(result['content_search_supported']);self.assertEqual(result['total'],1);self.assertIn('检索片段',result['books'][0]['search_preview']);self.assertEqual(result['books'][0]['search_position'],0);self.assertEqual(result['books'][0]['search_offset'],len('只在正文出现的'.encode('utf-16-le'))//2)
            status,_=self.request('/api/reader/books?scope=invalid');self.assertEqual(status,400)
            submit.assert_not_called();speak.assert_not_called()
    def test_reader_archive_auth_filter_and_no_execution(self):
        from unittest.mock import patch
        path=Path(self.temp.name)/'archive.txt';path.write_text('归档的正文。');book=self.engine.reading.import_file(path,'archive.txt');headers={'X-Assistant-Token':'test-token'}
        data={'id':book['id'],'archived':True,'expected_archived':False}
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,_=self.request('/api/reader/archive','POST',data);self.assertEqual(status,401)
            status,_=self.request('/api/reader/archive','POST',data,headers);self.assertEqual(status,200)
            _,body=self.request('/api/reader/books');self.assertEqual(json.loads(body)['total'],0)
            _,body=self.request('/api/reader/books?archived=1');self.assertEqual(json.loads(body)['total'],1)
            status,_=self.request('/api/reader/books?archived=maybe');self.assertEqual(status,400)
            status,_=self.request('/api/reader/archive','POST',{**data,'archived':'true'},headers);self.assertEqual(status,400)
            self.engine.maintenance_busy=True
            try:
                status,_=self.request('/api/reader/archive','POST',{**data,'archived':False},headers);self.assertEqual(status,400)
            finally:self.engine.maintenance_busy=False
            status,_=self.request('/api/reader/archive','POST',{**data,'archived':False,'expected_archived':True},headers);self.assertEqual(status,200)
            submit.assert_not_called();speak.assert_not_called()
    def test_reader_rename_requires_auth_and_keeps_progress(self):
        from unittest.mock import patch
        path=Path(self.temp.name)/'rename.txt';path.write_text('不会执行的正文。')
        book=self.engine.reading.import_file(path,'old.txt');ident=book['id'];headers={'X-Assistant-Token':'test-token'}
        self.engine.reading.progress(ident,0,2,'normal');before=self.engine.reading.book(ident)
        data={'id':ident,'title':'新标题','expected_title':'old.txt'}
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,_=self.request('/api/reader/rename','POST',data);self.assertEqual(status,401)
            status,body=self.request('/api/reader/rename','POST',data,headers);self.assertEqual(status,200);self.assertEqual(json.loads(body),dict(before,title='新标题'))
            status,_=self.request('/api/reader/rename','POST',data,headers);self.assertEqual(status,400)
            self.engine.maintenance_busy=True
            try:
                status,_=self.request('/api/reader/rename','POST',{'id':ident,'title':'维护中'},headers);self.assertEqual(status,400)
            finally:self.engine.maintenance_busy=False
            submit.assert_not_called();speak.assert_not_called()
    def test_reader_catalog_query_validation_and_no_command_execution(self):
        from urllib.parse import quote
        from unittest.mock import patch
        path=Path(self.temp.name)/'search.txt';path.write_text('标题搜索的正文。')
        book=self.engine.reading.import_file(path,'100%_笔记.txt')
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,body=self.request('/api/reader/books?q='+quote('%_')+'&start=0&limit=1');self.assertEqual(status,200)
            report=json.loads(body);self.assertTrue(report['catalog_supported']);self.assertEqual(report['total'],1);self.assertEqual(report['books'][0]['id'],book['id'])
            for query in ('limit=101','start=-1','start=bad','q='+('x'*81)):
                status,_=self.request('/api/reader/books?'+query);self.assertEqual(status,400)
            submit.assert_not_called();speak.assert_not_called()
    def test_text_to_reader_keeps_saved_progress_and_never_executes_text(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token','Content-Type':'application/octet-stream'}
        text='第一章 我的笔记\n修改后的兰州😀。请播放音乐只是正文。\n第二章 继续\n保存文字。'
        payload=text.encode('utf-8')
        with patch.object(self.engine,'submit') as submit,patch.object(self.engine,'speak') as speak:
            status,_=self.request('/api/reader/import?name=notes.txt','POST',payload,{'Content-Type':'application/octet-stream'});self.assertEqual(status,401)
            status,body=self.request('/api/reader/import?name=notes.txt','POST',payload,headers);self.assertEqual(status,201);book=json.loads(body);ident=book['id']
            page=self.engine.reading.page(ident,0,20);self.assertEqual(''.join(item['text'] for item in page['parts']),text)
            self.engine.reading.progress(ident,0,2,'normal')
            status,again=self.request('/api/reader/import?name=another-title.txt','POST',payload,headers);self.assertEqual(status,201);again=json.loads(again)
            self.assertEqual(again['id'],ident);self.assertEqual(again['offset'],2);self.assertEqual(again['title'],'notes.txt')
            with patch.object(self.engine.reading,'books',return_value=[]):
                status,reply=self.request('/api/reader/book?id='+ident);self.assertEqual(status,200);self.assertEqual(json.loads(reply)['id'],ident)
            status,_=self.request('/api/reader/book?id=../bad');self.assertEqual(status,400)
            submit.assert_not_called();speak.assert_not_called()
    def test_imported_image_upload_marks_origin_without_saving_source_path(self):
        import base64
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        data={'action':'ocr','image_origin':'file_import','image':base64.b64encode(b'\xff\xd8\xffimport').decode()}
        with patch.object(self.engine,'submit',return_value={'id':'b'*32}) as submit:
            status,_=self.request('/api/camera/upload','POST',data,headers);self.assertEqual(status,202)
            options=submit.call_args.kwargs['options'];self.assertEqual(options['image_origin'],'file_import');self.assertNotIn('edited_from',options)
            submit.reset_mock()
            status,_=self.request('/api/camera/action','POST',data,headers);self.assertEqual(status,400)
            status,_=self.request('/api/camera/upload','POST',{**data,'image_origin':'content://private/path'},headers);self.assertEqual(status,400)
            submit.assert_not_called()
    def test_edited_photo_upload_preserves_source_and_validates_parent(self):
        import base64
        from unittest.mock import patch
        source='a'*32;folder=Path(self.engine.config['data_dir'])/source;folder.mkdir()
        original=folder/'capture.jpg';original.write_bytes(b'original preserved')
        headers={'X-Assistant-Token':'test-token'}
        data={'action':'ocr','edited_from':source,'image':base64.b64encode(b'\xff\xd8\xffnew image').decode()}
        with patch.object(self.engine,'submit',return_value={'id':'b'*32}) as submit:
            status,_=self.request('/api/camera/upload','POST',data,headers)
            self.assertEqual(status,202);self.assertEqual(submit.call_args.kwargs['options']['edited_from'],source)
            self.assertEqual(original.read_bytes(),b'original preserved');submit.reset_mock()
            for parent in ('../escape','c'*32):
                status,_=self.request('/api/camera/upload','POST',{**data,'edited_from':parent},headers)
                self.assertEqual(status,400)
            status,_=self.request('/api/camera/action','POST',data,headers);self.assertEqual(status,400)
            submit.assert_not_called()
    def test_diagnostics_requires_token_and_does_not_return_private_task_fields(self):
        import threading
        private='PRIVATE-DIAGNOSTIC-CONTENT'
        self.engine.tasks['private-id']={'id':'private-id','state':'failed','text':private,'error':private,'result':private,'cancel':threading.Event()}
        status,_=self.request('/api/diagnostics');self.assertEqual(status,401)
        status,body=self.request('/api/diagnostics',headers={'X-Assistant-Token':'test-token'})
        self.assertEqual(status,200);self.assertNotIn(private.encode(),body)
        self.assertNotIn(b'private-id',body);self.assertNotIn(b'config_file',body)
        report=json.loads(body);self.assertTrue(report['backend_available']);self.assertIn('uptime_s',report['runtime'])
    def test_reader_navigation_and_bookmarks_do_not_submit_commands(self):
        from unittest.mock import patch
        path=Path(self.temp.name)/'chapters.txt';path.write_text('第一章 开始\n正文😀。\n第二章 继续\n更多正文。')
        book=self.engine.reading.import_file(path,'chapters.txt');ident=book['id'];headers={'X-Assistant-Token':'test-token'}
        status,body=self.request('/api/reader/navigation?id='+ident);self.assertEqual(status,200);self.assertGreaterEqual(json.loads(body)['total'],2)
        data={'book':ident,'position':0,'offset':0,'label':'播放只是书签名称'}
        status,_=self.request('/api/reader/bookmark','POST',data);self.assertEqual(status,401)
        with patch.object(self.engine,'submit') as submit:
            status,body=self.request('/api/reader/bookmark','POST',data,headers);self.assertEqual(status,200);mark=json.loads(body)
            status,body=self.request('/api/reader/bookmarks?id='+ident);self.assertEqual(status,200);self.assertEqual(json.loads(body)['total'],1)
            status,_=self.request('/api/reader/bookmark','POST',{'book':ident,'action':'rename','id':mark['id'],'label':'新名称'},headers);self.assertEqual(status,200)
            status,_=self.request('/api/reader/bookmark','POST',{'book':ident,'action':'delete','id':mark['id']},headers);self.assertEqual(status,200)
            submit.assert_not_called()
    def test_backup_export_import_auth_integrity_and_non_destructive_import(self):
        import hashlib
        backup=self.engine.maintain('backup');path='/api/maintenance/export?id='+backup['id']
        status,_=self.request(path);self.assertEqual(status,401)
        headers={'X-Assistant-Token':'test-token'}
        status,body=self.request(path,headers=headers);self.assertEqual(status,200)
        self.assertEqual(body,self.engine.maintenance.archive_path(backup['id']).read_bytes())
        conn=Connection(('GET '+path+' HTTP/1.1\r\nHost: '+self.server.expected_host+'\r\nX-Assistant-Token: test-token\r\n\r\n').encode())
        Handler(conn,('127.0.0.1',1234),self.server)
        head=bytes(conn.output).split(b'\r\n\r\n',1)[0]
        self.assertIn(('X-Backup-SHA256: '+hashlib.sha256(body).hexdigest()).encode(),head)
        upload={'X-Assistant-Token':'test-token','Content-Type':'application/zip'}
        status,reply=self.request('/api/maintenance/import','POST',body,upload)
        self.assertEqual(status,201);result=json.loads(reply);self.assertFalse(result['restored'])
        self.assertNotEqual(result['id'],backup['id'])
        status,_=self.request('/api/maintenance/import','POST',body,{'Content-Type':'application/zip'});self.assertEqual(status,401)
        status,_=self.request('/api/maintenance/import','POST',b'bad zip',upload);self.assertEqual(status,400)
        status,_=self.request('/api/maintenance/import','POST',body,{**upload,'Content-Length':str(len(body)+1)});self.assertEqual(status,400)
        status,_=self.request('/api/maintenance/import','POST',b'x',{**upload,'Content-Length':str(300*1024*1024)});self.assertEqual(status,400)
        self.assertEqual(len(self.engine.maintenance.listing()),2)
    def test_music_scan_force_requires_boolean_and_only_queues_a_task(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        with patch.object(self.engine,'submit',return_value={'id':'a'*32}) as submit:
            status,_=self.request('/api/music/scan','POST',{'force':'yes'},headers)
            self.assertEqual(status,400);submit.assert_not_called()
            status,_=self.request('/api/music/scan','POST',{'force':True},headers)
            self.assertEqual(status,202);submit.assert_called_once_with('更新音乐库',options={'music_force_scan':True})
    def test_stop_and_maintenance_require_auth_and_restore_has_no_live_apply(self):
        from unittest.mock import patch
        for path in ('/api/stop','/api/maintenance'):
            status,_=self.request(path,'POST',{'action':'backup'})
            self.assertEqual(status,401)
        with patch.object(self.engine,'stop_all',return_value={'cancel_requested':[]}) as stop:
            status,_=self.request('/api/stop','POST',{}, {'X-Assistant-Token':'test-token'})
            self.assertEqual(status,200);stop.assert_called_once()
        status,_=self.request('/api/maintenance','POST',{'action':'restore_apply'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)
        status,body=self.request('/api/maintenance','POST',{'action':'backup'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,200);self.assertIn('id',json.loads(body))
    def test_pcm_upload_auth_format_and_lease_are_separate_from_json_commands(self):
        from unittest.mock import patch
        from test_pcm_capture import wav_bytes
        data=wav_bytes();headers={'Content-Type':'audio/wav','X-Voice-Lease':'a'*32}
        status,_=self.request('/api/voice/pcm','POST',data,headers);self.assertEqual(status,401)
        headers['X-Assistant-Token']='test-token'
        with patch.object(self.engine,'submit_pcm',return_value={'id':'b'*32}) as submit:
            status,_=self.request('/api/voice/pcm','POST',data,headers);self.assertEqual(status,202)
            submit.assert_called_once_with('a'*32,data,{})
            submit.reset_mock();headers['Content-Type']='application/json'
            status,_=self.request('/api/voice/pcm','POST',data,headers);self.assertEqual(status,400);submit.assert_not_called()
        status,_=self.request('/api/command','POST',{'mode':'voice_pcm','text':'拍照'},{'X-Assistant-Token':'test-token'});self.assertEqual(status,400)
    def test_stream_chunk_auth_limits_and_sequence(self):
        from unittest.mock import patch
        headers={'Content-Type':'application/octet-stream','X-Voice-Lease':'a'*32,'X-PCM-Sequence':'0'}
        status,_=self.request('/api/voice/stream','POST',b'\0'*6400,headers);self.assertEqual(status,401)
        headers['X-Assistant-Token']='test-token'
        with patch.object(self.engine,'append_pcm',return_value={'sequence':0}) as append:
            status,_=self.request('/api/voice/stream','POST',b'\0'*6400,headers);self.assertEqual(status,200)
            append.assert_called_once_with('a'*32,0,b'\0'*6400);append.reset_mock()
            for body in (b'\0'*16002,b'\0'*3):
                status,_=self.request('/api/voice/stream','POST',body,headers);self.assertEqual(status,400)
            append.assert_not_called()
    def test_stream_reply_is_explicit_validated_and_preserved_after_confirmation(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        with patch.object(self.engine,'submit',return_value={'id':'a'*32}) as submit:
            status,_=self.request('/api/command','POST',{'mode':'text','text':'你好','stream_response':True},headers)
            self.assertEqual(status,202);submit.assert_called_once_with('你好','text',options={'stream_response':True});submit.reset_mock()
            status,_=self.request('/api/command','POST',{'mode':'text','text':'你好','stream_response':'true'},headers)
            self.assertEqual(status,400);submit.assert_not_called()
        with patch.object(self.engine,'confirm_voice',return_value={'id':'b'*32}) as confirm:
            status,_=self.request('/api/voice/confirm','POST',{'source':'a'*32,'text':'你好','stream_response':True},headers)
            self.assertEqual(status,202);confirm.assert_called_once_with('a'*32,'你好',stream_response=True)
    def test_reply_style_is_validated_for_text_and_confirmation(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        with patch.object(self.engine,'submit',return_value={'id':'a'*32}) as submit:
            status,_=self.request('/api/command','POST',{'text':'介绍红楼梦','stream_response':True,'reply_style':'brief'},headers)
            self.assertEqual(status,202);submit.assert_called_once_with('介绍红楼梦','text',options={'stream_response':True,'reply_style':'brief'});submit.reset_mock()
            for payload in ({'text':'你好','reply_style':'brief'},{'text':'你好','stream_response':True,'reply_style':'unknown'}):
                status,_=self.request('/api/command','POST',payload,headers);self.assertEqual(status,400)
            submit.assert_not_called()
        with patch.object(self.engine,'confirm_voice',return_value={'id':'b'*32}) as confirm:
            status,_=self.request('/api/voice/confirm','POST',{'source':'a'*32,'text':'介绍红楼梦','stream_response':True,'reply_style':'detailed'},headers)
            self.assertEqual(status,202);confirm.assert_called_once_with('a'*32,'介绍红楼梦',stream_response=True,reply_style='detailed')
    def test_expand_api_is_authenticated_and_requires_valid_source(self):
        from unittest.mock import patch
        status,_=self.request('/api/reply/expand','POST',{'source':'a'*32});self.assertEqual(status,401)
        with patch.object(self.engine,'expand_reply',return_value={'id':'b'*32}) as expand:
            status,_=self.request('/api/reply/expand','POST',{'source':'a'*32},{'X-Assistant-Token':'test-token'});self.assertEqual(status,202)
            expand.assert_called_once_with('a'*32);expand.reset_mock()
            status,_=self.request('/api/reply/expand','POST',{'source':'invalid'},{'X-Assistant-Token':'test-token'});self.assertEqual(status,400);expand.assert_not_called()
    def test_expansion_focus_is_optional_validated_and_passed_explicitly(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        with patch.object(self.engine,'expand_reply',return_value={'id':'b'*32}) as expand:
            status,_=self.request('/api/reply/expand','POST',{'source':'a'*32,'focus':' 人物关系 '},headers)
            self.assertEqual(status,202);expand.assert_called_once_with('a'*32,focus='人物关系');expand.reset_mock()
            for focus in (None,'',{},'!','x'*31):
                status,_=self.request('/api/reply/expand','POST',{'source':'a'*32,'focus':focus},headers);self.assertEqual(status,400)
            expand.assert_not_called()
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        config = load(Path(self.temp.name) / 'config.json')
        config['speak'] = False
        self.engine = Engine(config)
        self.server = SimpleNamespace(engine=self.engine, expected_host='127.0.0.1:8765', token='test-token', instance_id='first-server')
    def tearDown(self):
        self.engine.close(); self.temp.cleanup()
    def request(self, path, method='GET', data=None, headers=None):
        headers = dict(headers or {})
        headers.setdefault('Host', self.server.expected_host)
        body = data if isinstance(data,bytes) else (json.dumps(data).encode() if data is not None else b'')
        if body:
            headers.setdefault('Content-Type', 'application/json')
            headers.setdefault('Content-Length', str(len(body)))
        wire = (method + ' ' + path + ' HTTP/1.0\r\n' + ''.join(k + ': ' + v + '\r\n' for k,v in headers.items()) + '\r\n').encode() + body
        conn = Connection(wire)
        Handler(conn, ('127.0.0.1', 1234), self.server)
        head, response = bytes(conn.output).split(b'\r\n\r\n', 1)
        return int(head.split()[1]), response
    def test_assets_and_health(self):
        status, body = self.request('/')
        self.assertEqual(status, 200); self.assertIn('小荣'.encode(), body)
        status, body = self.request('/api/health')
        self.assertEqual(json.loads(body)['service'], 'phone-assistant')
        self.assertEqual(json.loads(body)['instance_id'],'first-server')
        self.server.instance_id='replacement-server'
        _,body=self.request('/api/health')
        self.assertEqual(json.loads(body)['instance_id'],'replacement-server')
    def test_voice_review_api_validates_and_passes_explicit_opt_in(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        with patch.object(self.engine,'submit',return_value={'id':'a'*32}) as submit:
            status,_=self.request('/api/command','POST',{'mode':'voice','review_transcript':True},headers)
            self.assertEqual(status,202)
            submit.assert_called_once_with('','voice',options={'review_transcript':True})
            submit.reset_mock()
            for data in ({'mode':'voice','review_transcript':'true'},{'mode':'text','text':'拍照','review_transcript':True}):
                status,_=self.request('/api/command','POST',data,headers);self.assertEqual(status,400)
            submit.assert_not_called()
        status,_=self.request('/api/voice/confirm','POST',{'source':'a'*32,'text':'拍照'})
        self.assertEqual(status,401)
        with patch.object(self.engine,'confirm_voice',return_value={'id':'b'*32}) as confirm:
            status,_=self.request('/api/voice/confirm','POST',{'source':'a'*32,'text':'兰州'},headers)
            self.assertEqual(status,202);confirm.assert_called_once_with('a'*32,'兰州')
    def test_vosk_preview_cannot_bypass_review_or_use_unconfigured_resources(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        with patch.object(self.engine,'submit',return_value={'id':'a'*32}) as submit:
            for payload in ({'mode':'voice','asr_engine':'vosk'},{'mode':'voice_music','asr_engine':'vosk','review_transcript':True},{'mode':'voice','asr_engine':'vosk','review_transcript':True}):
                status,_=self.request('/api/command','POST',payload,headers);self.assertEqual(status,400)
            submit.assert_not_called()
            with patch.object(self.engine,'vosk_preview_ready',return_value=True):
                status,_=self.request('/api/command','POST',{'mode':'voice','asr_engine':'vosk','review_transcript':True},headers)
                self.assertEqual(status,202)
                submit.assert_called_once_with('','voice',options={'review_transcript':True,'asr_engine':'vosk'})
    def test_auth_origin_host(self):
        for headers, code in [({},401), ({'Origin':'https://evil.example'},403), ({'Host':'evil.example'},403)]:
            status, _ = self.request('/api/command','POST',{'text':'拍照'},headers)
            self.assertEqual(status,code)
    def test_command_and_unknown_task(self):
        status, body = self.request('/api/command','POST',{'text':'清空对话'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,202); self.assertNotIn('cancel',json.loads(body))
        status, _ = self.request('/api/tasks/missing'); self.assertEqual(status,404)
    def test_traversal_and_invalid_json_shape(self):
        status, _ = self.request('/api/files/../capture.jpg'); self.assertEqual(status,404)
        status, _ = self.request('/api/command','POST',[],{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)

    def test_media_search_filters_and_selection_validation(self):
        root=Path(self.temp.name)/'songs';root.mkdir()
        (root/'绿袖子.mp3').write_bytes(b'audio')
        (root/'绿袖子另一个版本.mp3').write_bytes(b'other audio')
        self.engine.music.catalog.root=root.resolve()
        self.engine.music.root=root.resolve()
        status, body=self.request('/api/music/search','POST',{'query':'綠袖子','filters':{'format':'mp3'}},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,202)
        import time
        task_id=json.loads(body)['id']; end=time.monotonic()+2
        while self.engine.tasks[task_id]['state'] not in ('succeeded','failed') and time.monotonic()<end:time.sleep(.02)
        task=self.engine.tasks[task_id]
        self.assertEqual(task['state'],'succeeded',task.get('error'))
        self.assertEqual(len(task['music_candidates']),2)
        self.assertIsNone(self.engine.music.process)
        status,_=self.request('/api/music/select','POST',{'source':task_id,'choice':'-1'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)

    def test_wake_toggle_validates_input_and_uses_authenticated_control(self):
        from unittest.mock import patch
        with patch.object(self.engine.wake,'set_enabled',return_value={'enabled':True}) as enable:
            status,body=self.request('/api/wake','POST',{'enabled':True},{'X-Assistant-Token':'test-token'})
            self.assertEqual(status,200);self.assertTrue(json.loads(body)['enabled']);enable.assert_called_once_with(True)
        status,_=self.request('/api/wake','POST',{'enabled':'yes'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,400)

    def test_image_requests_validate_source_and_options_before_enqueuing(self):
        headers={'X-Assistant-Token':'test-token'}
        status,_=self.request('/api/camera/action','POST',{'action':'ocr','source_image':'../../private'},headers)
        self.assertEqual(status,400)
        status,_=self.request('/api/camera/action','POST',{'action':'photo','rotation':45},headers)
        self.assertEqual(status,400)
        status,_=self.request('/api/translate','POST',{'text':'','target_language':'en'},headers)
        self.assertEqual(status,400)
        status,_=self.request('/api/command','POST',{'text':'x','mode':'camera'},headers)
        self.assertEqual(status,400)

    def test_capabilities_inspection_does_not_take_photos(self):
        from unittest.mock import patch
        info={'camera_command':True,'ocr':{'ready':False,'missing':['chi_sim']}}
        with patch('assistant.server.capabilities',return_value=info),patch.object(self.engine,'capture') as capture:
            status,body=self.request('/api/capabilities')
            self.assertEqual(status,200);self.assertEqual(json.loads(body)['ocr']['missing'],['chi_sim'])
            capture.assert_not_called()

    def test_photo_upload_auth_encoding_limits_and_queued_bytes(self):
        from unittest.mock import patch
        import base64
        headers={'X-Assistant-Token':'test-token'}
        for data in ({'image':'bad!'}, {'image':base64.b64encode(b'not jpeg').decode()}, {'image':'','rotation':45}):
            status,_=self.request('/api/camera/upload','POST',data,headers)
            self.assertEqual(status,400)
        status,_=self.request('/api/camera/upload','POST',{'image':'x'})
        self.assertEqual(status,401)
        image=b'\xff\xd8\xffsample'
        with patch.object(self.engine,'submit',return_value={'id':'example'}) as submit:
            status,_=self.request('/api/camera/upload','POST',{'action':'ocr','image':base64.b64encode(image).decode()},headers)
            self.assertEqual(status,202)
            self.assertEqual(submit.call_args.kwargs['image_bytes'],image)
            self.assertEqual(submit.call_args.kwargs['options']['action'],'ocr')
        status,_=self.request('/api/camera/upload','POST',{'image':'x'*(8*1024*1024)},headers)
        self.assertEqual(status,400)

    def test_language_menu_and_all_translation_endpoints_share_allowlist(self):
        import base64
        from unittest.mock import patch
        from assistant.core import TRANSLATION_LANGUAGES
        headers={'X-Assistant-Token':'test-token'}
        status,html=self.request('/')
        self.assertEqual(status,200)
        for code in TRANSLATION_LANGUAGES:
            with self.subTest(language=code),patch.object(self.engine,'submit',return_value={'id':'sample'}) as submit:
                self.assertIn(('value="'+code+'"').encode(),html)
                for path,data in [('/api/translate',{'text':'欢迎'}),('/api/camera/action',{'action':'translate'}),('/api/camera/upload',{'action':'translate','image':base64.b64encode(b'\xff\xd8\xffsample').decode()})]:
                    status,_=self.request(path,'POST',dict(data,target_language=code),headers)
                    self.assertEqual(status,202)
                    self.assertEqual(submit.call_args.kwargs['options']['target_language'],code)
        status,_=self.request('/api/translate','POST',{'text':'欢迎','target_language':'xx'},headers)
        self.assertEqual(status,400)

    def test_document_upload_readback_auth_and_progress(self):
        from urllib.parse import quote
        headers={'X-Assistant-Token':'test-token','Content-Type':'application/octet-stream'}
        raw='第一章。\n这里是原文😀。'.encode()
        status,_=self.request('/api/reader/import?name=book.txt','POST',raw,{'Content-Type':'application/octet-stream'})
        self.assertEqual(status,401)
        status,body=self.request('/api/reader/import?name='+quote('我的书.txt'),'POST',raw,headers)
        self.assertEqual(status,201,body);book=json.loads(body)
        status,body=self.request('/api/reader/text?id='+book['id'])
        self.assertEqual(status,200);self.assertEqual(''.join(p['text'] for p in json.loads(body)['parts']),raw.decode())
        status,_=self.request('/api/reader/progress','POST',{'id':book['id'],'position':0,'offset':3,'style':'story'},{'X-Assistant-Token':'test-token'})
        self.assertEqual(status,200)
        status,body=self.request('/api/reader/books');self.assertEqual(json.loads(body)['books'][0]['offset'],3)
        status,_=self.request('/api/reader/text?id='+book['id']+'&start=-1');self.assertEqual(status,400)
        status,_=self.request('/api/reader/import?name=bad.exe','POST',raw,headers);self.assertEqual(status,400)
        self.assertFalse(list(Path(self.engine.config['data_dir']).glob('*.reading-upload')))

    def test_reading_session_temporarily_holds_wake_without_changing_configuration(self):
        import time
        headers={'X-Assistant-Token':'test-token'}
        before=self.engine.config.get('wake_enabled')
        status,_=self.request('/api/reader/session','POST',{'active':True},headers)
        self.assertEqual(status,200);self.assertGreater(self.engine.reader_until,time.monotonic())
        self.assertEqual(self.engine.config.get('wake_enabled'),before)
        self.engine.current='another-task'
        status,_=self.request('/api/reader/session','POST',{'active':True},headers);self.assertEqual(status,400)
        status,_=self.request('/api/reader/session','POST',{'active':False},headers)
        self.assertEqual(status,200);self.assertEqual(self.engine.reader_until,0)
        self.engine.current=None

    def test_foreign_source_is_preserved_for_text_and_photo_translation(self):
        from unittest.mock import patch
        headers={'X-Assistant-Token':'test-token'}
        for path,data in [('/api/translate',{'text':'Где вокзал?'}),('/api/camera/action',{'action':'translate'})]:
            with patch.object(self.engine,'submit',return_value={'id':'sample'}) as submit:
                status,_=self.request(path,'POST',dict(data,source_language='ru',target_language='zh'),headers)
                self.assertEqual(status,202)
                self.assertEqual(submit.call_args.kwargs['options']['source_language'],'ru')
                self.assertEqual(submit.call_args.kwargs['options']['target_language'],'zh')
            status,_=self.request(path,'POST',dict(data,source_language='invalid'),headers)
            self.assertEqual(status,400)

    def test_docx_upload_is_accepted_and_bookmark_is_saved(self):
        import zipfile
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w') as bundle:
            bundle.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Word文档内容</w:t></w:r></w:p></w:body></w:document>')
        status,body=self.request('/api/reader/import?name=word.docx','POST',raw.getvalue(),{'X-Assistant-Token':'test-token','Content-Type':'application/octet-stream'})
        self.assertEqual(status,201,body);self.assertEqual(json.loads(body)['format'],'docx')

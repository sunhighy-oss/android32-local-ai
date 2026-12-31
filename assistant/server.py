import argparse
import base64
import binascii
import hmac
import hashlib
import json
import logging
import os
import re
import secrets
import signal
import threading
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .config import load
from .core import AssistantError, Engine, run, TRANSLATION_LANGUAGES
from .imaging import capabilities
from .reading import MAX_FILE
from .pcm import MAX_PCM_UPLOAD
from .reply_focus import checked_focus
from .maintenance import Maintenance,runtime_lock,MAX_TRANSFER

WEB = Path(__file__).resolve().parent.parent / 'web'


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, engine):
        self.engine = engine
        self.token = secrets.token_urlsafe(32)
        self.instance_id = secrets.token_hex(16)
        self.expected_host = '127.0.0.1:' + str(address[1])
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def send_reader_text(self,ident):
        with tempfile.NamedTemporaryFile(dir=self.server.engine.config['data_dir'],suffix='.reader-export') as snapshot:
            info=self.server.engine.reading.export_text(ident,snapshot);snapshot.flush();snapshot.seek(0)
            self.send_response(200);self.send_header('Content-Type','text/plain; charset=utf-8');self.send_header('Content-Length',str(info['bytes']))
            self.send_header('Content-Disposition','attachment; filename="reading.txt"');self.send_header('X-Text-SHA256',info['sha256']);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            for block in iter(lambda:snapshot.read(65536),b''):self.wfile.write(block)

    def send_backup(self,ident):
        source=self.server.engine.maintenance.archive_path(ident)
        with source.open('rb') as stream:
            digest=hashlib.sha256();total=0
            for block in iter(lambda:stream.read(65536),b''):
                total+=len(block)
                if total>MAX_TRANSFER:raise ValueError('备份文件过大')
                digest.update(block)
            if os.fstat(stream.fileno()).st_size!=total:raise ValueError('备份发生变化，请重试')
            stream.seek(0)
            self.send_response(200)
            self.send_header('Content-Type','application/zip')
            self.send_header('Content-Length',str(total))
            self.send_header('Content-Disposition','attachment; filename="'+ident+'"')
            self.send_header('X-Backup-SHA256',digest.hexdigest())
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.end_headers()
            for block in iter(lambda:stream.read(65536),b''):self.wfile.write(block)

    def log_message(self, fmt, *args):
        logging.info('%s %s', self.address_string(), fmt % args)

    def send(self, code, data, content_type='application/json; charset=utf-8'):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob: mediastream:; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def guard(self, write=False):
        if self.headers.get('Host') != self.server.expected_host:
            self.send(403, {'error': 'Host 不允许'})
            return False
        origin = self.headers.get('Origin')
        if origin and origin != 'http://' + self.server.expected_host:
            self.send(403, {'error': 'Origin 不允许'})
            return False
        if write and not hmac.compare_digest(self.headers.get('X-Assistant-Token', ''), self.server.token):
            self.send(401, {'error': '授权已失效，请刷新页面'})
            return False
        return True

    def do_GET(self):
        if not self.guard():
            return
        url = urlparse(self.path)
        engine = self.server.engine
        try:
            if url.path == '/api/health':
                self.send(200, {'ready': True, 'service': 'phone-assistant', 'version': '0.1.0', 'instance_id': self.server.instance_id})
            elif url.path == '/api/bootstrap':
                self.send(200, {'token': self.server.token})
            elif url.path == '/api/maintenance/export':
                if not self.guard(write=True):return
                self.send_backup(parse_qs(url.query).get('id',[''])[0])
            elif url.path == '/api/diagnostics':
                if not self.guard(write=True):return
                self.send(200,engine.diagnostics())
            elif url.path == '/api/capabilities':
                self.send(200,capabilities(engine.config,run))
            elif url.path == '/api/reader/books':
                params=parse_qs(url.query)
                flag=params.get('archived',['0'])[0]
                if flag not in ('0','1'):raise ValueError('归档筛选无效')
                self.send(200,engine.reading.catalog(params.get('q',[''])[0],int(params.get('start',['0'])[0]),int(params.get('limit',['50'])[0]),archived=flag=='1',scope=params.get('scope',['title'])[0]))
            elif url.path == '/api/reader/export':
                if not self.guard(write=True):return
                self.send_reader_text(parse_qs(url.query).get('id',[''])[0])
            elif url.path == '/api/reader/find':
                params=parse_qs(url.query)
                self.send(200,engine.reading.find(params.get('id',[''])[0],params.get('q',[''])[0],int(params.get('after_position',['-1'])[0]),int(params.get('after_offset',['-1'])[0]),int(params.get('limit',['20'])[0])))
            elif url.path == '/api/reader/book':
                self.send(200,engine.reading.book(parse_qs(url.query).get('id',[''])[0]))
            elif url.path == '/api/reader/navigation':
                params=parse_qs(url.query)
                self.send(200,engine.reading.navigation(params.get('id',[''])[0],int(params.get('start',['0'])[0]),int(params.get('limit',['50'])[0])))
            elif url.path == '/api/reader/bookmarks':
                self.send(200,engine.reading.bookmarks(parse_qs(url.query).get('id',[''])[0]))
            elif url.path == '/api/reader/text':
                params=parse_qs(url.query)
                self.send(200,engine.reading.page(params.get('id',[''])[0],int(params.get('start',['0'])[0]),int(params.get('limit',['20'])[0])))
            elif url.path == '/api/audio/status':
                info=json.loads(run(['termux-microphone-record','-i'],timeout=3)) if engine.config['backend']=='termux' else {'isRecording':True}
                with engine.lock:
                    idle=not engine.external_asr and not engine.wake.state()['enabled'] and engine.current is None and not engine.has_pending_work() and not info.get('isRecording',True)
                self.send(200,{'idle':idle,'note':'状态快照，不是跨进程麦克风锁'})
            elif url.path == '/api/status':
                self.send(200, engine.status())
            elif url.path.startswith('/api/tasks/'):
                with engine.lock:
                    task = engine.tasks.get(url.path.split('/')[-1])
                    self.send(200 if task else 404, engine.public(task) if task else {'error': '任务不存在'})
            elif url.path == '/api/music/library':
                params = parse_qs(url.query)
                query = params.get('query', [''])[0][:200]
                filters = {k:params[k][0][:200] for k in ('artist','album','genre','year','format') if k in params}
                items = engine.music.library(query, filters)
                self.send(200, {'total': len(items), 'items': [{k:v for k,v in item.items() if k not in ('body','terms','lyrics','mtime','size')} for item in items[:10]]})
            elif url.path == '/api/music/info':
                self.send(200,engine.music.catalog.info())
            elif url.path == '/api/music/queue':
                # Route state reads through the same music lock as writes.
                if not engine.music_lock.acquire(blocking=False):
                    self.send(409, {'error': '任务正在使用播放器，请稍后刷新'})
                else:
                    try:
                        self.send(200, engine.music.state())
                    finally:
                        engine.music_lock.release()
            elif url.path.startswith('/api/files/'):
                parts = url.path.split('/')
                if len(parts) != 5 or len(parts[3]) != 32 or any(c not in '0123456789abcdef' for c in parts[3]) or parts[4] != 'capture.jpg':
                    self.send(404, {'error': '文件不存在'})
                else:
                    image = Path(engine.config['data_dir']) / parts[3] / 'capture.jpg'
                    self.send(200, image.read_bytes(), 'image/jpeg')
            else:
                files = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
                if url.path not in files:
                    self.send(404, {'error': '不存在'})
                    return
                filename, kind = files[url.path]
                self.send(200, (WEB / filename).read_bytes(), kind)
        except ValueError as error:
            self.send(400,{"error":str(error)})
        except FileNotFoundError:
            self.send(404, {'error': '文件不存在'})
        except Exception as error:
            self.send(503, {'error': str(error)})

    def do_POST(self):
        if not self.guard(write=True):
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            url=urlparse(self.path)
            if url.path=='/api/maintenance/import':
                if not 0<size<=MAX_TRANSFER or self.headers.get('Content-Type')!='application/zip':raise ValueError('请选择不超过258MB的助手ZIP备份')
                with tempfile.NamedTemporaryFile(dir=self.server.engine.config['data_dir'],suffix='.backup-upload') as output:
                    remaining=size
                    while remaining:
                        block=self.rfile.read(min(65536,remaining))
                        if not block:raise ValueError('备份传输中断，未导入')
                        output.write(block);remaining-=len(block)
                    output.flush()
                    self.send(201,self.server.engine.import_backup_file(output.name))
                return
            if url.path=='/api/voice/stream':
                if not 0<size<=16000 or size%2 or self.headers.get('Content-Type')!='application/octet-stream':raise ValueError('PCM分块格式或长度无效')
                sequence=int(self.headers.get('X-PCM-Sequence','-1'))
                payload=self.rfile.read(size)
                if len(payload)!=size:raise ValueError('PCM分块传输不完整')
                self.send(200,self.server.engine.append_pcm(self.headers.get('X-Voice-Lease',''),sequence,payload));return
            if url.path=='/api/voice/pcm':
                if not 44<=size<=MAX_PCM_UPLOAD or self.headers.get('Content-Type')!='audio/wav':raise ValueError('PCM上传格式或大小无效')
                encoded=self.headers.get('X-PCM-Metrics','')
                if len(encoded)>2048:raise ValueError('PCM采音信息过长')
                try:metrics=json.loads(base64.b64decode(encoded,validate=True)) if encoded else {}
                except (ValueError,binascii.Error):raise ValueError('PCM采音信息格式无效')
                payload=self.rfile.read(size)
                if len(payload)!=size:raise ValueError('PCM上传未完成')
                self.send(202,self.server.engine.submit_pcm(self.headers.get('X-Voice-Lease',''),payload,metrics))
                return
            if url.path=='/api/reader/import':
                if size<1 or size>MAX_FILE or self.headers.get('Content-Type')!='application/octet-stream':raise ValueError('文件须小于32MB')
                name=parse_qs(url.query).get('name',[''])[0]
                with tempfile.NamedTemporaryFile(dir=self.server.engine.config['data_dir'],suffix='.reading-upload') as output:
                    remaining=size
                    while remaining:
                        chunk=self.rfile.read(min(65536,remaining))
                        if not chunk:raise ValueError('文件传输中断')
                        output.write(chunk);remaining-=len(chunk)
                    output.flush()
                    self.send(201,self.server.engine.reading.import_file(output.name,name))
                return
            upload = url.path == '/api/camera/upload'
            if size < 1 or size > (8 * 1024 * 1024 if upload else 16384) or not self.headers.get('Content-Type', '').startswith('application/json'):
                self.send(400, {'error': '请求类型或大小无效（普通请求16KB，照片8MB）'})
                return
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('JSON 必须是对象')
            engine = self.server.engine
            path = urlparse(self.path).path
            if path=='/api/stop':
                self.send(200,engine.stop_all())
            elif path=='/api/maintenance':
                self.send(200,engine.maintain(data.get('action'),data))
            elif path=='/api/reader/archive':
                if engine.maintenance_busy:raise ValueError('数据维护中，请稍后整理书架')
                self.send(200,engine.reading.archive(data.get('id',''),data.get('archived'),data.get('expected_archived')))
            elif path=='/api/reader/rename':
                if engine.maintenance_busy:raise ValueError('数据维护中，请稍后修改标题')
                self.send(200,engine.reading.rename(data.get('id',''),data.get('title'),data.get('expected_title')))
            elif path=='/api/reader/progress':
                self.send(200,engine.reading.progress(data.get('id',''),data.get('position'),data.get('offset',0),data.get('style','normal')))
            elif path=='/api/reader/bookmark':
                if engine.maintenance_busy:raise ValueError('数据维护中，请稍后修改书签')
                book=data.get('book','');action=data.get('action','add')
                if action=='add':result=engine.reading.add_bookmark(book,data.get('position'),data.get('offset',0),data.get('label',''))
                elif action=='rename':result=engine.reading.edit_bookmark(book,data.get('id'),data.get('label'))
                elif action=='delete':result=engine.reading.edit_bookmark(book,data.get('id'),delete=True)
                else:raise ValueError('书签操作无效')
                self.send(200,result)
            elif path=='/api/reader/session':
                self.send(200,engine.reader_session(data.get('active'),data.get('token'),data.get('renew',False)))
            elif path == '/api/command':
                text, mode = data.get('text', ''), data.get('mode', 'text')
                if mode not in ('text','voice','voice_music'):raise ValueError('指令输入模式无效')
                if not isinstance(text, str) or len(text) > 4000:
                    raise ValueError('指令过长或类型错误')
                review=data.get('review_transcript',False)
                if type(review) is not bool or (review and mode!='voice'):raise ValueError('文字核对仅支持手动语音对话')
                asr_engine=data.get('asr_engine')
                if asr_engine not in (None,'vosk') or (asr_engine and (mode!='voice' or not review)):raise ValueError('Vosk仅支持先核对的手动语音入口')
                if asr_engine and not engine.vosk_preview_ready():raise AssistantError('Vosk资源尚未配置')
                options={'review_transcript':True} if review else None
                if asr_engine:options['asr_engine']=asr_engine
                stream=data.get('stream_response',False)
                if type(stream) is not bool or (stream and mode not in ('text','voice')):raise ValueError('边生成边播报选项无效')
                if stream:options=dict(options or {},stream_response=True)
                style=data.get('reply_style')
                if style not in (None,'brief','detailed') or (style is not None and not stream):raise ValueError('回答篇幅选项无效')
                if style is not None:options=dict(options or {},reply_style=style)
                self.send(202, engine.submit(text, mode,options=options))
            elif path == '/api/reply/expand':
                source=data.get('source')
                if not isinstance(source,str) or len(source)!=32 or any(c not in '0123456789abcdef' for c in source):raise ValueError('回答来源无效')
                if 'focus' in data:
                    label,_=checked_focus(data['focus']);self.send(202,engine.expand_reply(source,focus=label))
                else:self.send(202,engine.expand_reply(source))
            elif path == '/api/voice/confirm':
                source=data.get('source')
                if not isinstance(source,str) or len(source)!=32 or any(c not in '0123456789abcdef' for c in source):raise ValueError('录音来源无效')
                kwargs={}
                if 'stream_response' in data:
                    if type(data['stream_response']) is not bool:raise ValueError('边生成边播报选项无效')
                    kwargs['stream_response']=data['stream_response']
                if 'reply_style' in data:
                    if data['reply_style'] not in ('brief','detailed') or not data.get('stream_response'):raise ValueError('回答篇幅选项无效')
                    kwargs['reply_style']=data['reply_style']
                self.send(202,engine.confirm_voice(source,data.get('text'),**kwargs))
            elif path in ('/api/camera/action','/api/camera/upload'):
                action=data.get('action','photo')
                if action not in ('photo','ocr','translate','describe'):raise ValueError('图像操作无效')
                source=data.get('source_image')
                if source is not None and (not isinstance(source,str) or len(source)!=32 or any(c not in '0123456789abcdef' for c in source)):
                    raise ValueError('照片来源无效')
                camera=data.get('camera_id','auto')
                if not isinstance(camera,str) or len(camera)>20:raise ValueError('摄像头编号无效')
                source_language=data.get('source_language','auto')
                if source_language!='auto' and source_language not in TRANSLATION_LANGUAGES:raise ValueError('原文语言无效')
                target=data.get('target_language','auto')
                if (target != 'auto' and target not in TRANSLATION_LANGUAGES):raise ValueError('目标语言无效')
                rotation=data.get('rotation',0);psm=data.get('psm',3)
                if type(rotation) is not int or rotation not in (0,90,180,270) or type(psm) is not int or psm not in (3,6,11):raise ValueError('图像参数无效')
                options={'source_language':source_language,'action':action,'source_image':source,'camera_id':camera,'target_language':target,'rotation':rotation,'psm':psm}
                origin=data.get('image_origin')
                if origin is not None:
                    if not upload or origin!='file_import':raise ValueError('图片导入来源无效')
                    options['image_origin']=origin
                edited=data.get('edited_from')
                if edited is not None:
                    if not upload or not isinstance(edited,str) or not re.fullmatch('[0-9a-f]{32}',edited):raise ValueError('编辑照片来源无效')
                    if not (Path(engine.config['data_dir'])/edited/'capture.jpg').is_file():raise ValueError('原照片不存在或已清理，请重新拍照')
                    options['edited_from']=edited
                labels={'photo':'拍照','ocr':'拍照读字','translate':'拍照翻译','describe':'图片辨物'}
                image_bytes=None
                if upload:
                    if source is not None:raise ValueError('上传不能同时指定原照片')
                    try:image_bytes=base64.b64decode(data.get('image',''),validate=True)
                    except (ValueError,TypeError,binascii.Error):raise ValueError('照片编码无效')
                    if not image_bytes or len(image_bytes)>6*1024*1024 or not image_bytes.startswith(b'\xff\xd8\xff'):
                        raise ValueError('请选择小于6MB的JPEG照片')
                self.send(202,engine.submit(labels[action],'camera',options=options,image_bytes=image_bytes))
            elif path == '/api/translate':
                text=data.get('text','');target=data.get('target_language','auto');source_language=data.get('source_language','auto')
                if source_language!='auto' and source_language not in TRANSLATION_LANGUAGES:raise ValueError('原文语言无效')
                if not isinstance(text,str) or not text.strip() or len(text)>4000 or (target != 'auto' and target not in TRANSLATION_LANGUAGES):raise ValueError('翻译参数无效或原文为空')
                self.send(202,engine.submit(text,'translate_text',options={'target_language':target,'source_language':source_language}))
            elif path == '/api/music/retry':
                source=data.get('source','')
                if not isinstance(source,str) or not source.isalnum():
                    raise ValueError('语音任务无效')
                self.send(202,engine.submit(source,'music_retry'))
            elif path == '/api/music/search':
                query = data.get('query','')
                filters = data.get('filters',{})
                if not isinstance(query,str) or len(query)>200 or not isinstance(filters,dict):
                    raise ValueError('查询参数无效')
                if any(k not in ('artist','album','genre','year','format') or not isinstance(v,str) or len(v)>200 for k,v in filters.items()):
                    raise ValueError('筛选参数无效')
                self.send(202, engine.submit(query,'library',filters))
            elif path == '/api/music/select':
                source, choice = data.get('source',''), str(data.get('choice',''))
                if not isinstance(source,str) or not source.isalnum() or (choice!='all' and not choice.isdigit()):
                    raise ValueError('选择参数无效')
                self.send(202, engine.submit('@music-select '+source+' '+choice))
            elif path == '/api/music/alias':
                source, track, aliases = data.get('source',''),data.get('track_id',''),data.get('aliases','')
                if not isinstance(source,str) or not isinstance(track,str) or not source.isalnum() or not track.isalnum() or not isinstance(aliases,str) or len(aliases)>1000:
                    raise ValueError('别名参数无效')
                self.send(202,engine.submit('@music-alias '+source+' '+track+' '+aliases))
            elif path == '/api/music/scan':
                force=data.get('force',False)
                if type(force) is not bool:raise ValueError('force必须为布尔值')
                self.send(202,engine.submit('更新音乐库',options={'music_force_scan':force}))
            elif path == '/api/system-asr/begin':
                self.send(200,engine.begin_system_asr(data.get('token')))
            elif path == '/api/system-asr/end':
                self.send(200,engine.end_system_asr(data.get('token')))
            elif path == '/api/wake':
                enabled=data.get('enabled')
                if not isinstance(enabled,bool):raise ValueError('enabled 必须为布尔值')
                self.send(200,engine.wake.set_enabled(enabled))
            elif path == '/api/cancel':
                self.send(200, engine.cancel(data.get('task_id', '')))
            elif path == '/api/shutdown':
                self.send(202, {'state': 'stopping'})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self.send(404, {'error': '不存在'})
        except (ValueError, TypeError, AssistantError) as error:
            self.send(400, {'error': str(error)})
        except Exception:
            logging.exception('Request failed')
            self.send(500, {'error': '后台异常，请查看日志'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default=str(Path.home() / '.phone-assistant/config.json'))
    args = parser.parse_args()
    guard=runtime_lock(args.config)
    guard.__enter__()
    initial={'config_file':str(Path(args.config).expanduser().resolve()),'data_dir':str(Path(args.config).expanduser().resolve().parent/'data')}
    Maintenance(initial).recover()
    config = load(args.config)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    engine = Engine(config)
    server = Server(('127.0.0.1', int(config['port'])), engine)
    pid = Path(config['data_dir']) / 'server.pid'
    pid.write_text(str(os.getpid()))
    os.chmod(str(pid), 0o600)
    def stop(signum, frame):
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        logging.info('Open http://%s', server.expected_host)
        if config.get('wake_enabled',False):engine.wake.set_enabled(True,persist=False)
        server.serve_forever(poll_interval=.2)
    finally:
        engine.close()
        server.server_close()
        pid.unlink(missing_ok=True)
        guard.__exit__(None,None,None)


if __name__ == '__main__':
    main()

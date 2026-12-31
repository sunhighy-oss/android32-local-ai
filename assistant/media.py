"""Persistent local media catalog with field filters and Chinese full-text indexing."""
from contextlib import contextmanager
import difflib
import hashlib
import json
import os
import time
import tempfile
import stat as file_stat
import re
import sqlite3
import subprocess
import threading
import unicodedata
from pathlib import Path

try:
    from opencc import OpenCC
    _cc = OpenCC('t2s')
except ImportError:
    _cc = None

# Small offline fallback only; full conversion is provided by the optional OpenCC package.
_FALLBACK = str.maketrans(dict(zip('樂愛麗絲貝葉綠獻給鋼華國風裡夢聽點暫續開關搜尋單選擇臺萬與為這個來請幫張學劉陳龍鳳飛鳥時光陰陽後無聲歲憶鄉遠長鄧麗詩經說話歡頭願輕雲滄淚紅塵場過還歸處見別讓讓識數據庫體藝術專輯類詞簡轉',
                                  '乐爱丽丝贝叶绿献给钢华国风里梦听点暂续开关搜寻单选择台万与为这个来请帮张学刘陈龙凤飞鸟时光阴阳后无声岁忆乡远长邓丽诗经说话欢头愿轻云沧泪红尘场过还归处见别让让识数据库体艺术专辑类词简转')))


def fold(text):
    text = unicodedata.normalize('NFKC', str(text)).casefold()
    return _cc.convert(text) if _cc else text.translate(_FALLBACK)


def compact(text):
    return ''.join(c for c in fold(text) if c.isalnum())


def tokens(text):
    result = []
    for word in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', fold(text)):
        if re.fullmatch(r'[\u3400-\u9fff]+', word):
            result.extend(word)
            result.extend(word[i:i+2] for i in range(len(word)-1))
        else:
            result.append(word)
    return ' '.join(result)


def probe_tags(path,cancel=None):
    """Read metadata only, polling cancellation and always reaping ffprobe."""
    with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
        process=subprocess.Popen(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],stdout=output,stderr=errors)
        deadline=time.monotonic()+10
        try:
            while process.poll() is None:
                if cancel is not None and cancel.is_set():raise ValueError('曲库扫描已取消，保留上次索引')
                if output.tell()>2*1024*1024:raise ValueError('曲目标签超过2MB')
                if time.monotonic()>=deadline:raise subprocess.TimeoutExpired('ffprobe',10)
                time.sleep(.05)
            process.wait()
            if process.returncode:
                errors.seek(0);raise ValueError('标签读取失败：'+errors.read(1000).decode('utf-8','replace'))
            output.seek(0);body=output.read(2*1024*1024+1)
            if len(body)>2*1024*1024:raise ValueError('曲目标签超过2MB')
            return json.loads(body)
        finally:
            if process.poll() is None:
                process.terminate()
                try:process.wait(1)
                except subprocess.TimeoutExpired:process.kill();process.wait()


class MediaCatalog:
    def __init__(self, root, data):
        self.root = Path(root).expanduser().resolve()
        self.db = Path(data) / 'music.sqlite3'
        self.lock = threading.RLock()
        self.ready = False
        with self.connect() as con:
            con.execute('''CREATE TABLE IF NOT EXISTS tracks (
                id TEXT PRIMARY KEY, path TEXT UNIQUE, title TEXT, artist TEXT, album TEXT,
                genre TEXT, year TEXT, duration REAL, format TEXT, lyrics TEXT, aliases TEXT,
                body TEXT, terms TEXT, mtime REAL, size INTEGER)''')
            con.execute('CREATE TABLE IF NOT EXISTS scan_cache(path TEXT PRIMARY KEY, signature TEXT, fields TEXT)')
            con.execute('CREATE TABLE IF NOT EXISTS catalog_state(key TEXT PRIMARY KEY, value TEXT)')
            try:
                con.execute('CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(id UNINDEXED, terms)')
                self.fts = True
            except sqlite3.OperationalError:
                self.fts = False
            self.ready = bool(con.execute('SELECT count(*) FROM tracks').fetchone()[0])

    @contextmanager
    def connect(self):
        con = sqlite3.connect(str(self.db), timeout=30)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def info(self):
        with self.connect() as con:
            count = con.execute('SELECT count(*) FROM tracks').fetchone()[0]
            saved=con.execute('SELECT value FROM catalog_state WHERE key=?',('last_scan',)).fetchone()
            try:last_scan=json.loads(saved[0]) if saved else None
            except (TypeError,ValueError):last_scan=None
        return {'count':count,'root':str(self.root),'fts':self.fts,
                'last_scan':last_scan,
                'normalization':'opencc' if _cc else 'limited_builtin'}

    def scan(self, metadata=True, cancel=None, force=False):
        def cancelled():
            if cancel is not None and cancel.is_set():
                raise ValueError('曲库扫描已取消，保留上次索引')
        cancelled()
        if not self.root.is_dir():
            raise ValueError('曲库目录不存在或无权限：' + str(self.root))
        seen, errors = set(), []
        added=updated=unchanged=probed=0
        normalization='opencc' if _cc else 'limited_builtin'
        def walk_error(error):
            raise ValueError('曲库目录读取失败，保留上次索引：'+str(error))
        with self.lock, self.connect() as con:
            old = {row['path']: dict(row) for row in con.execute('SELECT * FROM tracks')}
            cache = {row['path']: dict(row) for row in con.execute('SELECT * FROM scan_cache')}
            for base, dirs, names in os.walk(self.root, onerror=walk_error, followlinks=False):
                cancelled()
                dirs.sort()
                for name in sorted(names):
                    cancelled()
                    file=Path(base)/name
                    if file.suffix.lower() not in ('.mp3','.m4a','.flac', '.ape','.ogg','.wav','.aac','.opus','.wma'):continue
                    try:
                        path=file.resolve(strict=True)
                        try:path.relative_to(self.root)
                        except ValueError:continue
                        stat=path.stat()
                        if not file_stat.S_ISREG(stat.st_mode):continue
                    except OSError as error:
                        raise ValueError('曲库文件读取失败，保留上次索引：'+str(error)) from None
                    pathstr=str(path)
                    if pathstr in seen:continue
                    seen.add(pathstr)
                    previous=old.get(pathstr,{})
                    signature=json.dumps([stat.st_mtime_ns,stat.st_ctime_ns,stat.st_size,stat.st_ino])
                    cached=cache.get(pathstr,{})
                    base_fields=dict(title=path.stem,artist='',album='',genre='',year='',duration=0.0,
                                     format=path.suffix[1:].lower(),lyrics='')
                    if not force and cached.get('signature')==signature:
                        try:base_fields.update(json.loads(cached['fields']))
                        except (ValueError,TypeError):cached={}
                    elif metadata:
                        cached={}
                    # A lightweight scan never certifies tags as successfully probed.
                    must_probe=metadata and (force or not cached or cached.get('signature')!=signature)
                    if must_probe:
                        probed+=1
                        try:
                            payload=probe_tags(pathstr,cancel);tags={}
                            for stream in payload.get('streams',[]):tags.update({k.lower():v for k,v in stream.get('tags',{}).items()})
                            tags.update({k.lower():v for k,v in payload.get('format',{}).get('tags',{}).items()})
                            for key in ('title','artist','album','genre'):base_fields[key]=str(tags.get(key) or base_fields[key])
                            base_fields['year']=str(tags.get('date') or tags.get('year') or '')
                            base_fields['duration']=float(payload.get('format',{}).get('duration') or 0)
                            base_fields['lyrics']=str(tags.get('lyrics') or tags.get('unsyncedlyrics') or '')
                            con.execute('INSERT OR REPLACE INTO scan_cache VALUES (?,?,?)',
                                        (pathstr,signature,json.dumps(base_fields,ensure_ascii=False)))
                        except (OSError,ValueError,subprocess.SubprocessError) as error:
                            cancelled()
                            errors.append({'file':path.name,'error':str(error)[:200]})
                            # Do not cache failed probes; the next update will try again.
                            con.execute('DELETE FROM scan_cache WHERE path=?',(pathstr,))
                            for key in base_fields:base_fields[key]=previous.get(key) or base_fields[key]
                    elif not cached or cached.get('signature')!=signature:
                        for key in base_fields:base_fields[key]=previous.get(key) or base_fields[key]
                    cancelled()
                    fields=dict(base_fields,aliases=previous.get('aliases',''))
                    lrc=path.with_suffix('.lrc')
                    if lrc.is_file():
                        try:
                            with lrc.open(encoding='utf-8-sig') as stream:sidecar=stream.read(200000)
                            if sidecar not in fields['lyrics']:fields['lyrics']+='\n'+sidecar
                        except (OSError,UnicodeError) as error:
                            errors.append({'file':lrc.name,'error':str(error)[:200]})
                    body='\n'.join(str(fields[k]) for k in fields)+'\n'+str(path.relative_to(self.root))
                    track_id=hashlib.sha256(pathstr.encode()).hexdigest()[:24]
                    columns=('title','artist','album','genre','year','duration','format','lyrics','aliases')
                    values=[track_id,pathstr]+[fields[k] for k in columns]+[fold(body),tokens(body),stat.st_mtime,stat.st_size]
                    if previous and values==[previous[k] for k in ('id','path',*columns,'body','terms','mtime','size')]:
                        unchanged+=1
                    else:
                        added+=not bool(previous);updated+=bool(previous)
                        con.execute('INSERT OR REPLACE INTO tracks VALUES ('+','.join('?' for _ in values)+')',values)
            cancelled()
            removed=0
            for pathstr,row in old.items():
                if pathstr not in seen:
                    con.execute('DELETE FROM tracks WHERE id=?',(row['id'],));removed+=1
            con.execute('DELETE FROM scan_cache WHERE path NOT IN (SELECT path FROM tracks)')
            if self.fts and (added or updated or removed):
                con.execute('DELETE FROM tracks_fts')
                con.execute('INSERT INTO tracks_fts SELECT id,terms FROM tracks')
            summary={'count':len(seen),'added':added,'updated':updated,'unchanged':unchanged,'removed':removed,
                     'probed':probed,'force':bool(force),'finished_at':time.time(),
                     'metadata_errors':errors[:20],'error_count':len(errors),'fts':self.fts,'normalization':normalization}
            con.execute('INSERT OR REPLACE INTO catalog_state VALUES (?,?)',('last_scan',json.dumps(summary,ensure_ascii=False)))
            cancelled()
        self.ready=True
        return summary

    def search(self, query='', filters=None):
        if not self.ready:
            if self.root.is_dir():
                self.scan(metadata=False)
            else:
                return []
        filters = filters or {}
        terms = [compact(term) for term in query.split() if compact(term)]
        with self.lock, self.connect() as con:
            rows = [dict(row) for row in con.execute('SELECT * FROM tracks ORDER BY title,path')]
            hits = []
            fts_ids = set()
            if self.fts and query.strip():
                expressions = ['"'+t+'"' for t in set(tokens(query).split())]
                if expressions:
                    fts_ids = {r[0] for r in con.execute('SELECT id FROM tracks_fts WHERE terms MATCH ?',(' AND '.join(expressions),))}
            for row in rows:
                if any(compact(value) not in compact(row.get(field,'')) for field,value in filters.items()
                       if field in ('artist','album','genre','year','format') and value):
                    continue
                body = compact(row['body'])
                title, aliases = compact(row['title']),compact(row['aliases'])
                matched = not terms or all(term in body for term in terms) or row['id'] in fts_ids
                if matched:
                    score = 0 if compact(query) in (title,aliases) and query else 1
                    row.update(score=score, match='exact' if score==0 else 'fulltext')
                    hits.append(row)
            # Only propose fuzzy matches when exact/fulltext found nothing. Never auto-play these.
            if not hits and compact(query):
                q = compact(query)
                for row in rows:
                    if any(compact(value) not in compact(row.get(field,'')) for field,value in filters.items()
                           if field in ('artist','album','genre','year','format') and value):
                        continue
                    candidates = [compact(row['title']),compact(row['artist']),compact(row['album'])] + [compact(x) for x in row['aliases'].split('|') if x]
                    ratio = max(difflib.SequenceMatcher(None,q,x).ratio() for x in candidates)
                    if len(q)>=3 and ratio>=.58:
                        row.update(score=2+(1-ratio),match='fuzzy')
                        hits.append(row)
            return sorted(hits,key=lambda r:(r['score'],r['title'],r['path']))

    def by_ids(self, ids):
        with self.connect() as con:
            found = {r['id']:dict(r) for r in con.execute('SELECT * FROM tracks')}
        result = []
        for track_id in ids:
            if track_id not in found:
                raise ValueError('曲目已不在曲库中，请重新检索')
            row = found[track_id]
            path = Path(row['path']).resolve()
            path.relative_to(self.root)
            if not path.is_file():
                raise ValueError('曲目文件不存在：'+row['title'])
            result.append(row)
        return result

    def alias(self, track_id, aliases):
        if not isinstance(aliases,str) or len(aliases)>1000:
            raise ValueError('别名应为不超过1000字的文本，用 | 分隔')
        with self.lock, self.connect() as con:
            row = con.execute('SELECT * FROM tracks WHERE id=?',(track_id,)).fetchone()
            if not row:
                raise ValueError('曲目不存在')
            relative=str(Path(row['path']).relative_to(self.root))
            body = '\n'.join(str(row[k]) for k in ('title','artist','album','genre','year','duration','format','lyrics'))+'\n'+aliases+'\n'+relative
            con.execute('UPDATE tracks SET aliases=?,body=?,terms=? WHERE id=?',(aliases,fold(body),tokens(body),track_id))
            if self.fts:
                con.execute('DELETE FROM tracks_fts WHERE id=?',(track_id,))
                con.execute('INSERT INTO tracks_fts VALUES (?,?)',(track_id,tokens(body)))

    def prune_duplicates(self, cancel=None):
        """Move only byte-identical indexed files to private trash, retaining one copy."""
        import os, shutil, time
        if not self.ready:self.scan(metadata=False,cancel=cancel)
        def digest(path):
            h=hashlib.sha256()
            with Path(path).open('rb') as stream:
                for chunk in iter(lambda:stream.read(1024*1024),b''):
                    if cancel is not None and cancel.is_set():raise ValueError('清理已取消，已移动项可恢复')
                    h.update(chunk)
            return h.hexdigest()
        with self.lock:
            with self.connect() as con:rows=[dict(r) for r in con.execute('SELECT * FROM tracks ORDER BY path')]
            bysize={}
            for row in rows:bysize.setdefault(row['size'],[]).append(row)
            groups=[]
            for rows in bysize.values():
                if len(rows)<2:continue
                hashes={}
                for row in rows:
                    path=Path(row['path']).resolve();path.relative_to(self.root)
                    if path.is_file():hashes.setdefault(digest(path),[]).append(row)
                groups.extend((sha,items) for sha,items in hashes.items() if len(items)>1)
            trash=self.db.parent/'music-trash'/str(time.time_ns())
            trash.mkdir(parents=True)
            manifest=trash/'manifest.json'
            report={'root':str(self.root),'moved':0,'entries':[],'manifest':str(manifest)}
            def save():
                temp=trash/'manifest.tmp';temp.write_text(json.dumps(report,ensure_ascii=False,indent=2));os.replace(temp,manifest)
            save()
            for sha,items in groups:
                keep=Path(items[0]['path'])
                for row in items[1:]:
                    source=Path(row['path']).resolve();source.relative_to(self.root)
                    if digest(keep)!=sha or digest(source)!=sha:raise ValueError('文件发生变化，停止清理')
                    target=trash/(row['id']+source.suffix)
                    entry={'original':str(source),'trash':str(target),'keep':str(keep),'sha256':sha,'row':row,'state':'planned'}
                    report['entries'].append(entry);save()
                    shutil.move(str(source),str(target));entry['state']='moved';report['moved']+=1;save()
                    with self.connect() as con:
                        con.execute('DELETE FROM tracks WHERE id=?',(row['id'],))
                        if self.fts:con.execute('DELETE FROM tracks_fts WHERE id=?',(row['id'],))
            return report

    def restore_last(self):
        import shutil
        manifests=sorted((self.db.parent/'music-trash').glob('*/manifest.json'),key=lambda p:p.stat().st_mtime,reverse=True)
        for manifest in manifests:
            report=json.loads(manifest.read_text())
            if any(e['state'] in ('planned','moved') and Path(e['trash']).exists() for e in report['entries']):break
        else:return {'restored':0}
        restored=0
        with self.lock:
            for entry in report['entries']:
                source=Path(entry['trash']).resolve();target=Path(entry['original']).resolve()
                source.relative_to((self.db.parent/'music-trash').resolve());target.relative_to(self.root)
                if entry['state']=='restored' or not source.exists():continue
                if target.exists():raise ValueError('原位置已有文件，未覆盖：'+str(target))
                h=hashlib.sha256()
                with source.open('rb') as stream:
                    for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
                if h.hexdigest()!=entry['sha256']:raise ValueError('副本校验失败，未恢复')
                target.parent.mkdir(parents=True,exist_ok=True);shutil.move(str(source),str(target))
                row=entry['row']
                with self.connect() as con:
                    con.execute('INSERT OR REPLACE INTO tracks ('+','.join(row)+') VALUES ('+','.join('?' for _ in row)+')',list(row.values()))
                    if self.fts:
                        con.execute('DELETE FROM tracks_fts WHERE id=?',(row['id'],))
                        con.execute('INSERT INTO tracks_fts VALUES (?,?)',(row['id'],row['terms']))
                entry['state']='restored';restored+=1
                manifest.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        return {'restored':restored}

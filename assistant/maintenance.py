"""Private local snapshots and explicit, previewed cleanup; never touches source media."""
from contextlib import contextmanager,closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
import zipfile
import stat

MAX_BACKUP=256*1024*1024
MAX_TRANSFER=MAX_BACKUP+2*1024*1024


def regular(path):
    return path.is_file() and not path.is_symlink()


def replace_copy(source,target):
    fd,name=tempfile.mkstemp(prefix=target.name+'.',suffix='.restore-tmp',dir=target.parent)
    incoming=Path(name)
    try:
        with os.fdopen(fd,'wb') as out,source.open('rb') as src:
            shutil.copyfileobj(src,out);out.flush();os.fsync(out.fileno())
        incoming.replace(target)
    finally:incoming.unlink(missing_ok=True)


@contextmanager
def runtime_lock(config_path):
    folder=Path(config_path).expanduser().resolve().parent/'data'
    folder.mkdir(parents=True,exist_ok=True)
    lock_path=folder/'.runtime.lock'
    if lock_path.is_symlink():raise ValueError('运行锁不能是符号链接')
    with lock_path.open('a') as lock:
        lock_path.chmod(0o600)
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError('后台仍在运行或正在维护，请先停止后台') from None
        try:yield
        finally:fcntl.flock(lock,fcntl.LOCK_UN)


class Maintenance:
    def __init__(self,config):
        self.config_path=Path(config['config_file']).resolve()
        self.data=Path(config['data_dir']).resolve()
        self.backups=self.data/'backups'
        self.plans={}

    def targets(self):
        return {'config.json':self.config_path,'music.sqlite3':self.data/'music.sqlite3',
                'reading.sqlite3':self.data/'reading.sqlite3'}

    def snapshot(self):
        self.backups.mkdir(mode=0o700,exist_ok=True)
        if self.backups.is_symlink():raise ValueError('备份目录不能是符号链接')
        ident=time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.zip'
        target=self.backups/ident
        with tempfile.TemporaryDirectory(dir=self.backups) as tmp:
            tmp=Path(tmp);entries={};total=0
            for name,source in self.targets().items():
                if not source.exists():continue
                if not regular(source):raise ValueError('备份来源不是普通文件：'+name)
                if source.stat().st_size>MAX_BACKUP:raise ValueError('备份来源超过256MB：'+name)
                if name=='config.json' and source.stat().st_size>1024*1024:raise ValueError('配置文件超过1MB，未创建备份')
                output=tmp/name
                if name.endswith('.sqlite3'):
                    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(output)) as dst:src.backup(dst)
                else:shutil.copyfile(source,output)
                total+=output.stat().st_size
                if total>MAX_BACKUP:raise ValueError('备份超过256MB，请先整理文档库')
                entries[name]={'bytes':output.stat().st_size,'sha256':hashlib.sha256(output.read_bytes()).hexdigest()}
            manifest={'version':1,'created':time.time(),'files':entries}
            packed=tmp/'backup.zip'
            with zipfile.ZipFile(packed,'w',zipfile.ZIP_DEFLATED) as z:
                z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False))
                for name in entries:z.write(tmp/name,name)
            packed.chmod(0o600);packed.replace(target)
        return {'id':ident,'bytes':target.stat().st_size,'includes':list(entries),
                'note':'仅保存在本机，含配置、曲库索引、导入文档文字及阅读进度；不含音乐原文件、模型、录音、照片或App偏好设置'}

    def listing(self):
        if self.backups.is_symlink():raise ValueError('备份目录不能是符号链接')
        return [{'id':p.name,'bytes':p.stat().st_size} for p in sorted(self.backups.glob('*.zip'),reverse=True) if regular(p)][:100]

    def archive_path(self,ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.zip',ident):raise ValueError('备份编号无效')
        source=self.backups/ident
        if self.backups.is_symlink() or not regular(source):raise ValueError('备份不存在')
        if not 0<source.stat().st_size<=MAX_TRANSFER:raise ValueError('备份文件大小无效')
        return source

    def unpack(self,ident,folder):
        return self.validate_archive(self.archive_path(ident),folder)

    def validate_archive(self,source,folder):
        with zipfile.ZipFile(source) as z:
            infos=z.infolist();names=[i.filename for i in infos]
            if len(names)!=len(set(names)) or len(names)>4 or sum(i.file_size for i in infos)>MAX_BACKUP+16384:raise ValueError('备份大小或条目无效')
            if any(i.flag_bits&1 or stat.S_ISLNK(i.external_attr>>16) or i.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) for i in infos):raise ValueError('备份不能加密、包含链接或使用不支持的压缩方式')
            if not set(names)<={'manifest.json',*self.targets()} or 'manifest.json' not in names:raise ValueError('备份条目无效')
            if z.getinfo('manifest.json').file_size>16384:raise ValueError('备份清单过大')
            manifest=json.loads(z.read('manifest.json'))
            if not isinstance(manifest,dict) or manifest.get('version')!=1 or not isinstance(manifest.get('files'),dict) or set(manifest['files'])!=set(names)-{'manifest.json'}:raise ValueError('备份清单无效')
            for name,entry in manifest['files'].items():
                if not isinstance(entry,dict) or type(entry.get('bytes')) is not int or not 0<entry['bytes']<=MAX_BACKUP or not isinstance(entry.get('sha256'),str) or not re.fullmatch('[0-9a-f]{64}',entry['sha256']):raise ValueError('备份文件清单无效')
                if z.getinfo(name).file_size!=entry['bytes']:raise ValueError('备份校验失败，文件大小不符：'+name)
                if name=='config.json' and entry['bytes']>1024*1024:raise ValueError('备份配置超过1MB')
                dest=folder/name;checksum=hashlib.sha256();count=0
                with z.open(name) as src,dest.open('wb') as out:
                    for block in iter(lambda:src.read(65536),b''):
                        count+=len(block)
                        if count>entry['bytes']:raise ValueError('备份展开大小不符')
                        checksum.update(block);out.write(block)
                dest.chmod(0o600)
                if count!=entry['bytes'] or checksum.hexdigest()!=entry['sha256']:raise ValueError('备份校验失败：'+name)
                if name.endswith('.sqlite3'):
                    with closing(sqlite3.connect(dest)) as db:
                        db.execute('PRAGMA trusted_schema=OFF')
                        if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('数据库损坏')
                        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        required={'books','chunks'} if name=='reading.sqlite3' else {'tracks'}
                        if not required<=tables:raise ValueError('备份数据库类型不符')
                        if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():raise ValueError('备份数据库不能含触发器或视图')
                        columns={'tracks':{'id','path','title','artist','album','genre','year','duration','format','lyrics','aliases','body','terms','mtime','size'}} if name=='music.sqlite3' else {'books':{'id','title','format','characters','chunks','position','offset','style','updated'},'chunks':{'book','number','section','text'}}
                        if name=='reading.sqlite3':
                            optional={'reader_bookmarks':{'id','book','position','offset','label','created'},'reader_headings':{'book','position','offset','title'}}
                            columns.update({key:value for key,value in optional.items() if key in tables})
                        for table,expected in columns.items():
                            if not expected<={r[1] for r in db.execute('PRAGMA table_info('+table+')')}:raise ValueError('备份数据库字段不兼容')
                elif not isinstance(json.loads(dest.read_bytes()),dict):raise ValueError('备份配置无效')
        if not manifest['files']:raise ValueError('备份内容为空')
        return manifest

    def import_archive(self,source):
        source=Path(source)
        if not regular(source) or not 0<source.stat().st_size<=MAX_TRANSFER:raise ValueError('导入备份大小无效')
        self.backups.mkdir(mode=0o700,exist_ok=True)
        if self.backups.is_symlink():raise ValueError('备份目录不能是符号链接')
        try:
            with tempfile.TemporaryDirectory(dir=self.backups) as work:
                work=Path(work)
                staged=work/'incoming.zip';shutil.copyfile(source,staged)
                manifest=self.validate_archive(staged,work)
                ident=time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.zip'
                staged.chmod(0o600);staged.replace(self.backups/ident)
        except (zipfile.BadZipFile,sqlite3.DatabaseError,KeyError,TypeError) as error:
            raise ValueError('备份内容无效，未导入：'+str(error)[:200]) from None
        return {'id':ident,'imported':True,'restored':False,'includes':list(manifest['files']),
                'note':'仅导入并校验，未覆盖现有数据。请使用可信的自有备份；实际恢复须先停止后台。'}

    def recover(self):
        journal=self.data/'.restore-journal'
        if not journal.exists():return
        if journal.is_symlink():raise ValueError('恢复日志无效')
        entries=json.loads((journal/'files.json').read_text())
        if not isinstance(entries,dict) or not set(entries)<=set(self.targets()):raise ValueError('恢复日志无效')
        for name,existed in entries.items():
            target=self.targets()[name]
            if target.is_symlink():raise ValueError('恢复目标不能是符号链接')
            if existed:
                if not regular(journal/name):raise ValueError('恢复日志缺少原文件')
                replace_copy(journal/name,target)
            else:target.unlink(missing_ok=True)
        shutil.rmtree(journal)

    def restore(self,ident,apply=False):
        # Caller must hold runtime_lock; HTTP exposes preview only.
        with tempfile.TemporaryDirectory(dir=self.data) as tmp:
            tmp=Path(tmp);manifest=self.unpack(ident,tmp)
            if not apply:return {'id':ident,'files':list(manifest['files']),'requires_stopped_backend':True}
            self.recover()
            rollback=self.snapshot()
            journal=self.data/'.restore-journal';stage=tmp/'journal';stage.mkdir(mode=0o700)
            entries={name:self.targets()[name].exists() for name in manifest['files']}
            for name,exists in entries.items():
                target=self.targets()[name]
                if target.is_symlink():raise ValueError('恢复目标不能是符号链接')
                if exists:shutil.copyfile(target,stage/name)
            (stage/'files.json').write_text(json.dumps(entries));stage.rename(journal)
            try:
                for name in entries:
                    target=self.targets()[name]
                    replace_copy(tmp/name,target)
            except Exception:
                self.recover();raise
            committed=self.data/('.restore-committed-'+uuid.uuid4().hex)
            journal.rename(committed)
            shutil.rmtree(committed,ignore_errors=True)
        return {'restored':ident,'rollback_backup':rollback['id'],'restart_required':True}

    def cleanup_preview(self,protected=()):
        cutoff=time.time()-7*86400;items=[];size=0
        for folder in sorted(self.data.iterdir()):
            if not re.fullmatch('[0-9a-f]{32}',folder.name) or folder.name in protected or folder.is_symlink() or not folder.is_dir():continue
            files=sorted(folder.rglob('*'))
            if any(p.is_symlink() or (not p.is_file() and not p.is_dir()) for p in files):continue
            if max([folder.stat().st_mtime]+[p.stat().st_mtime for p in files])>=cutoff:continue
            signature=[(str(p.relative_to(folder)),p.stat().st_size,p.stat().st_mtime_ns,p.stat().st_ino) for p in files if p.is_file()]
            amount=sum(row[1] for row in signature);size+=amount
            items.append({'id':folder.name,'bytes':amount,'signature':signature})
            if len(items)>=200:break
        token=uuid.uuid4().hex;self.plans={token:(time.monotonic()+600,items)}
        return {'confirmation':token,'folders':[{'id':i['id'],'bytes':i['bytes']} for i in items], 'bytes':size,'retention_days':7,
                'note':'删除7天前已结束且不在当前任务列表中的任务目录（含其中录音、照片和诊断文件）；保留曲库、文档、备份、模型及音乐原文件'}

    def cleanup_apply(self,token,protected=()):
        plan=self.plans.pop(token,None) if isinstance(token,str) else None
        if not plan or time.monotonic()>plan[0]:raise ValueError('清理预览已失效，请重新预览')
        for item in plan[1]:
            folder=self.data/item['id']
            if item['id'] in protected or folder.is_symlink() or not folder.is_dir():raise ValueError('任务状态已变化，请重新预览')
            files=sorted(folder.rglob('*'))
            if any(p.is_symlink() or (not p.is_file() and not p.is_dir()) for p in files):raise ValueError('目录内容已变化，请重新预览')
            now=[(str(p.relative_to(folder)),p.stat().st_size,p.stat().st_mtime_ns,p.stat().st_ino) for p in files if p.is_file()]
            if now!=item['signature']:raise ValueError('文件已变化，请重新预览')
        deleted=0
        for item in plan[1]:shutil.rmtree(self.data/item['id']);deleted+=1
        return {'deleted_folders':deleted,'bytes':sum(i['bytes'] for i in plan[1])}

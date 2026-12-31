"""Serialized, idle-bounded Vosk subprocess. Native code stays outside the HTTP process."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

class VoskRuntime:
    def __init__(self,config,worker=None):
        self.config=config
        self.worker=Path(worker) if worker else Path(__file__).resolve().parent.parent/'scripts/offline-asr-worker.py'
        self.process=None
        self.lock=threading.Lock()
        self.closed=threading.Event()
        self.log=None

    def stop(self):
        process=self.process;self.process=None
        if process:
            if process.poll() is None:
                process.terminate()
                try:process.wait(2)
                except subprocess.TimeoutExpired:process.kill();process.wait()
            if process.stdin:process.stdin.close()
        if self.log:self.log.close();self.log=None

    def close(self):
        self.closed.set()
        with self.lock:self.stop()

    def transcribe(self,audio,folder,cancel,timeout=180,growing=False):
        with self.lock:
            if self.closed.is_set() or cancel.is_set():raise RuntimeError('Vosk识别已取消')
            folder=Path(folder).resolve();audio=Path(audio).resolve()
            target=folder/'vosk-result.json';target.unlink(missing_ok=True)
            if self.process is None or self.process.poll() is not None:
                self.stop()
                log=Path(self.config['data_dir'])/'vosk-resident.log'
                if log.exists() and log.stat().st_size>1024*1024:os.replace(log,log.with_suffix('.previous.log'))
                self.log=log.open('ab');log.chmod(0o600)
                command=[sys.executable,str(self.worker),'--resident','--library',self.config['vosk_library'],'--model-dir',self.config['vosk_model'],'--model-archive',self.config['vosk_model_archive'],'--config',self.config['config_file']]
                self.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=self.log,stderr=subprocess.STDOUT)
            ident=uuid.uuid4().hex
            message=json.dumps({'id':ident,'audio':str(audio),'output':str(target),'growing_pcm':growing},ensure_ascii=False).encode()+b'\n'
            try:
                self.process.stdin.write(message);self.process.stdin.flush()
                deadline=time.monotonic()+timeout
                while True:
                    if self.closed.is_set() or cancel.is_set():raise RuntimeError('Vosk识别已取消')
                    if time.monotonic()>deadline:raise RuntimeError('Vosk常驻识别超时')
                    if target.exists():
                        result=json.loads(target.read_text())
                        if result.get('resident_request_id')!=ident:raise RuntimeError('Vosk常驻结果会话不匹配')
                        return result
                    if self.process.poll() is not None:raise RuntimeError('Vosk常驻进程退出，请查看vosk-resident.log；可重新录音')
                    cancel.wait(.05)
            except Exception:
                self.stop()
                raise

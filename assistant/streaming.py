"""One bounded foreground PCM stream; private files bridge capture and native decoding."""
import io
import json
import os
from pathlib import Path
import shutil
import threading
import uuid
import wave

class PCMStream:
    def __init__(self,config,runtime):
        self.folder=Path(config['data_dir'])/('.pcm-stream-'+uuid.uuid4().hex)
        self.folder.mkdir(mode=0o700)
        self.audio=self.folder/'input.pcm';self.audio.touch(mode=0o600)
        self.cancel=threading.Event();self.done=threading.Event()
        self.result=None;self.error=None;self.blocks=[];self.size=0;self.sealed=False
        self.timer=threading.Timer(30,self.expire);self.timer.daemon=True
        def decode():
            try:self.result=runtime.transcribe(self.audio,self.folder,self.cancel,growing=True)
            except Exception as error:self.error=str(error)
            finally:
                self.done.set()
                if self.cancel.is_set():shutil.rmtree(self.folder,ignore_errors=True)
        self.thread=threading.Thread(target=decode,daemon=True,name='pcm-stream');self.thread.start();self.timer.start()
    def append(self,sequence,data):
        if self.cancel.is_set() or self.error:raise ValueError('分块采音会话已结束，请重新录音')
        if type(sequence) is not int or not isinstance(data,bytes) or not 0<len(data)<=16000 or len(data)%2:raise ValueError('PCM分块格式无效')
        if 0<=sequence<len(self.blocks):
            if self.blocks[sequence]!=data:raise ValueError('同一分块编号的内容不同')
            return {'sequence':sequence,'bytes':self.size,'duplicate':True}
        if self.sealed or sequence!=len(self.blocks) or sequence>=500 or self.size+len(data)>320000:raise ValueError('PCM分块顺序或长度无效')
        with self.audio.open('ab') as stream:stream.write(data)
        self.blocks.append(data);self.size+=len(data)
        return {'sequence':sequence,'bytes':self.size,'duplicate':False}
    def seal(self,wav):
        if self.cancel.is_set():raise ValueError('分块采音会话已过期')
        with wave.open(io.BytesIO(wav),'rb') as stream:data=stream.readframes(stream.getnframes())
        if data!=b''.join(self.blocks):raise ValueError('分块录音与完整录音不一致，未提交识别')
        if not self.sealed:
            target=self.audio.with_suffix('.done');incoming=target.with_suffix('.incoming')
            incoming.write_text(json.dumps({'bytes':len(data)}));os.chmod(incoming,0o600);os.replace(incoming,target)
            self.sealed=True
    def attach(self):self.timer.cancel()
    def wait(self,cancel):
        while not self.done.wait(.05):
            if cancel.is_set():self.cancel.set();raise RuntimeError('分块识别已取消')
        if cancel.is_set() or self.cancel.is_set():raise RuntimeError('分块识别已取消')
        if self.error:raise RuntimeError(self.error)
        return self.result
    def expire(self):
        self.cancel.set()
        self.thread.join(3)
        if not self.thread.is_alive():shutil.rmtree(self.folder,ignore_errors=True)
    def close(self):self.timer.cancel();self.expire()

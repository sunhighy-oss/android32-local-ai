#!/usr/bin/env python3
"""API22 socket transport for the local TTS/media/mic compatibility subset."""
import os,socket,struct,subprocess,sys,threading,uuid,json

def checked_tts_response(body):
    try:value=json.loads(body)
    except (ValueError,UnicodeDecodeError):raise RuntimeError('TTS未返回有效完成状态，请检查语音引擎') from None
    if not isinstance(value,dict) or value.get('status')!='completed' or value.get('error') or type(value.get('utterances')) is not int or value['utterances']<1:
        error=value.get('error','invalid_tts_response') if isinstance(value,dict) else 'invalid_tts_response'
        raise RuntimeError('语音播报未完成：'+str(error))
    return body

def main():
    args=sys.argv[1:]
    if not args or args[0] not in ('TextToSpeech','MediaPlayer','MicRecorder'):raise SystemExit('Unsupported compatibility API')
    input_data=sys.stdin.buffer.read(200001) if args[0]=='TextToSpeech' and 'LIST_AVAILABLE' not in args else b''
    if len(input_data)>200000:raise SystemExit('TTS input exceeds compatibility limit')
    ident=uuid.uuid4().hex
    stopped=threading.Event()
    with socket.socket(socket.AF_UNIX) as outgoing,socket.socket(socket.AF_UNIX) as incoming:
        out_name='y51a-api-out-'+ident;in_name='y51a-api-in-'+ident
        outgoing.bind('\0'+out_name);incoming.bind('\0'+in_name)
        outgoing.listen(1);incoming.listen(1);outgoing.settimeout(15);incoming.settimeout(.5)
        def check(conn):
            uid=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]
            if uid!=os.getuid():raise PermissionError('Unexpected API socket peer')
        def send_input():
            while not stopped.is_set():
                try:conn,_=incoming.accept()
                except socket.timeout:continue
                with conn:
                    check(conn);conn.settimeout(10);conn.sendall(input_data)
                return
        thread=threading.Thread(target=send_input,daemon=True);thread.start()
        env=dict(os.environ);env.pop('LD_LIBRARY_PATH',None);env.pop('LD_PRELOAD',None)
        cmd=['/system/bin/am','broadcast','--user','0','-n','com.termux.api/.TermuxApiReceiver','--es','api_method',args[0],'--es','socket_output',out_name,'--es','socket_input',in_name]+args[1:]
        try:
            p=subprocess.run(cmd,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
            if p.returncode or b'Exception' in p.stdout+p.stderr:raise RuntimeError((p.stdout+p.stderr).decode(errors='replace'))
            conn,_=outgoing.accept()
            with conn:
                check(conn);conn.settimeout(120);count=0;tts_body=[]
                while True:
                    block=conn.recv(8192)
                    if not block:break
                    count+=len(block)
                    if count>2*1024*1024:raise ValueError('API response too large')
                    if args[0]=='TextToSpeech' and 'LIST_AVAILABLE' not in args:tts_body.append(block)
                    else:sys.stdout.buffer.write(block);sys.stdout.buffer.flush()
                if args[0]=='TextToSpeech' and 'LIST_AVAILABLE' not in args:
                    sys.stdout.buffer.write(checked_tts_response(b''.join(tts_body)));sys.stdout.buffer.flush()
        finally:stopped.set()

if __name__=='__main__':main()

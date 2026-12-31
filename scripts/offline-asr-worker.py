#!/usr/bin/env python3
"""Isolated Vosk C-API trial on existing PCM WAVs. No microphone or network API."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import wave
import zipfile

def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()

def unpack_model(archive,destination):
    destination=Path(destination);expected=digest(archive)
    receipt=destination/'model-receipt.json'
    if receipt.exists():
        old=json.loads(receipt.read_text())
        if old.get('archive_sha256')==expected and (destination/'vosk-model-small-cn-0.22/am/final.mdl').is_file() and (destination/'vosk-model-small-cn-0.22/conf/model.conf').is_file():return destination/'vosk-model-small-cn-0.22'
        raise ValueError('已有模型不匹配，保留目录，请使用新的试验目录')
    destination.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        entries=bundle.infolist()
        if sum(item.file_size for item in entries)>400*1024*1024:raise ValueError('模型解压体积异常')
        for item in entries:
            target=(destination/item.filename).resolve()
            if destination.resolve() not in target.parents or not item.filename.startswith('vosk-model-small-cn-0.22/') or (item.external_attr>>16)&0o170000==0o120000:
                raise ValueError('模型压缩包路径或类型异常')
        for item in entries:bundle.extract(item,destination)
    model=destination/'vosk-model-small-cn-0.22'
    if not (model/'am/final.mdl').is_file() or not (model/'conf/model.conf').is_file():raise ValueError('模型不完整')
    receipt.write_text(json.dumps({'archive_sha256':expected})+'\n')
    return model

class VoskTrial:
    def __init__(self,library,model,loader=ctypes.CDLL):
        self.lib=None;self.model=None
        library=Path(library)
        dependency=library.parent/'libc++_shared.so'
        self.dependency=loader(str(dependency),mode=ctypes.RTLD_GLOBAL) if dependency.is_file() else None
        self.lib=loader(str(library))
        signatures={
            'vosk_set_log_level':([ctypes.c_int],None),
            'vosk_model_new':([ctypes.c_char_p],ctypes.c_void_p),
            'vosk_model_free':([ctypes.c_void_p],None),
            'vosk_recognizer_new':([ctypes.c_void_p,ctypes.c_float],ctypes.c_void_p),
            'vosk_recognizer_free':([ctypes.c_void_p],None),
            'vosk_recognizer_accept_waveform':([ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int],ctypes.c_int),
            'vosk_recognizer_result':([ctypes.c_void_p],ctypes.c_char_p),
            'vosk_recognizer_final_result':([ctypes.c_void_p],ctypes.c_char_p),
        }
        for name,(args,result) in signatures.items():
            method=getattr(self.lib,name);method.argtypes=args;method.restype=result
        self.lib.vosk_set_log_level(-1)
        self.model=self.lib.vosk_model_new(str(model).encode())
        if not self.model:raise RuntimeError('Vosk模型加载失败，请保留错误日志')
    def close(self):
        if self.model:self.lib.vosk_model_free(self.model);self.model=None
    def transcribe(self,path):
        started=time.monotonic();recognizer=None;parts=[]
        try:
            with wave.open(str(path),'rb') as audio:
                if audio.getnchannels()!=1 or audio.getsampwidth()!=2 or audio.getcomptype()!='NONE' or audio.getframerate()!=16000:
                    raise ValueError('试验只接受16kHz、单声道、16位PCM WAV，不自动裁切或重采样')
                seconds=audio.getnframes()/audio.getframerate()
                if not 0<seconds<=30:raise ValueError('试验录音须为0至30秒')
                recognizer=self.lib.vosk_recognizer_new(self.model,16000.0)
                if not recognizer:raise RuntimeError('Vosk识别器创建失败')
                while True:
                    data=audio.readframes(4000)
                    if not data:break
                    code=self.lib.vosk_recognizer_accept_waveform(recognizer,data,len(data))
                    if code<0:raise RuntimeError('Vosk处理音频失败')
                    if code:parts.append(json.loads(self.lib.vosk_recognizer_result(recognizer).decode('utf-8')))
                parts.append(json.loads(self.lib.vosk_recognizer_final_result(recognizer).decode('utf-8')))
            raw=' '.join(item.get('text','').strip() for item in parts if item.get('text','').strip())
            # Remove only token separators between Chinese characters; no name substitution.
            text=re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',raw)
            wall=time.monotonic()-started
            return {'text':text,'raw_text':raw,'audio_s':round(seconds,3),'decode_s':round(wall,3),'real_time_factor':round(wall/seconds,3),'segments':parts}
        finally:
            if recognizer:self.lib.vosk_recognizer_free(recognizer)

def transcribe_growing(engine,path):
    """Read only complete PCM frames as they arrive; never reconstruct absent chunks."""
    started=time.monotonic();active=0.0;parts=[];consumed=0;first_before_final=None;first_unix=None
    recognizer=engine.lib.vosk_recognizer_new(engine.model,16000.0)
    if not recognizer:raise RuntimeError('Vosk识别器创建失败')
    path=Path(path);marker=path.with_suffix('.done')
    try:
        with path.open('rb') as stream:
            while True:
                if time.monotonic()-started>40:raise RuntimeError('分块采音未结束或处理超时')
                length=path.stat().st_size
                if length>320000:raise ValueError('PCM分块超过上限')
                available=(length-consumed)//2*2
                data=stream.read(min(8000,available)) if available else b''
                if len(data)%2:
                    stream.seek(-1,1);data=data[:-1]
                if data:
                    if first_before_final is None:
                        first_before_final=not marker.exists();first_unix=time.time()
                    before=time.monotonic();code=engine.lib.vosk_recognizer_accept_waveform(recognizer,data,len(data))
                    if code<0:raise RuntimeError('Vosk处理音频失败')
                    if code:parts.append(json.loads(engine.lib.vosk_recognizer_result(recognizer).decode()))
                    active+=time.monotonic()-before;consumed+=len(data)
                elif marker.exists():
                    expected=json.loads(marker.read_text())['bytes']
                    if type(expected) is not int or expected!=consumed or not 8000<=consumed<=320000:raise ValueError('PCM结束长度不匹配')
                    break
                else:time.sleep(.02)
            before=time.monotonic();parts.append(json.loads(engine.lib.vosk_recognizer_final_result(recognizer).decode()));active+=time.monotonic()-before
        raw=' '.join(item.get('text','').strip() for item in parts if item.get('text','').strip())
        text=re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',raw)
        seconds=consumed/32000
        return {'text':text,'raw_text':raw,'audio_s':round(seconds,3),'decode_s':round(active,3),'stream_wall_s':round(time.monotonic()-started,3),
                'first_decode_before_final':first_before_final,'first_decode_unix_s':first_unix,'pcm_bytes':consumed,'segments':parts,'real_time_factor':round(active/seconds,3)}
    finally:engine.lib.vosk_recognizer_free(recognizer)


def samples(config,limit,selection=None):
    data=Path(config).parent/'data';log=data/'tasks.jsonl'
    rows=[];seen=set()
    if selection is not None:
        for entry in selection[:limit]:
            ident=entry.get('task','');expected=entry.get('audio_sha256','')
            if not re.fullmatch('[0-9a-f]{32}',ident) or not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('复测录音标识或摘要无效')
            path=data/ident/'input.wav'
            if not path.is_file() or digest(path)!=expected:raise ValueError('复测录音缺失或已改变：'+ident)
            rows.append({'task':ident,'audio_path':str(path),'audio_sha256':expected,'previous_asr_text':entry.get('previous_asr_text',''),'reference_text':None})
        if not rows:raise ValueError('复测清单为空')
        return rows
    if not log.exists():raise ValueError('没有已完成任务日志')
    for line in reversed(log.read_text().splitlines()[-400:]):
        try:task=json.loads(line)
        except ValueError:continue
        ident=task.get('id','')
        if not re.fullmatch('[0-9a-f]{32}',ident) or ident in seen or task.get('state')!='succeeded' or task.get('mode') not in ('voice','voice_music'):continue
        seen.add(ident);path=data/ident/'input.wav'
        if path.is_file():rows.append({'task':ident,'audio_path':str(path),'audio_sha256':digest(path),'previous_asr_text':task.get('text',''),'reference_text':None})
        if len(rows)>=limit:break
    if not rows:raise ValueError('没有可用的已完成语音WAV，请先保留一条本地录音任务')
    return rows

def compare_whisper(config,sample,folder):
    config=json.loads(Path(config).read_text());path=sample['audio_path']
    if digest(path)!=sample['audio_sha256']:raise ValueError('对照录音发生变化，不继续比较')
    with wave.open(path,'rb') as audio:
        frames,rate=audio.getnframes(),audio.getframerate()
        needed=(frames*50+rate-1)//rate+64
    ctx=config.get('asr_audio_ctx',0)
    if type(ctx) is not int or ctx not in (0,512,768,1024,1500):raise ValueError('Whisper上下文配置无效')
    if ctx and needed>ctx:ctx=next((value for value in (512,768,1024,1500) if value>=needed),0)
    output=folder/(sample['task']+'-whisper');started=time.monotonic()
    command=[config['whisper_bin'],'-m',config['whisper_model'],'-f',path,'-l','zh','-t',str(config.get('asr_threads') or config.get('threads',4)),'-bs',str(config.get('asr_beam_size') or 5),'-bo',str(config.get('asr_best_of') or 5),'-ac',str(ctx),'-otxt','-of',str(output)]
    result=subprocess.run(command,capture_output=True,text=True,timeout=300)
    (output.with_suffix('.log')).write_text(result.stdout+result.stderr)
    if result.returncode:raise RuntimeError('Whisper对照执行失败，见试验目录日志')
    return {'text':output.with_suffix('.txt').read_text().strip(),'wall_s':round(time.monotonic()-started,3),'audio_ctx':ctx,'includes_process_and_model_loading':True}

def resident(args):
    # stdin carries requests; native stdout is never a result protocol.
    import select
    import sys
    engine=None
    try:
        while select.select([sys.stdin],[],[],120)[0]:
            line=sys.stdin.readline(8193)
            if not line:return
            if len(line)>8192:raise ValueError('常驻请求过长')
            request=json.loads(line);ident=request['id']
            if not re.fullmatch('[0-9a-f]{32}',ident):raise ValueError('常驻会话无效')
            audio=Path(request['audio']).resolve();target=Path(request['output']).resolve()
            root=(Path(args.config).expanduser().resolve().parent/'data').resolve()
            if root not in audio.parents or audio.parent!=target.parent or target.name!='vosk-result.json':raise ValueError('常驻任务路径无效')
            report={'engine':'vosk-android-c-api','model':'vosk-model-small-cn-0.22','samples':[],
                    'resident_request_id':ident,'model_reused':engine is not None,'model_load_s':0.0}
            try:
                if engine is None:
                    started=time.monotonic();engine=VoskTrial(args.library,args.model_dir)
                    report['model_load_s']=round(time.monotonic()-started,3)
                if request.get('growing_pcm') is True:
                    result=transcribe_growing(engine,audio);before=digest(audio)
                else:
                    before=digest(audio);result=engine.transcribe(audio)
                    if digest(audio)!=before:raise ValueError('录音在识别期间发生变化')
                report['samples']=[{'task':audio.parent.name,'audio_path':str(audio),'audio_sha256':before,'vosk':result}]
                report['completed']=True
            except Exception as error:
                report['error']=type(error).__name__+': '+str(error)
                if engine:engine.close();engine=None
            incoming=target.with_name(target.name+'.incoming')
            incoming.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');os.chmod(incoming,0o600);os.replace(incoming,target)
    finally:
        if engine:engine.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resident',action='store_true',help='私有标准输入请求；空闲120秒释放模型并退出')
    parser.add_argument('--library',required=True);parser.add_argument('--model-archive',required=True)
    parser.add_argument('--model-dir',help='已校验并解压的共享模型目录')
    parser.add_argument('--config',required=True);parser.add_argument('--limit',type=int,choices=range(1,6),default=3)
    parser.add_argument('--compare-whisper',action='store_true')
    parser.add_argument('--samples-json',help='复测此前报告中已固定SHA256的录音')
    parser.add_argument('--single-audio',help='后台可选入口：只转写这一段WAV，不执行指令')
    parser.add_argument('--output-dir',help='单条转写诊断目录')
    args=parser.parse_args()
    if args.resident:
        if not args.model_dir:parser.error('resident requires model-dir')
        resident(args);return
    folder=Path(args.output_dir) if args.output_dir else Path(__file__).resolve().parent
    report={'engine':'vosk-android-c-api','model':'vosk-model-small-cn-0.22','microphone_used':False,'live_config_changed':False,'references_verified':False,'samples':[]}
    engine=None
    try:
        model=Path(args.model_dir) if args.model_dir else unpack_model(args.model_archive,folder/'model')
        selection=json.loads(Path(args.samples_json).read_text()) if args.samples_json else None
        source=[{'task':Path(args.single_audio).parent.name,'audio_path':args.single_audio,'audio_sha256':digest(args.single_audio),'reference_text':None}] if args.single_audio else samples(args.config,args.limit,selection)
        started=time.monotonic();engine=VoskTrial(args.library,model)
        report['model_load_s']=round(time.monotonic()-started,3)
        for sample in source:
            sample['vosk']=engine.transcribe(sample['audio_path']);report['samples'].append(sample)
            if digest(sample['audio_path'])!=sample['audio_sha256']:raise ValueError('录音在试验期间发生变化')
            if not args.single_audio:print('Vosk '+sample['task']+': '+sample['vosk']['text']+' / 已加载模型的解码耗时 '+str(sample['vosk']['decode_s'])+'秒',flush=True)
        report['first_result_including_model_load_s']=round(report['model_load_s']+report['samples'][0]['vosk']['decode_s'],3)
        engine.close();engine=None # Do not keep both ASR models resident during the comparison.
        if args.compare_whisper and not args.single_audio:
            for sample in report['samples']:
                sample['whisper']=compare_whisper(args.config,sample,folder)
                print('Whisper '+sample['task']+': '+sample['whisper']['text']+' / 含进程及模型加载 '+str(sample['whisper']['wall_s'])+'秒',flush=True)
        report['completed']=True
    except Exception as error:report['error']=type(error).__name__+': '+str(error);print(report['error'],flush=True)
    finally:
        if engine:engine.close()
        target=folder/('vosk-result.json' if args.single_audio else 'result.json')
        incoming=target.with_name(target.name+'.incoming')
        incoming.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');os.chmod(incoming,0o600);os.replace(incoming,target)
    if args.single_audio:print(json.dumps(report,ensure_ascii=False),flush=True)
    if report.get('error'):raise SystemExit(1)

if __name__=='__main__':main()

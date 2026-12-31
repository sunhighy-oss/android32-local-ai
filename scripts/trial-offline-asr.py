#!/usr/bin/env python3
"""Download an isolated Android Vosk trial and compare existing phone recordings.

Does not install an APK, record, change the assistant configuration or restart it.
First downloads trust the official HTTPS sources; SHA256 receipts pin local reuse.
"""
import argparse
import datetime
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
import urllib.error
from urllib.request import Request,urlopen
import zipfile

ROOT=Path(__file__).resolve().parent.parent
LIB_VERSION='0.3.75'
ARTIFACTS={
    'vosk-android-0.3.75.aar':'https://repo.maven.apache.org/maven2/com/alphacephei/vosk-android/0.3.75/vosk-android-0.3.75.aar',
    'vosk-model-small-cn-0.22.zip':'https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip',
}
# Locked to bytes received from the official HTTPS sources in the first device trial.
# These pins are reproducibility checks, not a publisher-signature assertion.
PINNED_SHA256={
    'vosk-android-0.3.75.aar':'ab2f8b91ac8051561aa325546b35fed9a68b36b8121bac5c6fb927525c4adfad',
    'vosk-model-small-cn-0.22.zip':'3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba',
}

def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()

def abi_for(machine,bits):
    machine=machine.lower()
    if machine in ('aarch64','arm64') and bits==64:return 'arm64-v8a'
    if (machine.startswith('arm') or machine=='aarch64') and bits==32:return 'armeabi-v7a'
    if machine=='x86_64' and bits==64:return 'x86_64'
    if machine in ('x86_64','x86','i686','i386') and bits==32:return 'x86'
    raise ValueError('暂不支持此Python运行架构：'+machine+'/'+str(bits))

def download(url,path,expected=None):
    path=Path(path);receipt=path.with_suffix(path.suffix+'.receipt.json')
    if path.exists():
        if not receipt.exists():raise ValueError('缓存缺少来源收据，保留文件，请先核查：'+str(path))
        old=json.loads(receipt.read_text());actual=digest(path)
        if old.get('url')!=url or old.get('sha256')!=actual or (expected and actual!=expected):raise ValueError('缓存校验不匹配，未覆盖：'+str(path))
        return old
    path.parent.mkdir(parents=True,exist_ok=True)
    partial=path.with_suffix(path.suffix+'.part')
    print('下载官方资源：'+path.name,flush=True)
    try:
        with urlopen(Request(url,headers={'User-Agent':'phone-assistant-offline-asr-trial/1'}),timeout=90) as response,partial.open('wb') as out:
            if not response.url.startswith('https://'):raise ValueError('拒绝非HTTPS下载重定向')
            total=0
            while True:
                chunk=response.read(1024*1024)
                if not chunk:break
                total+=len(chunk)
                if total>250*1024*1024:raise ValueError('下载资源体积超过预期上限')
                out.write(chunk)
        actual=digest(partial)
        if expected and actual!=expected:raise ValueError('指定的SHA256不匹配')
        if not zipfile.is_zipfile(partial):raise ValueError('下载内容不是有效ZIP/AAR')
        partial.replace(path)
        value={'url':url,'sha256':actual,'bytes':path.stat().st_size,'integrity_basis':'explicit_sha256' if expected else 'official_https_first_download_then_local_sha256_pin','publisher_signature_verified':False}
        receipt.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
        return value
    finally:partial.unlink(missing_ok=True)

def android_libraries(archive,abi):
    expected={'arm64-v8a':(2,183),'armeabi-v7a':(1,40),'x86_64':(2,62),'x86':(1,3)}[abi]
    result={}
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            prefix='jni/'+abi+'/'
            if not entry.filename.startswith(prefix):continue
            name=entry.filename[len(prefix):]
            if not re.fullmatch(r'lib[\w+.-]+\.so',name):continue
            if entry.file_size>100*1024*1024:raise ValueError('原生库体积异常')
            data=bundle.read(entry)
            if len(data)<20 or data[:4]!=b'\x7fELF' or data[5]!=1 or (data[4],int.from_bytes(data[18:20],'little'))!=expected:raise ValueError('原生库ELF架构不匹配：'+name)
            result['lib/'+name]=data
    if 'lib/libvosk.so' not in result:raise ValueError('官方AAR未包含所需架构的libvosk.so：'+abi)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--device-config',default='/data/data/com.termux/files/home/phone-assistant-base/smoke/config.json')
    parser.add_argument('--limit',type=int,choices=range(1,6),default=3)
    parser.add_argument('--compare-whisper',action='store_true',help='额外用当前Whisper CLI重跑相同音频，可能需数分钟')
    parser.add_argument('--reuse-report',type=Path,help='固定复测此前报告中的相同录音及摘要')
    parser.add_argument('--model-sha256',help='可选的预先核实模型摘要；默认使用首次官方资源试验后锁定的项目摘要，不代表发布者签名')
    args=parser.parse_args()
    if args.model_sha256 and not re.fullmatch('[0-9a-fA-F]{64}',args.model_sha256):parser.error('模型SHA256须为64位十六进制')
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f');folder=ROOT/'device-results'/('offline-asr-trial-'+stamp);folder.mkdir(mode=0o700)
    report={'serial':args.serial,'microphone_used':False,'live_config_changed':False,'engine_switched':False,'phone_resources_written':False,'steps':[]}
    forward=None
    spec=importlib.util.spec_from_file_location('device_helper',ROOT/'scripts/adb-device.py');helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    def command(label,argv,data=None,timeout=60,check=True):
        result=subprocess.run(argv,input=data,capture_output=True,timeout=timeout)
        (folder/(label+'.stdout')).write_bytes(result.stdout);(folder/(label+'.stderr')).write_bytes(result.stderr)
        report['steps'].append({'step':label,'code':result.returncode});print(label+(': OK' if result.returncode==0 else ': FAILED'),flush=True)
        if check and result.returncode:raise RuntimeError(label+'失败，详见诊断目录日志')
        return result
    def adb(label,*parts,**kwargs):return command(label,['adb','-s',args.serial,*parts],**kwargs)
    def python(label,source,**kwargs):return adb(label,'shell','-T',helper.termux_command(helper.python_command(source)),**kwargs)
    try:
        if adb('device','get-state').stdout.strip()!=b'device':raise RuntimeError('USB未就绪')
        source="import json,platform,struct,shutil; from pathlib import Path; p=Path("+repr(args.device_config)+");c=json.loads(p.read_text());mem=dict(x.split(':',1) for x in Path('/proc/meminfo').read_text().splitlines() if ':' in x);print(json.dumps({'machine':platform.machine(),'bits':struct.calcsize('P')*8,'home':str(Path.home()),'free_bytes':shutil.disk_usage(Path.home()).free,'mem_available_kb':int(mem['MemAvailable'].split()[0]) if 'MemAvailable' in mem else None,'port':c.get('port',8765)}))"
        info=json.loads(python('termux-runtime',source).stdout);report['device_info']=info
        if info['free_bytes']<300*1024*1024:raise RuntimeError('手机可用存储不足300MB，不安装试验资源')
        if info['mem_available_kb'] is not None and info['mem_available_kb']<350*1024:raise RuntimeError('可用内存不足350MB，先结束其他任务；工具不会自动关闭服务')
        port=int(info['port'])
        if not 1024<=port<=65535:raise ValueError('服务端口无效')
        forward=int(adb('forward','forward','tcp:0','tcp:'+str(port)).stdout.strip())
        try:
            with urlopen(Request('http://127.0.0.1:'+str(forward)+'/api/status',headers={'Host':'127.0.0.1:'+str(port)}),timeout=5) as response:state=json.load(response)
        except (OSError,ValueError) as error:report['runtime_status_unavailable']=str(error)[:300];state=None
        if state and (state.get('current_task') is not None or state.get('system_asr_active') or state.get('wake',{}).get('enabled') or any(t.get('state')=='queued' for t in state.get('tasks',[]))):raise RuntimeError('助手正在执行任务或监听，请先在App停止监听并等待任务结束；未修改服务')
        abi=abi_for(info['machine'],info['bits']);report['abi']=abi
        cache=ROOT/'.asr-trial-cache';receipts={}
        for name,url in ARTIFACTS.items():receipts[name]=download(url,cache/name,args.model_sha256.lower() if args.model_sha256 and name.endswith('.zip') else PINNED_SHA256[name])
        report['artifacts']=receipts
        libs=android_libraries(cache/'vosk-android-0.3.75.aar',abi)
        manifest={name:hashlib.sha256(value).hexdigest() for name,value in libs.items()}
        manifest['model.zip']=receipts['vosk-model-small-cn-0.22.zip']['sha256']
        resource_id=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()[:16]
        resource=info['home']+'/.phone-assistant/asr-resources/vosk-'+resource_id
        trial=info['home']+'/.phone-assistant/asr-trials/'+stamp
        report['device_resource_dir']=resource;report['device_trial_dir']=trial
        check_source="import json,hashlib;from pathlib import Path;p=Path("+repr(resource)+");m="+repr(manifest)+";print(json.dumps({'valid':all((p/k).is_file() and hashlib.sha256((p/k).read_bytes()).hexdigest()==v for k,v in m.items())}))"
        cached=json.loads(python('resource-cache',check_source).stdout)['valid']
        if not cached:
            packed=io.BytesIO()
            with tarfile.open(fileobj=packed,mode='w:gz') as bundle:
                for name,value in libs.items():
                    entry=tarfile.TarInfo(name);entry.size=len(value);entry.mode=0o600;bundle.addfile(entry,io.BytesIO(value))
                bundle.add(cache/'vosk-model-small-cn-0.22.zip',arcname='model.zip',recursive=False)
            adb('upload-resources','shell','-T',helper.termux_command('mkdir -p '+shlex.quote(resource)+' && chmod 700 '+shlex.quote(resource)+' && tar -xz -C '+shlex.quote(resource)),data=packed.getvalue(),timeout=180)
            report['phone_resources_written']=True
            if not json.loads(python('verify-resources',check_source).stdout)['valid']:raise RuntimeError('手机资源哈希校验失败，不执行')
        worker=(ROOT/'scripts/offline-asr-worker.py').read_bytes()
        payload={'offline-asr-worker.py':worker}
        if args.reuse_report:
            previous=json.loads(args.reuse_report.read_text());selection=previous.get('benchmark',{}).get('samples',[])
            if not selection:raise ValueError('旧报告没有复测录音清单')
            if previous.get('serial')!=args.serial:raise ValueError('旧报告设备序列号不匹配')
            payload['sample-selection.json']=json.dumps(selection[:args.limit],ensure_ascii=False).encode()
            report['reused_sample_report']=str(args.reuse_report)
        packed=io.BytesIO()
        with tarfile.open(fileobj=packed,mode='w:gz') as bundle:
            for name,value in payload.items():
                entry=tarfile.TarInfo(name);entry.size=len(value);entry.mode=0o600;bundle.addfile(entry,io.BytesIO(value))
        adb('upload-worker','shell','-T',helper.termux_command('mkdir -p '+shlex.quote(trial)+' && chmod 700 '+shlex.quote(trial)+' && tar -xz -C '+shlex.quote(trial)),data=packed.getvalue())
        # Model lives in a content-addressed cache; each report stays in its own trial.
        setup="import importlib.util;from pathlib import Path;p=Path("+repr(trial+'/offline-asr-worker.py')+");s=importlib.util.spec_from_file_location('worker',p);w=importlib.util.module_from_spec(s);s.loader.exec_module(w);w.unpack_model("+repr(resource+'/model.zip')+","+repr(resource+'/model')+")"
        python('unpack-model',setup,timeout=180)
        argv=['python',trial+'/offline-asr-worker.py','--library',resource+'/lib/libvosk.so','--model-archive',resource+'/model.zip','--config',args.device_config,'--limit',str(args.limit)]
        if args.compare_whisper:argv.append('--compare-whisper')
        if args.reuse_report:argv.extend(['--samples-json',trial+'/sample-selection.json'])
        # Worker shares the verified, already-extracted model rather than duplicating it.
        argv.extend(['--model-dir',resource+'/model/vosk-model-small-cn-0.22'])
        print('读取已有录音开始试验；不录音、不切换现有引擎。',flush=True)
        result=adb('benchmark','shell','-T',helper.termux_command(shlex.join(argv)),timeout=900,check=False)
        print(result.stdout.decode('utf-8','replace'),flush=True)
        raw=adb('collect-result','exec-out','run-as','com.termux','/system/bin/cat',trial+'/result.json',check=False)
        try:report['benchmark']=json.loads(raw.stdout)
        except ValueError:raise RuntimeError('没有取得有效试验结果，可能是原生库加载/系统终止，见benchmark.stderr')
        if result.returncode or report['benchmark'].get('error'):raise RuntimeError(report['benchmark'].get('error','试验进程失败'))
        report['completed']=True
        print('试验完成；没有人工正确文本，不能据此宣称准确率提高。',flush=True)
    except Exception as error:report['error']=str(error);print('试验未完成：'+str(error),flush=True)
    finally:
        if forward is not None:
            try:adb('remove-forward','forward','--remove','tcp:'+str(forward),check=False)
            except Exception as error:report['forward_cleanup_error']=str(error)
        path=folder/'report.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)
        print('报告：'+str(path),flush=True)
    if report.get('error'):raise SystemExit(1)

if __name__=='__main__':main()

#!/usr/bin/env python3
"""Read-only phone diagnostics and recovery of the original generated cue assets.

Run in a normal/ADB-authorized terminal. Does not update phone code/config, start
recording, install packages, or generate any new audio. Local reports are private.
"""
import argparse,datetime,hashlib,importlib.util,json,os,re,subprocess,sys,wave
from pathlib import Path,PurePosixPath
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parent.parent

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--serial',required=True)
    parser.add_argument('--device-config',default='/data/data/com.termux/files/home/phone-assistant-base/smoke/config.json')
    parser.add_argument('--skip-sound',action='store_true');args=parser.parse_args()
    folder=ROOT/'device-results'/('asr-prepare-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'));folder.mkdir(mode=0o700)
    report={'serial':args.serial,'phone_modified':False,'new_audio_generated':False,'errors':[],'audio_files':[]};forward=None
    def command(label,argv):
        p=subprocess.run([str(x) for x in argv],capture_output=True,timeout=90)
        (folder/(label+'.stdout')).write_bytes(p.stdout);(folder/(label+'.stderr')).write_bytes(p.stderr)
        return p
    try:
        if not args.skip_sound:
            try:
                request_file=Path('/private/tmp/phone-asr-sound-download.json');request=json.loads(request_file.read_text())
                source=ROOT/'assets/audio/source';source.mkdir(parents=True,exist_ok=True,mode=0o700)
                receipt_file=source/'download-receipt.json';receipt=json.loads(receipt_file.read_text()) if receipt_file.exists() else {}
                for link in request['links']:
                    name=link['name'];target=source/name
                    if target.exists():
                        if target.stat().st_size!=link['size'] or receipt.get(name,{}).get('sha256')!=digest(target):raise ValueError('已有同名素材但无法核验，请保留文件并反馈')
                    else:
                        # The official helper gets the signed link on a nonterminal stdin pipe.
                        # Never place it in commands, console output, or public source files.
                        p=subprocess.run([sys.executable,'-I',request['helper']],input=(json.dumps(link)+'\n').encode(),cwd=source,capture_output=True,timeout=75)
                        if p.returncode or not target.is_file() or target.stat().st_size!=link['size']:raise ValueError('原提示音文件下载未成功；请反馈，不要重新生成')
                        receipt[name]={'sha256':digest(target),'bytes':target.stat().st_size}
                        receipt_file.write_text(json.dumps(receipt,indent=2)+'\n');receipt_file.chmod(0o600)
                    if link['mimeType']=='audio/wav':
                        with wave.open(str(target),'rb') as audio:report['sound_source']={'file':str(target.relative_to(ROOT)),'seconds':audio.getnframes()/audio.getframerate(),'channels':audio.getnchannels(),'rate':audio.getframerate(),'sha256':digest(target)}
                report['sound_files_saved']=True;request_file.unlink()
                print('原提示音WAV和配套续接文件已保存；尚未裁切或启用。',flush=True)
            except Exception:
                report['sound_files_saved']=False;report['errors'].append('提示音传输未完成（可能凭据已过期或网络受限）；不重复生成。')
                print('提示音暂未取回，继续读取手机诊断。',flush=True)
        p=command('adb-start',['adb','start-server'])
        if p.returncode:raise RuntimeError('当前终端无法启动ADB')
        p=command('device',['adb','-s',args.serial,'get-state'])
        if p.returncode or p.stdout.strip()!=b'device':raise RuntimeError('USB设备未就绪，请检查手机授权和序列号')
        for label,parts in [('android',['getprop','ro.build.version.release']),('recognizer',['settings','get','secure','voice_recognition_service']),('ime',['settings','get','secure','default_input_method'])]:
            p=command(label,['adb','-s',args.serial,'shell',*parts]);report[label]=p.stdout.decode('utf-8','replace').strip()
        spec=importlib.util.spec_from_file_location('device_helper',ROOT/'scripts/adb-device.py');helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        source_code='''import json,subprocess
from pathlib import Path
p=Path(CONFIG);c=json.loads(p.read_text());data=p.parent/'data'
keys=['port','backend','whisper_bin','whisper_model','asr_mode','asr_url','asr_threads','threads','asr_audio_ctx','asr_beam_size','asr_best_of','record_seconds','wake_enabled','record_start_sound','record_stop_sound']
r={'config_path':str(p),'config':{k:c.get(k) for k in keys},'voice_tasks':[]}
model=c.get('whisper_model')
if isinstance(model,str) and Path(model).expanduser().is_file():
    s=Path(model).expanduser().stat();r['whisper_model_stat']={'bytes':s.st_size,'mtime':s.st_mtime}
log=data/'tasks.jsonl'
if log.exists():
    for line in log.read_text().splitlines()[-40:]:
        try:t=json.loads(line)
        except ValueError:continue
        if t.get('mode') in ('voice','voice_music','wake_text','music_retry'):
            r['voice_tasks'].append({k:t.get(k) for k in ['id','mode','state','text','error','timings','capture_id','created']})
    r['voice_tasks']=r['voice_tasks'][-10:]
exe=c.get('whisper_bin')
if exe:
    try:
        h=subprocess.run([exe,'--help'],capture_output=True,text=True,timeout=15);r['whisper_help']=(h.stdout+h.stderr)[:14000]
    except Exception as e:r['whisper_help_error']=type(e).__name__
print(json.dumps(r,ensure_ascii=False))
'''.replace('CONFIG',repr(args.device_config))
        p=command('termux-info',['adb','-s',args.serial,'shell','-T',helper.termux_command(helper.python_command(source_code))])
        if p.returncode:raise RuntimeError('无法读取Termux配置，详见本地报告')
        info=json.loads(p.stdout);report['device_info']=info
        port=int(info['config'].get('port') or 8765)
        if not 1<=port<=65535:raise ValueError('配置中的端口无效')
        p=command('forward',['adb','-s',args.serial,'forward','tcp:0','tcp:'+str(port)])
        if not p.returncode:
            forward=int(p.stdout.strip())
            try:
                with urlopen(Request('http://127.0.0.1:'+str(forward)+'/api/status',headers={'Host':'127.0.0.1:'+str(port)}),timeout=10) as r:report['runtime_status']=json.load(r)
            except Exception:report['errors'].append('后台HTTP当前不可用；配置和录音仍继续读取。')
        data=PurePosixPath(args.device_config).parent/'data';candidates=[]
        for task in info.get('voice_tasks',[]):
            ident=task.get('id','')
            if re.fullmatch('[0-9a-f]{32}',ident or '') and task.get('mode') in ('voice','voice_music','music_retry'):candidates.append((ident,data/ident/'input.wav'))
        candidates=candidates[-5:]+[('legacy-wake-unbound',data/'wake-audio'/'input.wav')]
        for label,remote in candidates:
            p=command('audio-'+label,['adb','-s',args.serial,'exec-out','run-as','com.termux','/system/bin/cat',str(remote)])
            if p.returncode:continue
            if p.stdout[:4]!=b'RIFF' or p.stdout[8:12]!=b'WAVE':
                report['errors'].append(label+'文件不存在或不是WAV，不作为音频样本。');continue
            target=folder/(label+'.wav');target.write_bytes(p.stdout);target.chmod(0o600)
            try:
                with wave.open(str(target),'rb') as audio:report['audio_files'].append({'file':target.name,'seconds':audio.getnframes()/audio.getframerate(),'rate':audio.getframerate(),'channels':audio.getnchannels(),'bound_to_task':label!='legacy-wake-unbound'})
            except (wave.Error,EOFError):report['errors'].append(label+'音频不完整，不能作为准确率样本。')
        report['phone_diagnostics_collected']=True
        print('手机配置、识别工具参数和可取得的近期录音已保存；没有修改手机。',flush=True)
    except Exception as error:report['errors'].append(str(error));print('准备过程未全部完成：'+str(error),flush=True)
    finally:
        if forward is not None:command('remove-forward',['adb','-s',args.serial,'forward','--remove','tcp:'+str(forward)])
        target=folder/'report.json';target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');target.chmod(0o600)
        print('准备报告：'+str(target),flush=True)
    return 0 if report.get('phone_diagnostics_collected') and (args.skip_sound or report.get('sound_files_saved')) else 1
if __name__=='__main__':raise SystemExit(main())

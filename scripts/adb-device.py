#!/usr/bin/env python3
"""ADB deployment with explicit device selection and isolated release directories."""
import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
ENV = ('export PREFIX=/data/data/com.termux/files/usr '
       'HOME=/data/data/com.termux/files/home '
       'TMPDIR=/data/data/com.termux/files/usr/tmp '
       'PATH=/data/data/com.termux/files/usr/bin:/system/bin '
       'LD_LIBRARY_PATH=/data/data/com.termux/files/usr/lib; ')


def python_command(source):
    return 'python -c ' + shlex.quote(source)


def termux_command(script):
    return 'run-as com.termux /system/bin/sh -c ' + shlex.quote(ENV + script)

def store_voice_diagnostics(report,raw):
    try:
        value=json.loads(raw)
        if not isinstance(value,dict):raise ValueError('诊断结果不是JSON对象')
        report['voice_diagnostics']=value
    except (ValueError,UnicodeError) as error:report['voice_diagnostics_error']=str(error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--update-music','--update-services',dest='update_music',action='store_true',help='更新助手后台、网页和启动工具，保留模型与配置，不启动后台')
    parser.add_argument('--trial-context', type=int, choices=[0,512,768], help='备份并更新 core.py，设置试用窗口及启用播报；需在手机重启后台')
    parser.add_argument('--device-project', help='要更新的手机项目绝对路径')
    parser.add_argument('--capabilities-report',action='store_true',help='通过 USB 查询相机命令和 OCR 数据状态，不拍照')
    parser.add_argument('--voice-report', action='store_true', help='读取最近语音任务、耗时与配置，不执行录音或修改配置')
    parser.add_argument('--device-config', help='手机上的当前 config.json 绝对路径')
    parser.add_argument('--verify-running', action='store_true', help='通过 USB 转发验证从 Termux 应用启动的 18765 测试服务')
    parser.add_argument('--deploy', action='store_true', help='上传独立版本并运行单元测试，不自动安装软件包')
    parser.add_argument('--smoke', action='store_true', help='部署后启动独立端口的测试后台，完成 HTTP 检查后停止')
    parser.add_argument('--capture-cues',action='store_true',help='更新时上传并启用已准备的录音起止提示音')
    args = parser.parse_args()
    if args.capture_cues and not args.update_music:parser.error('--capture-cues 需要 --update-services')
    if args.capabilities_report:args.verify_running=True
    if args.trial_context is not None or args.update_music:
        if not args.device_project or not args.device_config:
            parser.error('更新需要 --device-project 和 --device-config')
        if args.deploy or args.smoke or args.verify_running or args.voice_report:
            parser.error('试用更新不与其他部署/验证动作混用')
    if args.voice_report:
        args.verify_running = True
        if not args.device_config:
            parser.error('--voice-report 需要 --device-config')
    if args.verify_running and (args.deploy or args.smoke):
        parser.error('--verify-running 不与部署参数混用')
    if args.smoke and not args.deploy:
        parser.error('--smoke 需要 --deploy')
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    report = {'serial': args.serial, 'time': stamp, 'steps': [], 'passed': False}
    out = ROOT / 'device-results'
    out.mkdir(exist_ok=True)

    def command(label, argv, data=None, check=True, timeout=60):
        result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        record = {'step': label, 'code': result.returncode,
                  'stdout': result.stdout.decode('utf-8', 'replace')[-16000:],
                  'stderr': result.stderr.decode('utf-8', 'replace')[-8000:]}
        report['steps'].append(record)
        print(label + ': ' + ('OK' if result.returncode == 0 else 'FAILED'), flush=True)
        if check and result.returncode:
            raise RuntimeError(record['stderr'] or record['stdout'])
        return result

    def adb(label, *parts, **kwargs):
        return command(label, ['adb', '-s', args.serial] + list(parts), **kwargs)

    def termux(label, script, **kwargs):
        return adb(label, 'shell', '-T', termux_command(script), **kwargs)

    try:
        adb('device', 'get-state')
        adb('android', 'shell', 'getprop ro.product.model; getprop ro.build.version.release; getprop ro.product.cpu.abilist')
        # run-as only works with a debuggable Termux package. Fail clearly otherwise.
        termux('termux-access', 'id; test -d "$PREFIX"')
        termux('python', 'python --version && ' + python_command("import json,ssl,sqlite3; print('base modules OK')"))
        termux('packages', 'dpkg --audit; command -v ffmpeg; command -v mpv', check=False)
        if args.trial_context is not None or args.update_music:
            import hashlib, io, tarfile
            names=['assistant/__init__.py','assistant/core.py','assistant/maintenance.py','assistant/diagnostics.py','assistant/media.py','assistant/server.py','assistant/selection.py','assistant/wake.py','assistant/config.py','assistant/control.py','assistant/imaging.py','assistant/reading.py','assistant/reader_navigation.py','assistant/vision.py','assistant/request.py','assistant/pcm.py','assistant/vosk_runtime.py','assistant/streaming.py','assistant/response_stream.py','assistant/reply_policy.py','assistant/reply_focus.py',
                   'web/index.html','web/app.js','web/style.css','requirements.txt','scripts/offline-asr-worker.py','scripts/install-text-support.sh','scripts/setup-startup.py','scripts/install-ocr-data.py','scripts/doctor.py','scripts/observe-health.py','scripts/maintain-local.py','scripts/install-reading-support.sh','scripts/setup-reader-vision.sh','scripts/install-vision.py','scripts/dependencies.py','dependencies.json']
            if args.capture_cues:names.extend(['assets/audio/record-start.wav','assets/audio/record-stop.wav'])
            payload={name:(ROOT/name).read_bytes() for name in names}
            payload['manifest.json']=json.dumps({name:hashlib.sha256(data).hexdigest() for name,data in payload.items()}).encode()
            payload['apply-update.py']=(ROOT/'scripts/apply-update.py').read_bytes()
            packed=io.BytesIO()
            with tarfile.open(fileobj=packed,mode='w:gz') as archive:
                for name,data in payload.items():
                    entry=tarfile.TarInfo(name);entry.size=len(data);entry.mode=0o600
                    archive.addfile(entry,io.BytesIO(data))
            staging='/data/data/com.termux/files/home/.phone-assistant-staging/'+stamp
            termux('upload-update', 'mkdir -p '+shlex.quote(staging)+' && tar -xz -C '+shlex.quote(staging),data=packed.getvalue())
            argv=['python',staging+'/apply-update.py','--project',args.device_project,'--config',args.device_config]
            if args.capture_cues:argv.append('--capture-cues')
            if args.trial_context is not None:
                argv.extend(['--context',str(args.trial_context)])
            result=termux('apply-update',' '.join(shlex.quote(part) for part in argv))
            print(result.stdout.decode('utf-8','replace'))
        if args.deploy:
            command('package', [sys.executable, str(ROOT / 'scripts/package.py')])
            archive = ROOT / 'dist/phone-assistant-0.1.0-source.tar.gz'
            release = '/data/data/com.termux/files/home/phone-assistant-releases/' + stamp
            termux('upload', 'mkdir -p ' + shlex.quote(release) + ' && tar -xz -C ' + shlex.quote(release), data=archive.read_bytes())
            project = release + '/phone-assistant'
            report['release'] = project
            termux('unit-tests', 'cd ' + shlex.quote(project) + ' && python -m unittest discover -s tests -v', timeout=180)
            if args.smoke:
                config = release + '/smoke/config.json'
                env = 'export ASSISTANT_CONFIG=' + shlex.quote(config) + '; cd ' + shlex.quote(project) + '; '
                setup = "from assistant.config import load; from pathlib import Path; import json; p=Path(" + repr(config) + "); c=load(p); c.pop('data_dir',None); c.update(port=18765,speak=False); p.write_text(json.dumps(c))"
                try:
                    termux('test-config', env + python_command(setup))
                    termux('start-test-server', env + 'bash scripts/service.sh start')
                    probe = "import json; from urllib.request import urlopen; b='http://127.0.0.1:18765'; h=json.load(urlopen(b+'/api/health')); assert h['service']=='phone-assistant'; assert b'<!doctype html>' in urlopen(b+'/').read(); print('HTTP health and web assets OK')"
                    termux('http-smoke', python_command(probe))
                except Exception:
                    try:
                        log = termux('server-log', 'tail -n 100 ' + shlex.quote(release + '/smoke/data/server.log'), check=False)
                        print(log.stdout.decode('utf-8', 'replace'), flush=True)
                        adb('app-groups', 'shell', 'run-as com.termux id', check=False)
                    except Exception as log_error:
                        report['log_error'] = str(log_error)
                    raise
                finally:
                    termux('stop-test-server', env + 'bash scripts/service.sh stop', check=False)
        if args.verify_running:
            forward = adb('usb-forward', 'forward', 'tcp:0', 'tcp:18765')
            local_port = int(forward.stdout.decode().strip())
            try:
                base = 'http://127.0.0.1:' + str(local_port)
                for path in ['/api/health', '/']:
                    request = Request(base + path, headers={'Host': '127.0.0.1:18765'})
                    with urlopen(request, timeout=10) as response:
                        body = response.read()
                    if path == '/api/health':
                        if json.loads(body).get('service') != 'phone-assistant':
                            raise RuntimeError('服务标识不匹配')
                    elif b'<!doctype html>' not in body:
                        raise RuntimeError('网页资源不匹配')
                if args.voice_report:
                    import xml.etree.ElementTree as ET
                    native=adb('native-speech-diagnostic','exec-out','run-as','local.phone.assistant','/system/bin/cat','/data/data/local.phone.assistant/shared_prefs/native_speech_diagnostic.xml',check=False)
                    try:
                        prefs=ET.fromstring(native.stdout)
                        report['native_speech_diagnostic']={item.get('name'):item.get('value',item.text or '') for item in prefs}
                    except ET.ParseError:report['native_speech_diagnostic']={'available':False}
                    print('原生语音服务诊断：'+json.dumps(report['native_speech_diagnostic'],ensure_ascii=False,indent=2))
                    for label,prefs in [('pcm_capture_diagnostic','pcm_capture_diagnostic'),('termux_vosk_latency','termux_vosk_latency')]:
                        data=adb(label,'exec-out','run-as','local.phone.assistant','/system/bin/cat','/data/data/local.phone.assistant/shared_prefs/'+prefs+'.xml',check=False)
                        try:
                            tree=ET.fromstring(data.stdout);report[label]={item.get('name'):item.get('value',item.text or '') for item in tree}
                        except ET.ParseError:report[label]={'available':False}
                    speech_activity=adb('system-speech-activity','shell','cmd','package','resolve-activity','--brief','-a','android.speech.action.RECOGNIZE_SPEECH',check=False)
                    report['system_speech_activity']=speech_activity.stdout.decode('utf-8','replace').strip()
                    audio_state=adb('android-audio-state','shell','dumpsys','audio',check=False)
                    report['android_audio_state']=audio_state.stdout.decode('utf-8','replace')
                    request = Request(base + '/api/status', headers={'Host': '127.0.0.1:18765'})
                    with urlopen(request, timeout=10) as response:
                        status = json.load(response)
                    report['wake']=status.get('wake',{})
                    report['system_asr_active']=status.get('system_asr_active')
                    report['asr_session_recovery']=status.get('asr_session_recovery')
                    report['vosk_preview_ready']=status.get('vosk_preview_ready')
                    report['stream_reply_supported']=status.get('stream_reply_supported')
                    report['reply_focus_supported']=status.get('reply_focus_supported')
                    report['llm_preparation']=status.get('llm_preparation')
                    report['recent_tasks']=status.get('tasks',[])
                    report['wake_ui_present']=b'id="wake-start"' in body
                    print('网页包含唤醒控件：'+str(report['wake_ui_present']))
                    print('唤醒状态：'+json.dumps(report['wake'],ensure_ascii=False))
                    tasks = status.get('tasks', [])[-5:]
                    report['voice_tasks'] = tasks
                    print('最近任务：' + json.dumps(tasks, ensure_ascii=False, indent=2))
                    source = """import json,wave
from pathlib import Path
p=Path(CONFIG_PATH)
c=json.loads(p.read_text())
keys=['port','speak','backend','asr_mode','asr_threads','threads','record_seconds','whisper_model','llm_url','wake_enabled','wake_aliases','asr_audio_ctx','asr_beam_size','asr_best_of','record_start_sound','record_stop_sound','vosk_library','vosk_model','vosk_model_archive','vosk_pcm_resident','llm_prewarm','stream_compact_prompt']
r={'config_path':str(p),'settings':{k:c.get(k) for k in keys},'audio':[],'task_captures':[]}
for key in ('record_start_sound','record_stop_sound'):
    value=c.get(key)
    if value:
        cue=Path(value)
        item={'path':str(cue),'exists':cue.is_file()}
        if cue.is_file():
            with wave.open(str(cue),'rb') as w:item.update(seconds=w.getnframes()/w.getframerate(),channels=w.getnchannels(),rate=w.getframerate())
        r[key]=item
log=p.parent/'data/tasks.jsonl'
serverlog=p.parent/'data/server.log'
if serverlog.exists():
    with serverlog.open('rb') as stream:
        stream.seek(max(0,serverlog.stat().st_size-12000))
        r['server_log_tail']=stream.read().decode('utf-8','replace')
for name in ('llama.log','llm.log','llama-server.log'):
    model_log=p.parent/'data'/name
    if model_log.is_file():
        with model_log.open('rb') as stream:
            stream.seek(max(0,model_log.stat().st_size-16000))
            r.setdefault('model_log_tails',{})[name]=stream.read().decode('utf-8','replace')
r['llm_processes']=[]
try:
    r['system_memory']={line.partition(':')[0]:line.partition(':')[2].strip() for line in Path('/proc/meminfo').read_text().splitlines() if line.partition(':')[0] in ('MemTotal','MemAvailable')}
except OSError:pass
try:process_entries=list(Path('/proc').iterdir())
except OSError as error:
    process_entries=[];r['llm_process_error']=str(error)
for entry in process_entries:
    if not entry.name.isdigit():continue
    try:
        argv=(entry/'cmdline').read_bytes().split(bytes([0]))
        if not argv or Path(argv[0].decode('utf-8','replace')).name!='llama-server':continue
        item={'pid':entry.name,'runtime_flags':{}}
        for index,arg in enumerate(argv[:-1]):
            key=arg.decode('utf-8','replace');value=argv[index+1].decode('utf-8','replace')
            if key in ('-t','-tb','-c','-b','-ub','-np','--threads','--threads-batch','--ctx-size','--batch-size','--ubatch-size','--parallel') and value.isdigit():item['runtime_flags'][key]=value
        for line in (entry/'status').read_text().splitlines():
            key,_,value=line.partition(':')
            if key in ('State','Threads','VmRSS','VmSize'):item[key]=value.strip()
        r['llm_processes'].append(item)
    except (OSError,ValueError):pass
if log.exists():
    lines=log.read_text().splitlines()[-20:]
    r['recent_completed_tasks']=[json.loads(line) for line in lines]
for task_id in TASK_IDS:
    if len(task_id)!=32 or any(x not in '0123456789abcdef' for x in task_id): continue
    f=p.parent/'data'/task_id/'input.wav'
    trace=f.parent/'capture.json'
    if trace.exists():
        item=json.loads(trace.read_text());item['task']=task_id
        request=f.parent/'asr-request.json'
        if request.exists():item['effective_asr_request']=json.loads(request.read_text())
        r['task_captures'].append(item)
    vosk=f.parent/'vosk-result.json'
    if vosk.exists():
        if 'vosk_results' not in r:r['vosk_results']=[]
        r['vosk_results'].append({'task':task_id,'report':json.loads(vosk.read_text())})
    if f.exists():
        with wave.open(str(f),'rb') as w:
            r['audio'].append({'task':task_id,'seconds':round(w.getnframes()/w.getframerate(),3),'rate':w.getframerate(),'channels':w.getnchannels(),'bytes':f.stat().st_size})
traces=p.parent/'data'/'wake-recordings'
r['wake_captures']=[]
if traces.exists():
    for trace in sorted(traces.glob('*/capture.json'),key=lambda f:f.stat().st_mtime)[-5:]:
        item=json.loads(trace.read_text());request=trace.parent/'asr-request.json'
        if request.exists():item['effective_asr_request']=json.loads(request.read_text())
        r['wake_captures'].append(item)
print(json.dumps(r,ensure_ascii=False,indent=2))
""".replace('CONFIG_PATH', repr(args.device_config)).replace('TASK_IDS', repr([t['id'] for t in status.get('tasks',[]) if t.get('mode') in ('voice','voice_music','voice_pcm')][-10:]))
                    diagnostic = termux('voice-config-audio', python_command(source), check=False)
                    store_voice_diagnostics(report,diagnostic.stdout)
                    print(diagnostic.stdout.decode('utf-8','replace'))
                if args.capabilities_report:
                    request=Request(base+'/api/capabilities',headers={'Host':'127.0.0.1:18765'})
                    with urlopen(request,timeout=15) as response:report['capabilities']=json.load(response)
                    print('拍照/OCR 环境：'+json.dumps(report['capabilities'],ensure_ascii=False,indent=2))
                report['steps'].append({'step': 'usb-http-smoke', 'code': 0})
                print('usb-http-smoke: OK')
            finally:
                adb('remove-usb-forward', 'forward', '--remove', 'tcp:' + str(local_port), check=False)
        report['passed'] = True
    except Exception as error:
        report['error'] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        target = out / ('adb-' + stamp + '.json')
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        os.chmod(str(target), 0o600)
        print('报告：' + str(target))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())

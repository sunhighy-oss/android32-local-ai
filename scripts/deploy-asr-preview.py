#!/usr/bin/env python3
"""Deploy the checked ASR preview from a normal/ADB-authorized terminal.

Back up diagnostics first; never clear app data or download models. UI restart
only taps this app's own labelled buttons. Voice accuracy needs human speech.
"""
import argparse,datetime,hashlib,importlib.util,json,os,re,subprocess,time
import xml.etree.ElementTree as ET
from pathlib import Path,PurePosixPath
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parent.parent
PACKAGE='local.phone.assistant'
LIVE='/data/data/com.termux/files/home/phone-assistant-base'

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--device-project',default=LIVE+'/phone-assistant')
    parser.add_argument('--device-config',default=LIVE+'/smoke/config.json')
    parser.add_argument('--collect-only',action='store_true')
    parser.add_argument('--manual-restart',action='store_true')
    parser.add_argument('--repair-termux',action='store_true',help='备份启用Termux外部命令，仅授予助手RUN_COMMAND权限')
    parser.add_argument('--vosk-preview-report',type=Path,help='根据同机成功试验报告配置可选Vosk入口，保持全局引擎不变')
    args=parser.parse_args()
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder=ROOT/'device-results'/('asr-deploy-'+stamp);folder.mkdir(mode=0o700)
    report={'serial':args.serial,'steps':[],'phone_deployed':False,'http_verified':False,'voice_accuracy_verified':False,'cue_audio_verified':False}
    forward=None;wake_before=None;updated=False
    def command(label,argv,check=True):
        p=subprocess.run([str(x) for x in argv],capture_output=True,timeout=180)
        (folder/(label+'.stdout')).write_bytes(p.stdout);(folder/(label+'.stderr')).write_bytes(p.stderr)
        report['steps'].append({'step':label,'exit_code':p.returncode})
        print(label+(': OK' if p.returncode==0 else ': FAILED'),flush=True)
        if check and p.returncode:raise RuntimeError(label+'失败，请查看'+str(folder))
        return p
    def adb(label,*parts,**kwargs):return command(label,['adb','-s',args.serial,*parts],**kwargs)
    def request(path,data=None):
        headers={'Host':'127.0.0.1:18765'}
        if data is not None:
            headers['X-Assistant-Token']=request('/api/bootstrap')['token'];headers['Content-Type']='application/json'
        body=None if data is None else json.dumps(data).encode()
        with urlopen(Request('http://127.0.0.1:'+str(forward)+path,data=body,headers=headers),timeout=10) as r:return json.load(r)
    def tree():
        adb('ui-dump','shell','uiautomator','dump','/data/local/tmp/phone-asr-ui.xml')
        xml=adb('ui-read','shell','cat','/data/local/tmp/phone-asr-ui.xml').stdout
        return ET.fromstring(xml)
    def tap(label):
        for node in tree().iter('node'):
            if node.get('package')==PACKAGE and node.get('text')==label and node.get('clickable')=='true':
                bounds=list(map(int,re.findall(r'\d+',node.get('bounds',''))))
                if len(bounds)==4 and bounds[2]>bounds[0] and bounds[3]>bounds[1]:
                    adb('tap-'+('settings' if label=='设置' else 'restart'),'shell','input','tap',str((bounds[0]+bounds[2])//2),str((bounds[1]+bounds[3])//2));time.sleep(.6);return True
        return False
    try:
        apk=ROOT/'dist/phone-assistant-asr-preview.apk';meta=json.loads(apk.with_suffix('.json').read_text())
        if digest(apk)!=meta['apk_sha256']:raise ValueError('APK校验不匹配，请重新离线构建')
        for path,value in meta['source_sha256'].items():
            if digest(ROOT/path)!=value:raise ValueError('源码已变化，请重新构建APK：'+path)
        cue_validation=json.loads((ROOT/'assets/audio/validation.json').read_text())
        for name,item in cue_validation['measurements'].items():
            if digest(ROOT/'assets/audio'/name)!=item['sha256']:raise ValueError('提示音校验失败：'+name)
        command('adb-server',['adb','start-server'])
        if adb('device','get-state').stdout.strip()!=b'device':raise RuntimeError('USB设备未就绪')
        adb('android','shell','getprop','ro.build.version.release')
        for label,key in [('system-recognizer','voice_recognition_service'),('input-method','default_input_method')]:
            adb(label,'shell','settings','get','secure',key,check=False)
        baseline=command('before-voice',[os.sys.executable,ROOT/'scripts/adb-device.py','--serial',args.serial,'--voice-report','--device-config',args.device_config])
        matches=re.findall(r'报告：([^\r\n]+)',baseline.stdout.decode('utf-8','replace'))
        if not matches:raise RuntimeError('缺少更新前报告')
        old=json.loads(Path(matches[-1].strip()).read_text());report['before_report']=matches[-1].strip()
        # Keep a few original short WAVs for replay, not only the transcribed text.
        audio_dir=PurePosixPath(args.device_config).parent/'data'
        for task in old.get('voice_tasks',[]):
            ident=task.get('id','')
            if re.fullmatch('[0-9a-f]{32}',ident) and task.get('mode') in ('voice','voice_music'):
                result=adb('before-audio-'+ident,'exec-out','run-as','com.termux','/system/bin/cat',str(audio_dir/ident/'input.wav'),check=False)
                if result.returncode==0 and result.stdout[:4]==b'RIFF' and result.stdout[8:12]==b'WAVE':(folder/(ident+'.wav')).write_bytes(result.stdout)
        # Save the actual phone configuration and source before maintenance changes.
        before=adb('before-config','exec-out','run-as','com.termux','/system/bin/cat',args.device_config)
        if before.returncode or not isinstance(json.loads(before.stdout),dict):raise RuntimeError('无法备份手机配置，停止更新')
        (folder/'device-config-before.json').write_bytes(before.stdout)
        for name in ['assistant/core.py','assistant/wake.py']:
            result=adb('before-'+Path(name).stem,'exec-out','run-as','com.termux','/system/bin/cat',str(PurePosixPath(args.device_project)/name),check=False)
            if not result.returncode:
                try:compile(result.stdout,name,'exec')
                except (SyntaxError,ValueError):continue
                (folder/('before-'+Path(name).name)).write_bytes(result.stdout)
        if args.collect_only:
            report['read_only_collection']=True;return
        # Check the installed certificate before changing either component.
        installed=adb('installed-package','shell','pm','path',PACKAGE,check=False).stdout.decode().splitlines()
        bases=[x[8:].strip() for x in installed if x.startswith('package:') and x.strip().endswith('/base.apk')]
        if bases:
            previous=folder/'installed-before.apk';adb('backup-apk','pull',bases[0],str(previous))
            spec=importlib.util.spec_from_file_location('offline_apk',ROOT/'scripts/build-apk-offline.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            env=dict(os.environ);env['JAVA_HOME']=str(ROOT/'.android-tools/jdk/Contents/Home');env['PATH']=env['JAVA_HOME']+'/bin'+os.pathsep+env.get('PATH','')
            certs=module.certificates(ROOT/'.android-tools/sdk/build-tools/35.0.0/apksigner',previous,env)
            badging=module.run([ROOT/'.android-tools/sdk/build-tools/35.0.0/aapt','dump','badging',previous],env)
            installed_code=re.search(r"versionCode='(\d+)'",badging)
            if installed_code and int(installed_code.group(1))>meta['version_code']:raise RuntimeError('已装版本号更高，不强制降级；请先调整构建版本')
            if certs!=meta['signer_sha256']:raise RuntimeError('手机上已装App签名不同；不卸载、不清数据，停止更新')
        value=adb('forward','forward','tcp:0','tcp:18765').stdout.decode().strip();forward=int(value)
        state=request('/api/status')
        report['before_instance']=request('/api/health').get('instance_id')
        if state.get('system_asr_active'):raise RuntimeError('请先结束系统语音窗口再部署')
        wake_before=bool(state.get('wake',{}).get('enabled'))
        request('/api/wake',{'enabled':False})
        deadline=time.monotonic()+40
        while True:
            state=request('/api/status')
            if state.get('current_task') is None and not any(t.get('state')=='queued' for t in state.get('tasks',[])):break
            if time.monotonic()>deadline:raise RuntimeError('后台仍在处理任务，未修改代码；等待任务结束后重试')
            time.sleep(.5)
        report['backend_update_attempted']=True
        command('update-backend',[os.sys.executable,ROOT/'scripts/adb-device.py','--serial',args.serial,'--update-services','--capture-cues','--device-project',args.device_project,'--device-config',args.device_config]);updated=True;report['backend_update_confirmed']=True
        if args.vosk_preview_report:
            command('configure-vosk-preview',[os.sys.executable,ROOT/'scripts/configure-vosk-preview.py','--serial',args.serial,'--trial-report',str(args.vosk_preview_report),'--device-config',args.device_config])
        report['apk_install_attempted']=True
        adb('install-apk','install','-r',str(apk));report['phone_deployed']=True
        if args.repair_termux:
            command('repair-termux-bridge',[os.sys.executable,ROOT/'scripts/termux-bridge.py','--serial',args.serial,'--repair'])
        adb('open-app','shell','am','start','-S','-W','-n',PACKAGE+'/.MainActivity');time.sleep(1)
        restarted=False
        if not args.manual_restart:
            try:
                if tap('设置'):
                    for _ in range(8):
                        if tap('重启后台'):restarted=True;break
                        boxes=[n for n in tree().iter('node') if n.get('package')==PACKAGE and n.get('class')=='android.widget.ScrollView']
                        if not boxes:break
                        b=list(map(int,re.findall(r'\d+',boxes[0].get('bounds',''))))
                        if len(b)!=4 or b[3]-b[1]<160:break
                        x=(b[0]+b[2])//2;adb('scroll-settings','shell','input','swipe',str(x),str(b[3]-60),str(x),str(b[1]+60),'300');time.sleep(.3)
            except (RuntimeError,ET.ParseError):pass
        print('正在等待新后台。'+('已点击重启。' if restarted else '请在手机App设置中点击“重启后台”，按需授予Termux运行命令权限。'),flush=True)
        deadline=time.monotonic()+120
        while True:
            try:
                status=request('/api/status');audio=request('/api/audio/status');health=request('/api/health')
                instance=health.get('instance_id')
                if 'system_asr_active' in status and status.get('voice_review_supported') is True and status.get('vosk_preview_supported') is True and status.get('pcm_capture_supported') is True and (not args.vosk_preview_report or status.get('vosk_preview_ready') is True) and isinstance(audio.get('idle'),bool) and instance and instance!=report.get('before_instance'):break
            except Exception:pass
            if time.monotonic()>deadline:raise RuntimeError('未验证到新后台；查看手机启动提示及报告，不等同于语音验收通过')
            time.sleep(1)
        report['http_verified']=True;report['audio_status']=audio
        report['after_instance']=instance
        if wake_before:request('/api/wake',{'enabled':True})
        report['wake_restored']=True
        smoke=command('native-app-smoke',[os.sys.executable,ROOT/'scripts/verify-app.py','--serial',args.serial],check=False)
        report['app_ui_verified']=smoke.returncode==0
        command('after-voice',[os.sys.executable,ROOT/'scripts/adb-device.py','--serial',args.serial,'--voice-report','--device-config',args.device_config])
        if smoke.returncode:raise RuntimeError('安装和新后台检查已通过；App界面验收未通过，详见native-app-smoke报告')
        print('安装及接口检查通过；请在手机测试系统听写、本地录音及真实语句。自定义起止音已配置；实际音量、时序和识别效果仍需手机验收。',flush=True)
    except Exception as error:
        report['error']=str(error);print(('安装及后台验证通过，后续验收未完成：' if report.get('http_verified') else '部署未完成：')+str(error),flush=True)
        if wake_before is not None and forward is not None and not updated:
            try:request('/api/wake',{'enabled':wake_before})
            except Exception:report['wake_restore_failed']=True
        elif updated and not report.get('wake_restored'):report['wake_restore_note']='后台重启未完成时可能仍关闭唤醒；请在手机确认后手动开启。'
    finally:
        if forward is not None:adb('remove-forward','forward','--remove','tcp:'+str(forward),check=False)
        target=folder/'report.json';target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');target.chmod(0o600)
        print('部署记录：'+str(target),flush=True)
    if report.get('error'):raise SystemExit(1)
if __name__=='__main__':main()

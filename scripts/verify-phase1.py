#!/usr/bin/env python3
"""Read-only P0 inventory. Does not launch UI, record, play, reboot or deploy."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.request import Request,urlopen

ROOT=Path(__file__).resolve().parent.parent
PACKAGE='local.phone.assistant'


def http_get(local_port,device_port,path,token=''):
    headers={'Host':'127.0.0.1:'+str(device_port)}
    if token:headers['X-Assistant-Token']=token
    with urlopen(Request('http://127.0.0.1:'+str(local_port)+path,headers=headers),timeout=15) as response:body=response.read(4*1024*1024+1)
    if len(body)>4*1024*1024:raise ValueError('检查响应过大')
    result=json.loads(body)
    if not isinstance(result,dict):raise ValueError('检查响应无效')
    return result


def inspect(serial,port,root=ROOT,adb=None,get=http_get):
    if not 1024<=port<=65535:raise ValueError('端口无效')
    if adb is None:
        def adb(*parts):
            result=subprocess.run(['adb','-s',serial,*parts],capture_output=True,text=True,timeout=45)
            if result.returncode:raise RuntimeError('ADB只读检查失败')
            return result.stdout.strip()
    report={'schema_version':1,'kind':'phase1_readonly_acceptance','checks':{},'manual_acceptance':'pending','phone_mutating_tests_run':False}
    checks=report['checks'];forward=None;stage="device"
    try:
        checks['device']=adb('get-state').strip()=='device'
        if not checks['device']:raise RuntimeError('设备未就绪')
        stage='installed_apk'
        path=adb('shell','pm','path',PACKAGE).splitlines()
        apks=[line[len('package:'):] for line in path if line.startswith('package:') and line.endswith('/base.apk')]
        checks['app_installed']=len(apks)==1
        if not checks['app_installed']:raise RuntimeError('未找到主APK')
        expected=json.loads((Path(root)/'dist/phone-assistant-asr-preview.json').read_text())['apk_sha256']
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'installed.apk';adb('pull',apks[0],str(target));actual=hashlib.sha256(target.read_bytes()).hexdigest()
        report['installed_apk_sha256']=actual;checks['installed_apk_matches_release']=actual==expected
        stage='usb_forward'
        allocated=adb('forward','tcp:0','tcp:'+str(port)).strip()
        if not allocated.isdigit() or not 1024<=int(allocated)<=65535:raise RuntimeError('USB转发端口无效')
        forward=allocated
        stage='backend_health'
        health=get(int(forward),port,'/api/health');checks['backend']=health.get('ready') is True and health.get('service')=='phone-assistant'
        stage='audio_capabilities'
        status=get(int(forward),port,'/api/status')
        keys=('voice_review_supported','pcm_capture_supported','pcm_stream_supported','reader_session_supported')
        report['capabilities']={key:status.get(key) is True for key in keys};checks['voice_audio_capabilities']=all(report['capabilities'].values())
        report['audio_state']={'reader_active':status.get('reader_audio_active') is True,'microphone_active':status.get('system_asr_active') is True}
        stage='reader_capabilities'
        books=get(int(forward),port,'/api/reader/books?limit=1')
        flags=('catalog_supported','rename_supported','archive_supported','content_search_supported','book_find_supported','text_export_supported')
        report['reader_capabilities']={key:books.get(key) is True for key in flags};checks['reader_capabilities']=all(report['reader_capabilities'].values())
        stage='diagnostics'
        token=get(int(forward),port,'/api/bootstrap')['token'];diagnostics=get(int(forward),port,'/api/diagnostics',token)
        checks['diagnostics']=diagnostics.get('backend_available') is True
    except Exception as error:
        report['failure_type']=type(error).__name__;report['failure_stage']=stage
    finally:
        if forward:
            try:adb('forward','--remove','tcp:'+forward);checks['own_forward_removed']=True
            except Exception:checks['own_forward_removed']=False
    required=('device','app_installed','installed_apk_matches_release','backend','voice_audio_capabilities','reader_capabilities','diagnostics','own_forward_removed')
    report['automated_checks_passed']=all(checks.get(key) is True for key in required)
    report['manual_pending']=['录音起止音及核对后执行','唤醒与朗读/音乐互斥','朗读开始立即暂停再继续','播放音乐及停止','拍照/OCR/翻译/辨物','书架检索/归档/导出/定时及草稿恢复','锁屏/断开USB/长时间运行','重启后仅解锁的自启动验收']
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--serial',required=True);parser.add_argument('--port',type=int,default=18765);args=parser.parse_args()
    report=inspect(args.serial,args.port)
    output=ROOT/'device-results'/('phase1-readonly-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json');output.parent.mkdir(exist_ok=True);output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('只读环境检查'+('通过' if report['automated_checks_passed'] else '未通过')+'；手机交互及重启验收未执行。');print('报告：'+str(output))
    return 0 if report['automated_checks_passed'] else 1

if __name__=='__main__':raise SystemExit(main())

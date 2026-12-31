#!/usr/bin/env python3
"""Read-only inventory of Android speech services and the active keyboard.

Does not record, bind/start a recognition service, change settings, install
packages or download models. A declared service is not proof of usability.
"""
import argparse
import datetime
import json
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parent.parent
COMPONENT=re.compile(r'(?<![\w.])([A-Za-z][\w]*(?:\.[\w]+)+)/(\.?[A-Za-z_$][\w.$]*)')

def components(output):
    result=[]
    for package,name in COMPONENT.findall(output):
        value=package+'/'+(package+name if name.startswith('.') else name)
        if value not in result:result.append(value)
    return result

def query_result(code,stdout,stderr):
    combined=(stdout+'\n'+stderr).lower()
    unsupported=any(x in combined for x in ('unknown command','unknown option','not found','exception','permission denial','usage:'))
    ok=code==0 and not unsupported
    return {'query_succeeded':ok,'components':components(stdout) if ok else [],'availability':'declared' if ok and components(stdout) else ('none_declared' if ok else 'unknown')}

def platform_capabilities(sdk):
    return {'sdk':sdk,'runtime_microphone_permission_required':sdk>=23,
            'prefer_offline_hint_api_available':sdk>=23,
            'dedicated_on_device_recognizer_api_available':sdk>=31,
            'service_binding_verified':False,'offline_behavior_verified':False,
            'note':'平台API存在不代表已安装服务或模型，也不代表已验证离线识别；旧服务可能忽略离线提示参数'}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    args=parser.parse_args()
    folder=ROOT/'device-results'/('speech-services-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    folder.mkdir(mode=0o700)
    report={'serial':args.serial,'phone_modified':False,'microphone_used':False,'runtime_binding_tested':False,'offline_independently_verified':False,'steps':[]}
    def adb(label,*argv,required=False):
        result=subprocess.run(['adb','-s',args.serial,*argv],capture_output=True,text=True,timeout=40)
        (folder/(label+'.stdout')).write_text(result.stdout)
        (folder/(label+'.stderr')).write_text(result.stderr)
        report['steps'].append({'step':label,'code':result.returncode})
        print(label+(': OK' if result.returncode==0 else ': 未取得结果（见报告）'),flush=True)
        if required and result.returncode:raise RuntimeError(label+'失败：'+result.stderr[:500])
        return result
    try:
        if adb('device','get-state',required=True).stdout.strip()!='device':raise RuntimeError('USB设备未就绪')
        report['android']=adb('android','shell','getprop','ro.build.version.release',required=True).stdout.strip()
        report['device']={}
        for label,key in [('sdk','ro.build.version.sdk'),('manufacturer','ro.product.manufacturer'),('model','ro.product.model'),('build_fingerprint','ro.build.fingerprint')]:
            report['device'][label]=adb('device-'+label,'shell','getprop',key,required=True).stdout.strip()
        report['platform_capabilities']=platform_capabilities(int(report['device']['sdk']))
        for label,key in [('default_recognizer','voice_recognition_service'),('default_input_method','default_input_method')]:
            result=adb(label,'shell','settings','get','secure',key,required=True)
            found=components(result.stdout.strip())
            report[label]=found[0] if found else None
        for label,command,action in [('standard_services','query-services','android.speech.RecognitionService'),('recognition_windows','query-activities','android.speech.action.RECOGNIZE_SPEECH')]:
            result=adb(label,'shell','cmd','package',command,'--brief','-a',action)
            report[label]=query_result(result.returncode,result.stdout,result.stderr)
            if not report[label]['query_succeeded']:
                result=adb(label+'-fallback','shell','cmd','package',command,'-a',action)
                report[label]=query_result(result.returncode,result.stdout,result.stderr)
        packages=set()
        for key in ('default_recognizer','default_input_method'):
            if report.get(key):packages.add(report[key].split('/')[0])
        for name in report['standard_services']['components']:packages.add(name.split('/')[0])
        report['providers']=[]
        for package in sorted(packages):
            result=adb('package-'+package,'shell','dumpsys','package',package)
            dump=result.stdout
            version=re.search(r'\bversionName=([^\s]+)',dump)
            report['providers'].append({'package':package,'version':version.group(1) if version else None,'standard_service_action_in_dump':'android.speech.RecognitionService' in dump,'recognition_window_action_in_dump':'android.speech.action.RECOGNIZE_SPEECH' in dump,'component_lines':[line.strip() for line in dump.splitlines() if any(word in line for word in ('SpeechService','RecognitionService','BIND_SPEECH_RECOGNITION_SERVICE'))][:40]})
        default=report.get('default_recognizer')
        declared=report['standard_services']['components']
        report['default_service_in_standard_query']=default in declared if report['standard_services']['query_succeeded'] else None
        report['inventory_completed']=True
        print('默认识别服务：'+str(default),flush=True)
        print('当前输入法：'+str(report.get('default_input_method')),flush=True)
        print('标准服务查询：'+report['standard_services']['availability'],flush=True)
        print('只读检查完成；尚未验证服务可绑定、识别质量或离线行为。',flush=True)
    except Exception as error:
        report['error']=str(error);print('检查未完成：'+str(error),flush=True)
    finally:
        path=folder/'report.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)
        print('报告：'+str(path),flush=True)
    if report.get('error'):raise SystemExit(1)

if __name__=='__main__':main()

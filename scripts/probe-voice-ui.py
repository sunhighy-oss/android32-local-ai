#!/usr/bin/env python3
"""Inspect the visible voice/offline selector without clicking or recording.

Open the voice page manually, leave its offline-choice button visible, then run.
Only a temporary UI XML is written under /data/local/tmp and removed afterwards.
Does not change settings, invoke recognition, or inspect private vendor storage.
"""
import argparse
import datetime
import json
from pathlib import Path
import re
import subprocess
import uuid
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent.parent

def voice_controls(source):
    tree=ET.fromstring(source)
    packages=sorted({n.get('package') for n in tree.iter('node') if n.get('package')})
    controls=[]
    for node in tree.iter('node'):
        if node.get('class','').endswith('EditText') or node.get('password')=='true':continue
        text=node.get('text','');description=node.get('content-desc','')
        if re.search(r'离线|本地|在线|语音|联网|网络|识别|offline|on.device',text+' '+description,re.I):
            controls.append({'package':node.get('package'),'class':node.get('class'),'text':text[:160],'description':description[:160],'resource_id':node.get('resource-id'),'clickable':node.get('clickable'),'bounds':node.get('bounds')})
    return {'visible_packages':packages,'voice_controls':controls,'offline_control_packages':sorted({x['package'] for x in controls if x['package'] and re.search(r'离线|offline',x['text']+' '+x['description'],re.I)})}

def input_window_details(source):
    blocks=re.split(r'(?=^\s*Window #\d+\s+Window\{)',source,flags=re.M)
    result=[]
    for block in blocks:
        lines=block.splitlines()
        if not lines or not re.match(r'\s*Window #\d+\s+Window\{[^\n]*InputMethod',lines[0]):continue
        result.append([line.strip()[:500] for line in lines if any(key in line for key in ('Window #','mOwnerUid=','mAttrs=','package=','packageName=','mHasSurface=','isOnScreen=','isVisible='))])
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--screenshot',action='store_true',help='先保存当前屏幕截图到本地私有诊断目录，不上传；用于输入法控件不可见时人工检查')
    args=parser.parse_args()
    folder=ROOT/'device-results'/('voice-ui-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'));folder.mkdir(mode=0o700)
    report={'serial':args.serial,'settings_modified':False,'microphone_used_by_probe':False,'automatic_clicks':False,'steps':[]}
    remote='/data/local/tmp/phone-voice-ui-'+uuid.uuid4().hex+'.xml'
    def adb(label,*argv,required=False):
        try:
            result=subprocess.run(['adb','-s',args.serial,*argv],capture_output=True,text=True,timeout=25)
            report['steps'].append({'step':label,'code':result.returncode,'stderr':result.stderr[:800]})
            if required and result.returncode:raise RuntimeError(label+'失败：'+result.stderr[:500])
            return result.stdout
        except subprocess.TimeoutExpired:
            report['steps'].append({'step':label,'error':'timeout'})
            if required:raise RuntimeError(label+'超时')
            return ''
        except OSError as error:
            report['steps'].append({'step':label,'error':str(error)[:500]})
            if required:raise RuntimeError('无法执行ADB：'+str(error))
            return ''
    try:
        if adb('device','get-state',required=True).strip()!='device':raise RuntimeError('USB设备未就绪')
        if args.screenshot:
            # Capture first: transient offline choices may disappear during UI dumping.
            try:
                shot=subprocess.run(['adb','-s',args.serial,'exec-out','screencap','-p'],capture_output=True,timeout=15)
                if shot.returncode==0 and shot.stdout.startswith(b'\x89PNG\r\n\x1a\n'):
                    image=folder/'screen.png';image.write_bytes(shot.stdout);image.chmod(0o600)
                    report['screenshot']=str(image);print('截图已保存：'+str(image),flush=True)
                else:report['screenshot_error']='未取得有效PNG，不能判断画面内容'
            except (OSError,subprocess.TimeoutExpired) as error:report['screenshot_error']=str(error)[:500]
        report['default_input_method']=adb('default-input','shell','settings','get','secure','default_input_method').strip()
        report['default_recognizer']=adb('default-recognizer','shell','settings','get','secure','voice_recognition_service').strip()
        windows=adb('window-focus','shell','dumpsys','window','windows')
        report['window_focus']=[line.strip() for line in windows.splitlines() if any(key in line for key in ('mCurrentFocus=','mFocusedApp=','mInputMethodTarget=','mInputMethodWindow='))]
        report['input_window_details']=input_window_details(windows)
        ime=adb('input-method-state','shell','dumpsys','input_method')
        report['input_method_state']=[line.strip() for line in ime.splitlines() if re.search(r'\bmCurMethodId=|\bmCurId=|\bmInputShown=|\bmInputViewShown=',line)]
        adb('ui-dump','shell','uiautomator','dump',remote)
        source=adb('ui-read','shell','cat',remote)
        try:
            report.update(voice_controls(source));report['ui_parsed']=True
        except ET.ParseError:
            report['ui_parsed']=False;report['note']='界面XML不可用，参考窗口/输入法状态；不能据此认定没有离线按钮'
        print('离线按钮所属包：'+json.dumps(report.get('offline_control_packages',[]),ensure_ascii=False))
        print('语音相关控件：'+json.dumps(report.get('voice_controls',[]),ensure_ascii=False,indent=2))
        print('不会自动点击离线按钮；本次只定位界面归属，不证明设置对标准服务生效。')
    except Exception as error:
        report['error']=str(error);print('检查未完成：'+str(error))
    finally:
        adb('remove-temp-ui','shell','rm','-f',remote)
        path=folder/'report.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)
        print('报告：'+str(path))
    if report.get('error'):raise SystemExit(1)

if __name__=='__main__':main()

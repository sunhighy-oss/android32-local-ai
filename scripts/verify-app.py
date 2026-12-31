#!/usr/bin/env python3
"""ADB smoke check of the installed native App, without playing music or recording."""
import argparse
import datetime
import json
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PACKAGE='local.phone.assistant'

def own_node(tree,label,clickable=False):
    return next((n for n in tree.iter('node') if n.get('package')==PACKAGE and n.get('text')==label and (not clickable or n.get('clickable')=='true')),None)

def center(node):
    points=list(map(int,re.findall(r'-?\d+',node.get('bounds',''))))
    if len(points)!=4 or points[0]<0 or points[1]<0 or points[2]<=points[0] or points[3]<=points[1]:raise RuntimeError('无法取得可见控件位置')
    return str((points[0]+points[2])//2),str((points[1]+points[3])//2)

def scroll_to_top(adb,tree):
    node=next((n for n in tree.iter('node') if n.get('package')==PACKAGE and n.get('class')=='android.widget.ScrollView' and n.get('scrollable')=='true'),None)
    if node is None:return False
    center(node) # Reject invalid/off-screen bounds before issuing input.
    x1,y1,x2,y2=map(int,re.findall(r'-?\d+',node.get('bounds','')))
    if y2-y1<160:return False
    x=str((x1+x2)//2)
    adb('shell','input','swipe',x,str(y1+50),x,str(y2-50),'300')
    return True


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--serial',required=True);args=parser.parse_args()
    results=[];bridge={};root=Path(__file__).resolve().parent.parent
    def adb(*parts):
        result=subprocess.run(['adb','-s',args.serial]+list(parts),capture_output=True,text=True,timeout=35)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout).strip())
        return result.stdout
    def ui():
        adb('shell','uiautomator','dump','/data/local/tmp/phone-assistant-ui.xml')
        source=adb('shell','cat','/data/local/tmp/phone-assistant-ui.xml')
        tree=ET.fromstring(source)
        artifacts.mkdir(exist_ok=True)
        (artifacts/'last-ui.xml').write_text(source)
        return tree
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    artifacts=root/'device-results'/('app-'+stamp)
    def heading_visible(label):
        for attempt in range(6):
            tree=ui()
            if own_node(tree,label) is not None:return tree
            if attempt==5 or not scroll_to_top(adb,tree):break
            time.sleep(.3)
        raise RuntimeError('页面标题未显示：'+label+'；已保存界面XML')
    try:
        if PACKAGE not in adb('shell','pm','list','packages',PACKAGE):raise RuntimeError('尚未安装小荣App')
        try:
            prefs=ET.fromstring(adb('exec-out','run-as',PACKAGE,'/system/bin/cat','/data/data/'+PACKAGE+'/shared_prefs/termux_bridge.xml'))
            allowed={'state','action','exit_code','termux_error','details','before_instance'}
            bridge={n.get('name'):n.get('value',n.text or '') for n in prefs if n.get('name') in allowed}
        except (RuntimeError,ET.ParseError,subprocess.TimeoutExpired) as error:bridge={'unavailable':str(error)[:300]}
        start=adb('shell','am','start','-W','-n',PACKAGE+'/.MainActivity')
        if 'Error' in start:raise RuntimeError(start)
        time.sleep(2)
        tree=ui()
        for name in ('对话','音乐','镜头','设置'):
            if own_node(tree,name) is None:raise RuntimeError('未找到原生导航：'+name)
        results.append({'check':'native-navigation','ok':True})
        for tab,heading in [('音乐','我的音乐'),('镜头','看见，再拍照'),('设置','后台与设置'),('对话','和小荣聊一聊')]:
            tree=ui();node=own_node(tree,tab,True)
            if node is None:raise RuntimeError('找不到本App导航：'+tab)
            adb('shell','input','tap',*center(node));time.sleep(.5)
            tree=heading_visible(heading)
            (artifacts/(tab+'-ui.xml')).write_text(ET.tostring(tree,encoding='unicode'))
            results.append({'check':tab+'-page','ok':True})
        tree=ui();entry=own_node(tree,'文件朗读 / 继续阅读',True)
        if entry is None:raise RuntimeError('未找到文件朗读入口')
        adb('shell','input','tap',*center(entry));time.sleep(.5)
        tree=ui()
        for label in ('选择文件','朗读风格与语言'):
            if not any(n.get('text')==label for n in tree.iter('node')):raise RuntimeError('朗读页面未显示：'+label)
        results.append({'check':'reader-page','ok':True})
        adb('shell','input','keyevent','4')
        print('原生App四页导航和朗读页面验收通过。录音、辨物、朗读和翻译仍需手机交互实测。')
    except Exception as error:
        results.append({'check':'failure','ok':False,'error':str(error)});print('App验证未通过：'+str(error))
        artifacts.mkdir(exist_ok=True)
        try:
            shot=subprocess.run(['adb','-s',args.serial,'exec-out','screencap','-p'],capture_output=True,timeout=15)
            if shot.returncode==0 and shot.stdout.startswith(b'\x89PNG\r\n\x1a\n'):(artifacts/'failure.png').write_bytes(shot.stdout)
        except (OSError,subprocess.TimeoutExpired):pass
    finally:
        folder=root/'device-results';folder.mkdir(exist_ok=True)
        path=folder/('app-'+stamp+'.json')
        path.write_text(json.dumps({'serial':args.serial,'results':results,'artifacts':str(artifacts),'termux_bridge':bridge},ensure_ascii=False,indent=2));print('报告：'+str(path))
    return 0 if results and all(r['ok'] for r in results) else 1

if __name__=='__main__':raise SystemExit(main())

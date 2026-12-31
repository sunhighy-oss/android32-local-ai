#!/usr/bin/env python3
"""Inspect Termux command bridging; --repair backs up its external-app setting.

Only grants RUN_COMMAND to local.phone.assistant. Does not replace Termux,
clear data, start a server under run-as, or change battery policies.
"""
import argparse
import datetime
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

ROOT=Path(__file__).resolve().parent.parent

def configure_properties(path):
    path=Path(path)
    if path.is_symlink():raise ValueError('拒绝覆盖符号链接，请检查termux.properties')
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    exists=path.exists();old=path.read_text() if exists else ''
    pattern=re.compile(r'^\s*allow-external-apps(?:\s*[=:]\s*|\s+).*$')
    lines=old.splitlines(keepends=True)
    active=[i for i,line in enumerate(lines) if pattern.match(line)]
    if len(active)==1 and re.fullmatch(r'\s*allow-external-apps\s*[=:]\s*true\s*',lines[active[0]]):
        return {'changed':False,'enabled':True,'backup':None}
    new=[]
    for i,line in enumerate(lines):
        if i not in active:new.append(line)
        elif i==active[0]:new.append('allow-external-apps = true\n')
    if not active:
        if new and not new[-1].endswith('\n'):new[-1]+='\n'
        new.append('allow-external-apps = true\n')
    backup=None
    if exists:
        backup=str(path)+'.phone-assistant-bak-'+str(time.time_ns())
        shutil.copy2(path,backup);os.chmod(backup,0o600)
    temporary=path.with_name(path.name+'.phone-assistant-'+str(time.time_ns()))
    try:
        with temporary.open('x') as out:out.write(''.join(new))
        os.chmod(temporary,0o600)
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)
    return {'changed':True,'enabled':True,'backup':backup,'previously_existed':exists}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--repair',action='store_true',help='备份并启用外部命令，仅授予本助手RUN_COMMAND权限')
    args=parser.parse_args()
    spec=importlib.util.spec_from_file_location('device_helper',ROOT/'scripts/adb-device.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder=ROOT/'device-results'/('termux-bridge-'+stamp);folder.mkdir(mode=0o700)
    report={'serial':args.serial,'repair_requested':args.repair,'steps':[],'passed':False}
    def adb(label,*argv,check=True):
        p=subprocess.run(['adb','-s',args.serial,*argv],capture_output=True,text=True,timeout=30)
        report['steps'].append({'step':label,'code':p.returncode,'stdout':p.stdout[-18000:],'stderr':p.stderr[-4000:]})
        print(label+(': OK' if p.returncode==0 else ': FAILED'),flush=True)
        if check and p.returncode:raise RuntimeError(label+'失败：'+p.stderr[-1500:])
        return p
    try:
        if adb('device','get-state').stdout.strip()!='device':raise RuntimeError('USB设备未就绪')
        package=adb('termux-package','shell','dumpsys','package','com.termux').stdout
        # This is package/component evidence, not a successful service invocation.
        if 'RunCommandService' not in package:raise RuntimeError('未在Termux包信息中找到RunCommandService；保留当前Termux，不自动替换')
        adb('assistant-package','shell','dumpsys','package','local.phone.assistant')
        code="from pathlib import Path; import re,json; p=Path.home()/'.termux/termux.properties'; print(json.dumps({'exists':p.exists(),'active_settings':[x.strip() for x in p.read_text().splitlines() if re.match(r'^\\s*allow-external-apps(?:\\s*[=:]|\\s+)',x)] if p.exists() else []}))"
        p=adb('properties-before','shell','-T',helper.termux_command(helper.python_command(code)))
        report['properties_before']=json.loads(p.stdout)
        if args.repair:
            code='import os,re,shutil,time,json\nfrom pathlib import Path\n'+inspect.getsource(configure_properties)+"\nprint(json.dumps(configure_properties(Path.home()/'.termux/termux.properties')))"
            p=adb('enable-external-commands','shell','-T',helper.termux_command(helper.python_command(code)))
            report['property_update']=json.loads(p.stdout)
            adb('grant-assistant-only','shell','pm','grant','local.phone.assistant','com.termux.permission.RUN_COMMAND')
            reload_result=adb('reload-settings','shell','-T',helper.termux_command('termux-reload-settings'),check=False)
            report['reload_settings_ok']=reload_result.returncode==0
        report['passed']=True
        print('桥接设置检查完成。' + ('外部命令已启用，仅向小荣助手授予运行命令权限；尚需App实际重启验收。' if args.repair else '未修改手机；检查结果见报告。'),flush=True)
    except Exception as error:
        report['error']=str(error);print(str(error),flush=True)
    finally:
        path=folder/'report.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)
        print('桥接报告：'+str(path),flush=True)
    if not report['passed']:raise SystemExit(1)

if __name__=='__main__':main()

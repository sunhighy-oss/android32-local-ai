#!/usr/bin/env python3
"""Back up and configure only the optional Vosk review entry, after a successful trial."""
import argparse
import hashlib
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

def configure(config,resource,manifest):
    config=Path(config);resource=Path(resource)
    for name,expected in manifest.items():
        path=resource/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('Vosk资源校验失败：'+name)
    model=resource/'model/vosk-model-small-cn-0.22'
    if not (model/'am/final.mdl').is_file() or not (model/'conf/model.conf').is_file():raise ValueError('Vosk中文模型不完整')
    receipt=json.loads((resource/'model/model-receipt.json').read_text())
    if receipt.get('archive_sha256')!=manifest['model.zip']:raise ValueError('模型解压收据不匹配')
    updates={'vosk_library':str(resource/'lib/libvosk.so'),'vosk_model':str(model),'vosk_model_archive':str(resource/'model.zip')}
    current=json.loads(config.read_text())
    if all(current.get(k)==v for k,v in updates.items()):return {'changed':False,'backup':None}
    backup=str(config)+'.bak-vosk-preview-'+str(time.time_ns());shutil.copy2(config,backup);os.chmod(backup,0o600)
    current.update(updates);temporary=config.with_name(config.name+'.vosk-incoming')
    try:
        temporary.write_text(json.dumps(current,ensure_ascii=False,indent=2)+'\n');os.chmod(temporary,0o600);os.replace(temporary,config)
    finally:temporary.unlink(missing_ok=True)
    return {'changed':True,'backup':backup,'asr_mode_preserved':current.get('asr_mode','cli'),'vosk_entry_requires_review':True}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--serial',required=True);parser.add_argument('--trial-report',type=Path,required=True);parser.add_argument('--device-config',required=True);args=parser.parse_args()
    def module(name,file):
        spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/file);value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
    helper=module('device_helper','adb-device.py');trial=module('trial','trial-offline-asr.py')
    report=json.loads(args.trial_report.read_text())
    if report.get('serial')!=args.serial or not report.get('completed') or not report.get('benchmark',{}).get('completed'):raise ValueError('需要同一手机成功完成的Vosk试验报告')
    resource=report['device_resource_dir']
    if not re.fullmatch(r'/data/data/com.termux/files/home/\.phone-assistant/asr-resources/vosk-[0-9a-f]{16}',resource):raise ValueError('试验资源路径无效')
    archive=ROOT/'.asr-trial-cache/vosk-android-0.3.75.aar'
    if trial.digest(archive)!=trial.PINNED_SHA256[archive.name]:raise ValueError('主机AAR缓存不匹配')
    libs=trial.android_libraries(archive,report['abi'])
    manifest={name:hashlib.sha256(value).hexdigest() for name,value in libs.items()};manifest['model.zip']=trial.PINNED_SHA256['vosk-model-small-cn-0.22.zip']
    code='import hashlib,json,os,shutil,time\nfrom pathlib import Path\n'+inspect.getsource(configure)+'\nprint(json.dumps(configure('+repr(args.device_config)+','+repr(resource)+','+repr(manifest)+'),ensure_ascii=False))'
    result=subprocess.run(['adb','-s',args.serial,'shell','-T',helper.termux_command(helper.python_command(code))],capture_output=True,text=True,timeout=60)
    if result.returncode:raise RuntimeError(result.stderr[-2000:] or result.stdout[-2000:])
    value=json.loads(result.stdout);print(json.dumps(value,ensure_ascii=False,indent=2));print('仅配置可选Vosk核对入口；全局识别模式保持原值。')

if __name__=='__main__':main()

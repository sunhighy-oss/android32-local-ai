#!/usr/bin/env python3
"""Read-only Android/Termux inventory; never installs or starts apps/services."""
import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    args=parser.parse_args()
    checks={}
    def read(name,command):
        try:
            p=subprocess.run(['adb','-s',args.serial,'shell',command],capture_output=True,text=True,timeout=25)
            checks[name]={'code':p.returncode,'stdout':p.stdout[-16000:],'stderr':p.stderr[-2000:]}
        except (OSError,subprocess.TimeoutExpired) as e:
            checks[name]={'error':type(e).__name__}
    props=['ro.product.manufacturer','ro.product.model','ro.build.version.release','ro.build.version.sdk','ro.product.cpu.abilist','ro.product.cpu.abi','ro.product.cpu.abi2','ro.zygote']
    for prop in props:read(prop,'getprop '+prop)
    commands={
        'memory':'cat /proc/meminfo',
        'cpu':'cat /proc/cpuinfo',
        'storage':'df /data',
        'features':'pm list features',
        'termux_packages':'pm list packages com.termux',
        'disabled_packages':'pm list packages -d',
        'recognizer':'settings get secure voice_recognition_service',
        'input_method':'settings get secure default_input_method',
        'tts_engine':'settings get secure tts_default_synth',
        'tts_services':'dumpsys package | /system/bin/grep -A 6 android.intent.action.TTS_SERVICE',
        'termux_package':'dumpsys package com.termux',
        'termux_files':"run-as com.termux /system/bin/sh -c 'ls -ld files/usr files/home; ls -l files/usr/bin/python* files/usr/bin/bash files/usr/bin/termux-* files/usr/bin/ffmpeg files/usr/bin/tesseract'",
        'termux_runtime':"run-as com.termux /system/bin/sh -c 'export PREFIX=/data/data/com.termux/files/usr HOME=/data/data/com.termux/files/home TMPDIR=/data/data/com.termux/files/usr/tmp PATH=/data/data/com.termux/files/usr/bin:/system/bin LD_LIBRARY_PATH=/data/data/com.termux/files/usr/lib; python --version; bash --version; dpkg-query -W python ffmpeg termux-api tesseract clang make; ls -ld $HOME/llama.cpp $HOME/whisper.cpp $HOME/.phone-assistant'",
    }
    for name,command in commands.items():read(name,command)
    report={'kind':'read_only_device_environment','serial':args.serial,'checks':checks,'installation_performed':False,'functional_audio_verified':False}
    report['collection_complete']=all(checks[k].get('code')==0 and bool(checks[k].get('stdout','').strip()) for k in ['ro.product.model','ro.build.version.sdk','memory','storage'])
    target=Path(__file__).resolve().parent.parent/'device-results'/('environment-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
    target.parent.mkdir(exist_ok=True)
    with target.open('x',encoding='utf-8') as f:
        os.chmod(target,0o600)
        json.dump(report,f,ensure_ascii=False,indent=2)
    for name in props+['memory','storage','termux_packages','termux_runtime']:
        print(name+': '+(checks[name].get('stdout','').strip() or checks[name].get('stderr','').strip() or checks[name].get('error','无输出')))
    print('报告：'+str(target))
    print('只读采集状态：'+('基本信息完整' if report['collection_complete'] else '基本信息不完整，请检查错误'))
    print('只读环境检查完成；命令或包存在不代表录音、TTS、模型推理已验收。')


if __name__=='__main__':main()

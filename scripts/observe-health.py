#!/usr/bin/env python3
"""Opt-in, read-only loopback observations. Never reboots, records or starts models."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from assistant.diagnostics import numeric


def get(port,path,token=''):
    headers={'Host':'127.0.0.1:'+str(port)}
    if token:headers['X-Assistant-Token']=token
    try:
        with urlopen(Request('http://127.0.0.1:'+str(port)+path,headers=headers),timeout=10) as response:
            body=response.read(262145)
    except HTTPError as error:
        error.close();raise
    if len(body)>262144:raise ValueError('诊断响应过大')
    return json.loads(body)


def observe(port,samples,interval,output):
    if type(port) is not int or not 1024<=port<=65535 or not 1<=samples<=1440 or not 10<=interval<=3600:raise ValueError('端口或观察参数无效')
    output=Path(output).expanduser();output.parent.mkdir(parents=True,exist_ok=True)
    previous=None;token=''
    with output.open('x',encoding='utf-8') as stream:
        os.chmod(output,0o600)
        stream.write(json.dumps({'schema_version':1,'kind':'manual_health_observations','requested_samples':samples,'interval_s':interval})+'\n');stream.flush()
        for index in range(samples):
            row={'sample':index+1,'observed_at':time.time(),'backend_available':False}
            try:
                if not token:token=get(port,'/api/bootstrap')['token']
                try:report=get(port,'/api/diagnostics',token)
                except HTTPError as error:
                    if error.code!=401:raise
                    error.close();token=get(port,'/api/bootstrap')['token'];report=get(port,'/api/diagnostics',token)
                runtime=report.get('runtime',{});uptime=numeric(runtime.get('uptime_s'))
                row.update(backend_available=True,uptime_s=uptime,
                           system_available_bytes=numeric(report.get('memory',{}).get('system',{}).get('MemAvailable')),
                           backend_rss_bytes=numeric(report.get('memory',{}).get('backend',{}).get('VmRSS')),
                           disk_free_bytes=numeric(report.get('disk',{}).get('free_bytes')),
                           task_active=runtime.get('task_active') is True,
                           microphone_session_active=runtime.get('microphone_session_active') is True)
                row['uptime_reset_observed']=uptime is not None and previous is not None and uptime<previous
                if uptime is not None:previous=uptime
            except Exception:
                row['reason']='unreachable_or_unsupported';token=''
            stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n');stream.flush()
            print(json.dumps({'sample':index+1,'backend_available':row['backend_available']},ensure_ascii=False),flush=True)
            if index+1<samples:time.sleep(interval)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=18765);parser.add_argument('--samples',type=int,default=10)
    parser.add_argument('--interval',type=int,default=60);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();observe(args.port,args.samples,args.interval,args.output)

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('观察已停止，已完成的记录保留。')
    except Exception as error:raise SystemExit('观察未完成：'+str(error))

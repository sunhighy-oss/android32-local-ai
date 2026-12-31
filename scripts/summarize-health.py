#!/usr/bin/env python3
"""Summarize local observe-health JSONL without device access or control actions."""
import argparse
import base64
import binascii
import hashlib
import json
import math
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

MAX_BYTES=8*1024*1024
MAX_LINE=65536
METRICS=('backend_rss_bytes','system_available_bytes','disk_free_bytes')
TRANSFER_MARKER=b'PHONE_ASSISTANT_HEALTH_V1 '
MAX_TRANSFER=((MAX_BYTES+2)//3)*4+4096
ROOT=Path(__file__).resolve().parent.parent


def number(value):
    return value if type(value) in (int,float) and math.isfinite(value) and value>=0 else None


def summarize(path):
    metrics={name:[] for name in METRICS};valid=[];invalid=[];gaps=False;unterminated=False;total_bytes=0
    with Path(path).expanduser().open('rb') as stream:
        for line_number in range(1,1443):
            line=stream.readline(MAX_LINE+1)
            if not line:break
            total_bytes+=len(line)
            if len(line)>MAX_LINE or total_bytes>MAX_BYTES:raise ValueError('观察文件超过允许大小')
            if line_number>1441:raise ValueError('观察文件行数过多')
            unterminated=not line.endswith(b'\n')
            try:row=json.loads(line.decode('utf-8-sig' if line_number==1 else 'utf-8'))
            except (ValueError,UnicodeError):
                if line_number==1:raise ValueError('观察文件头无效') from None
                invalid.append(line_number);continue
            if line_number==1:
                if not isinstance(row,dict) or row.get('kind')!='manual_health_observations' or type(row.get('schema_version')) is not int or row['schema_version']!=1:raise ValueError('不支持的观察文件')
                requested=row.get('requested_samples');interval=row.get('interval_s')
                if type(requested) is not int or not 1<=requested<=1440 or type(interval) is not int or not 10<=interval<=3600:raise ValueError('观察参数无效')
                continue
            if not isinstance(row,dict):invalid.append(line_number);continue
            index=row.get('sample');observed=number(row.get('observed_at'))
            if type(index) is not int or not 1<=index<=requested or observed is None or type(row.get('backend_available')) is not bool or (valid and index<=valid[-1]['sample']):invalid.append(line_number);continue
            previous_index=valid[-1]['sample'] if valid else 0
            if index!=previous_index+1:gaps=True
            valid.append({'sample':index,'observed_at':observed,'available':row['backend_available'],'uptime':number(row.get('uptime_s'))})
            for name in METRICS:
                value=number(row.get(name)) if row['backend_available'] else None
                if value is not None:metrics[name].append(value)
        else:raise ValueError('观察文件行数过多')
    if not total_bytes:raise ValueError('观察文件为空')
    resets=[];recoveries=[];outages=[];current=None;previous_uptime=None;previous_available=None;clock_regressions=0
    for i,row in enumerate(valid):
        if i and row['observed_at']<valid[i-1]['observed_at']:clock_regressions+=1
        if row['available']:
            if previous_available is False:recoveries.append(row['sample'])
            if current is not None:outages.append(current);current=None
            if row['uptime'] is not None:
                if previous_uptime is not None and row['uptime']<previous_uptime:resets.append(row['sample'])
                previous_uptime=row['uptime']
        else:
            if current is None:current={'first_sample':row['sample'],'last_sample':row['sample'],'samples':0}
            current['last_sample']=row['sample'];current['samples']+=1
        previous_available=row['available']
    if current is not None:outages.append(current)
    stats={name:{'samples':len(values),'first':values[0] if values else None,'last':values[-1] if values else None,'min':min(values) if values else None,'max':max(values) if values else None,'net_change':values[-1]-values[0] if values else None} for name,values in metrics.items()}
    complete=len(valid)==requested and not invalid and not gaps and not unterminated
    warnings=[]
    if not complete:warnings.append('partial_or_invalid_collection')
    if invalid:warnings.append('invalid_rows')
    if gaps:warnings.append('nonsequential_samples')
    if unterminated:warnings.append('unterminated_last_line')
    if clock_regressions:warnings.append('wall_clock_regression')
    if any(len(values)<len(valid) for values in metrics.values()):warnings.append('resource_samples_missing')
    span=valid[-1]['observed_at']-valid[0]['observed_at'] if valid and not clock_regressions else None
    return {'schema_version':1,'kind':'health_observation_summary','requested_samples':requested,'observed_samples':len(valid),'interval_s':interval,
            'collection_complete':complete,'reachable_samples':sum(row['available'] for row in valid),'unreachable_samples':sum(not row['available'] for row in valid),
            'unreachable_spans':outages,'reachable_again_samples':recoveries,'uptime_reset_samples':resets,'wall_clock_regressions':clock_regressions,
            'observed_span_s':span,'duration_basis':'sample_wall_clock','metrics':stats,'invalid_line_numbers':invalid,'warnings':warnings,
            'result':'no_outage_or_restart_observed' if complete and not outages and not resets and not clock_regressions else 'review_needed',
            'continuous_availability_verified':False,'memory_leak_diagnosed':False,'reboot_verified':False}


def remote_reader(source):
    code="""import base64,hashlib,json,sys
try:
    with open(sys.argv[1],'rb') as stream:data=stream.read(8388609)
    if len(data)>8388608:result={'error':'too_large'}
    else:result={'kind':'health_log_transfer','schema_version':1,'encoding':'base64','bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'data':base64.b64encode(data).decode('ascii')}
except Exception:result={'error':'read_failed'}
sys.stdout.write('PHONE_ASSISTANT_HEALTH_V1 '+json.dumps(result,separators=(',',':'))+'\\n')
"""
    prefix='/data/data/com.termux/files/usr'
    env='export PREFIX='+prefix+' HOME=/data/data/com.termux/files/home TMPDIR='+prefix+'/tmp PATH='+prefix+'/bin:/system/bin LD_LIBRARY_PATH='+prefix+'/lib; '
    script=env+prefix+'/bin/python -c '+shlex.quote(code)+' '+shlex.quote(source)
    return 'run-as com.termux /system/bin/sh -c '+shlex.quote(script)


def parse_transfer(raw):
    if len(raw)>MAX_TRANSFER+65536:raise ValueError('采集返回内容超过允许大小')
    lines=raw.splitlines();frames=[line[len(TRANSFER_MARKER):] for line in lines if line.startswith(TRANSFER_MARKER)]
    if len(frames)!=1:raise ValueError('手机采集命令未返回有效日志数据；可能是Termux运行环境错误，原文件未改动')
    try:frame=json.loads(frames[0])
    except (ValueError,UnicodeError):raise ValueError('日志传输封装无效，原文件未改动') from None
    if not isinstance(frame,dict):raise ValueError('日志传输封装无效')
    if frame.get('error')=='too_large':raise ValueError('观察文件超过8MB')
    if frame.get('error'):raise ValueError('手机观察文件读取失败，原文件未改动')
    size=frame.get('bytes');digest=frame.get('sha256');encoded=frame.get('data')
    if frame.get('kind')!='health_log_transfer' or (type(frame.get('schema_version')) is not int or frame['schema_version']!=1) or frame.get('encoding')!='base64' or type(size) is not int or not 0<=size<=MAX_BYTES or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest) or not isinstance(encoded,str) or len(encoded)>MAX_TRANSFER:raise ValueError('日志传输校验信息无效')
    try:data=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise ValueError('日志传输编码无效') from None
    if len(data)!=size or hashlib.sha256(data).hexdigest()!=digest:raise ValueError('日志传输不完整或摘要不匹配，请重新采集；无需重新观察')
    return data,sum(bool(line.strip()) and not line.startswith(TRANSFER_MARKER) for line in lines)


def collect_latest(serial,adb=None,failure_dir=None):
    if not serial:raise ValueError('需要指定设备')
    if adb is None:
        def adb(*parts):
            try:result=subprocess.run(['adb','-s',serial,*parts],capture_output=True,timeout=40)
            except (OSError,subprocess.TimeoutExpired):raise ValueError('ADB只读采集未完成，请检查USB连接后重试') from None
            if result.returncode:raise ValueError('ADB只读采集失败，请检查USB连接及Termux访问权限')
            return result.stdout
    home='/data/data/com.termux/files/home/'
    script='for f in '+home+'assistant-health-????????-??????.jsonl; do if [ -f "$f" ]; then printf "%s\\n" "$f"; fi; done'
    command='run-as com.termux /system/bin/sh -c '+shlex.quote(script)
    listing=adb('shell',command)
    if len(listing)>65536:raise ValueError('观察文件列表过大')
    candidates=[line for line in listing.decode('utf-8').splitlines() if re.fullmatch(re.escape(home)+r'assistant-health-[0-9]{8}-[0-9]{6}\.jsonl',line)]
    if not candidates:raise ValueError('未找到标准命名的观察文件，请先在手机运行观察脚本')
    source=max(candidates);data,notices=parse_transfer(adb('shell','-T',remote_reader(source)))
    try:
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'observation.jsonl';path.write_bytes(data);report=summarize(path)
    except ValueError as error:
        directory=Path(failure_dir) if failure_dir is not None else ROOT/'device-results';directory.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix='health-input-',suffix='.jsonl',dir=directory)
        with os.fdopen(fd,'wb') as stream:stream.write(data)
        raise ValueError(str(error)+'；已保留电脑端原始副本：'+name+'（手机原文件未改动）') from None
    report['transport_verified']=True;report['transport_notice_lines']=notices
    report['source_log']=Path(source).name
    return report


def write_summary(report,path):
    output=Path(path).expanduser();output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('x',encoding='utf-8') as stream:
        os.chmod(output,0o600);stream.write(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('input',type=Path,nargs='?');parser.add_argument('--serial');parser.add_argument('--output',type=Path);args=parser.parse_args()
    if bool(args.input)==bool(args.serial):parser.error('请指定本地观察文件，或使用 --serial 只读采集手机最新观察文件')
    report=collect_latest(args.serial) if args.serial else summarize(args.input)
    if args.output:write_summary(report,args.output)
    print('有效采样：'+str(report['observed_samples'])+'/'+str(report['requested_samples'])+'；不可达：'+str(report['unreachable_samples'])+'；运行时长重置：'+str(len(report['uptime_reset_samples'])))
    print('汇总结果：'+report['result']+'。这是采样观察，不等于连续运行或重启验收。')
    if args.output:print('报告：'+str(args.output))
    else:print(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2))
    return 0 if report['result']=='no_outage_or_restart_observed' else 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError) as error:raise SystemExit('汇总未完成：'+str(error))

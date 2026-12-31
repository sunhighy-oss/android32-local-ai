"""Allowlisted, bounded local health snapshots. Never starts models or hardware."""
import math
import re
import shutil
import time
from pathlib import Path


def numeric(value):
    return value if type(value) in (int,float) and math.isfinite(value) and value>=0 else None


def memory(path):
    result={}
    try:
        with Path(path).open() as stream:text=stream.read(32768)
        for key in ('MemTotal','MemAvailable','VmRSS','VmHWM','Threads'):
            found=re.search(r'^'+key+r':\s+(\d+)(?:[ \t]+(kB))?[ \t]*$',text,re.M)
            if found:result[key]=int(found[1])*(1024 if found[2] else 1)
    except OSError:pass
    return result


def owned_process(process):
    if process is None:return {'state':'not_owned','memory':{}}
    try:
        if process.poll() is not None:return {'state':'exited','memory':{}}
        return {'state':'running','memory':memory('/proc/'+str(process.pid)+'/status')}
    except (OSError,AttributeError):return {'state':'unknown','memory':{}}


def resource(config,key,directory=False):
    value=config.get(key)
    if not isinstance(value,str) or not value:return {'present':False}
    try:
        path=Path(value).expanduser()
        if directory:return {'present':path.is_dir()}
        present=path.is_file()
        return {'present':present and path.stat().st_size>0,'bytes':path.stat().st_size if present else 0}
    except OSError:return {'present':False}


def snapshot(config,runtime,processes,home=None):
    # Do not add raw values from config, task dictionaries, exceptions or logs.
    data=Path(config['data_dir']);home=Path.home() if home is None else Path(home)
    warnings=[]
    try:
        usage=shutil.disk_usage(data);disk={'total_bytes':usage.total,'free_bytes':usage.free}
        if usage.free<512*1024*1024:warnings.append('storage_low')
    except OSError:disk={}
    system=memory('/proc/meminfo')
    if system.get('MemAvailable',256*1024*1024)<256*1024*1024:warnings.append('memory_low')
    resources={key:resource(config,key) for key in ('llama_bin','llama_model','whisper_bin','whisper_model','vosk_library','vosk_model_archive')}
    resources['vosk_model']=resource(config,'vosk_model',directory=True)
    commands={name:bool(shutil.which(name)) for name in ('ffmpeg','ffprobe','mpv','tesseract','termux-microphone-record','termux-camera-photo','termux-tts-speak')}
    startup={'boot_script_present':(home/'.termux/boot/20-phone-assistant').is_file(),
             'launcher_present':(home/'.phone-assistant/autostart.sh').is_file(),'configuration_reference_matches':None,
             'boot_execution_verified':False}
    try:
        with (home/'.phone-assistant/autostart.sh').open() as stream:launcher=stream.read(32768)
        startup['configuration_reference_matches']=str(Path(config['config_file'])) in launcher
    except OSError:pass
    sizes={}
    for name in ('server.log','llama.log','vision.log','vosk-resident.log','tasks.jsonl','tasks.previous.jsonl','reading.sqlite3','music.sqlite3'):
        try:
            path=data/name
            if path.is_file() and not path.is_symlink():sizes[name]=path.stat().st_size
        except OSError:pass
    # Runtime input is created by Engine.diagnostics with an explicit schema.
    owned={name:owned_process(proc) for name,proc in processes.items() if name in ('llm','vosk','vision','music')}
    if owned.get('llm',{}).get('state')=='exited':warnings.append('owned_model_exited')
    return {'schema_version':1,'service_version':'0.1.0','generated_at':time.time(),'backend_available':True,'runtime':runtime,
            'memory':{'system':system,'backend':memory('/proc/self/status')},'disk':disk,
            'resources':resources,'commands':commands,'owned_processes':owned,'startup':startup,
            'known_file_sizes':sizes,'warnings':warnings,
            'limits':['snapshot_only','external_services_not_probed','android_permissions_not_verified','battery_and_thermal_require_client','no_raw_logs_or_content']}

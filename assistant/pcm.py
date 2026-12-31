"""Narrow validation for foreground Android PCM uploads, without resampling."""
import io
import wave

MAX_PCM_UPLOAD=400000

def pcm_info(payload):
    if not isinstance(payload,bytes) or not 44<=len(payload)<=MAX_PCM_UPLOAD:raise ValueError('PCM录音大小无效')
    try:
        with wave.open(io.BytesIO(payload),'rb') as audio:
            rate=audio.getframerate();frames=audio.getnframes()
            if rate!=16000 or audio.getnchannels()!=1 or audio.getsampwidth()!=2 or audio.getcomptype()!='NONE':raise ValueError('只接受16kHz单声道16位PCM WAV')
            if not 4000<=frames<=160000:raise ValueError('PCM试用录音须为0.25至10秒')
            if len(audio.readframes(frames+1))!=frames*2:raise ValueError('PCM录音数据不完整')
    except (wave.Error,EOFError) as error:raise ValueError('PCM WAV格式错误：'+str(error)) from None
    return {'rate':rate,'channels':1,'frames':frames,'seconds':frames/rate,'bytes':len(payload)}

def capture_metrics(value):
    if not isinstance(value,dict):raise ValueError('PCM采音信息须为对象')
    result={}
    for key in ('session_ms','ready_ms','speech_window_ms','start_cue_ms','stop_cue_ms','endpoint_threshold_rms'):
        if key in value:
            if type(value[key]) is not int or not 0<=value[key]<=60000:raise ValueError('PCM时间信息无效')
            result[key]=value[key]
    for key in ('start_cue_ok','stop_cue_ok','auto_stop_enabled','speech_detected','streaming_enabled'):
        if key in value:
            if type(value[key]) is not bool:raise ValueError('PCM提示音信息无效')
            result[key]=value[key]
    if 'capture_ended_unix_ms' in value:
        if type(value['capture_ended_unix_ms']) is not int or not 0<=value['capture_ended_unix_ms']<=4102444800000:raise ValueError('PCM结束时间无效')
        result['capture_ended_unix_ms']=value['capture_ended_unix_ms']
    if 'stop_reason' in value:
        if value['stop_reason'] not in ('silence','manual','window_timeout'):raise ValueError('PCM结束原因无效')
        result['stop_reason']=value['stop_reason']
    if 'source' in value:
        if value['source'] not in ('VOICE_RECOGNITION','MIC'):raise ValueError('PCM采音源无效')
        result['source']=value['source']
    return result

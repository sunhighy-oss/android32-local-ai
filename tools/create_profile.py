#!/usr/bin/env python3
"""Generate a new conservative profile; do not overwrite files or start services."""
import argparse,json,os
from pathlib import Path

def profile(model,llama,music):
    return {'port':18765,'backend':'termux','model':'qwen2.5-0.5b-instruct','llm_url':'http://127.0.0.1:8081','vision_url':'http://127.0.0.1:8082','llama_model':str(Path(model).expanduser()),'llama_bin':str(Path(llama).expanduser()),'music_dir':str(Path(music).expanduser()),'threads':2,'context':1024,'record_seconds':6,'llm_autostart':False,'llm_prewarm':False,'speak':False,'wake_enabled':False,'asr_mode':'vosk','vosk_pcm_resident':True,'ocr_languages':'chi_sim+eng','whisper_bin':'','whisper_model':''}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--model',required=True);p.add_argument('--llama-bin',required=True);p.add_argument('--music-dir',required=True);a=p.parse_args()
    target=a.output.expanduser();target.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(str(target),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(profile(a.model,a.llama_bin,a.music_dir),f,ensure_ascii=False,indent=2)
    print('已生成新配置；没有启动服务。资源路径与播报/模型开关须逐项核对：'+str(target))
if __name__=='__main__':main()

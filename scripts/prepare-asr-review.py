#!/usr/bin/env python3
"""Organize already-authorized local WAV backups for private human review.

Never downloads/records/synthesizes audio. Only copies a backup when its SHA256
matches the selected benchmark sample. The generated page has no external URLs.
"""
import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import shutil

ROOT=Path(__file__).resolve().parent.parent

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def prepare(report_path,output,backup_root=ROOT/'device-results'):
    report=json.loads(Path(report_path).read_text());samples=report['benchmark']['samples'];rows=[];cards=[]
    output=Path(output);output.mkdir(parents=True,exist_ok=True,mode=0o700)
    for index,sample in enumerate(samples,1):
        ident=sample['task'];expected=sample['audio_sha256']
        if not re.fullmatch('[0-9a-f]{32}',ident) or not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('录音标识或摘要无效')
        source=next((p for p in Path(backup_root).glob('asr-deploy-*/'+ident+'.wav') if digest(p)==expected),None)
        if source is None:raise ValueError('没有匹配SHA256的本地备份：'+ident+'；未重建或替换缺失音频')
        target=output/('sample-'+str(index)+'.wav');shutil.copy2(source,target);target.chmod(0o600)
        rows.append({'task':ident,'audio_sha256':expected})
        before=sample.get('vosk',{}).get('text','');after=sample.get('whisper',{}).get('text','')
        cards.append('''<section><h2>录音 %d</h2><audio controls preload="none" src="sample-%d.wav"></audio>
<label>可辨程度 <select id="quality-%d"><option value="unknown">尚未核对</option><option value="clear">能辨认说话内容</option><option value="no_speech">没有可辨语音（可能有提示音或噪声）</option><option value="unclear">有声音，但听不清原话</option></select></label>
<textarea id="text-%d" rows="3" placeholder="只填写录音中实际听到的话，不填写原本打算说但没有录进去的内容"></textarea>
<details><summary>核对后再查看模型输出，避免被错字影响</summary><pre>Vosk：%s\nWhisper：%s</pre></details></section>'''%(index,index,index,index,html.escape(before),html.escape(after)))
    metadata=json.dumps(rows,ensure_ascii=False).replace('<','\\u003c')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>语音识别录音核对</title>
<style>body{font:18px system-ui;max-width:850px;margin:32px auto;padding:0 20px;background:#f4f6f8;color:#203340}section{background:white;padding:20px;margin:20px 0;border-radius:12px}audio,textarea{width:100%%;margin:12px 0}textarea{font:inherit;box-sizing:border-box}button,select{font:inherit;padding:10px}pre{white-space:pre-wrap}</style>
<h1>三段录音，本地核对</h1><p>页面不联网、不自动播放。请按录音里的实际声音标注；听不清就选“听不清”，不猜测。模型输出默认折叠。</p>
%s<button id="export">导出人工核对 JSON</button><p id="notice"></p>
<script>const rows=%s;
rows.forEach((row,i)=>{const text=document.getElementById('text-'+(i+1));text.oninput=()=>{const quality=document.getElementById('quality-'+(i+1));if(quality.value==='unknown'&&text.value.trim())quality.value='clear';};});
document.getElementById('export').onclick=()=>{const entries=[];
for(let i=0;i<rows.length;i++){const q=document.getElementById('quality-'+(i+1)).value;const t=document.getElementById('text-'+(i+1)).value.trim();
if(q==='unknown'){document.getElementById('notice').textContent='录音 '+(i+1)+' 尚未选择，请明确选择可辨程度后导出。';return;}
if(q==='clear'&&!t){document.getElementById('notice').textContent='请填写录音 '+(i+1)+' 实际听到的内容，或选择听不清。';return;}
entries.push({...rows[i],quality:q,text:q==='clear'?t:null});}
const value={schema_version:1,annotation_source:'human_local_audio_review',entries};
const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='asr-human-references.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
document.getElementById('notice').textContent='已导出JSON。尚未核对和听不清的条目不能用于准确率计算。';};</script></html>'''%(''.join(cards),metadata)
    (output/'index.html').write_text(page);(output/'index.html').chmod(0o600)
    (output/'source.json').write_text(json.dumps({'source_report':str(report_path),'samples':rows},ensure_ascii=False,indent=2)+'\n')
    return output/'index.html'

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--report',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    print(prepare(args.report,args.output))

if __name__=='__main__':main()

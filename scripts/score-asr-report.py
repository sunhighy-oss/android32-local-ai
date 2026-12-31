#!/usr/bin/env python3
"""Score existing ASR outputs against human-reviewed, SHA-bound annotations. No inference."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from assistant import media

def normalized(text):return ''.join(c for c in media.fold(text) if c.isalnum())
def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        new=[i]
        for j,y in enumerate(b,1):new.append(min(new[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=new
    return row[-1]

def score(report,annotations):
    samples={x['task']:x for x in report['benchmark']['samples']}
    engines=[key for key in ('vosk','whisper') if any(key in sample for sample in samples.values())]
    totals={key:{'speech_samples':0,'reference_characters':0,'character_edits':0,'exact_matches':0,'no_speech_samples':0,'false_activations':0} for key in engines}
    result={'normalization':'NFKC/casefold/alnum + '+('OpenCC t2s' if media._cc else 'project limited traditional-to-simplified fallback'),'note':'只对有明确人工原话的条目计字符错误；无可辨语音单列误触发；不代表日常总体准确率。','samples':[],'engines':totals}
    seen=set()
    for entry in annotations['entries']:
        ident=entry['task']
        if ident in seen or ident not in samples:raise ValueError('标注条目重复或不属于此报告')
        seen.add(ident);sample=samples[ident]
        if entry.get('audio_sha256')!=sample['audio_sha256']:raise ValueError('标注录音摘要与报告不匹配')
        quality=entry.get('quality');item={'task':ident,'quality':quality,'reference':entry.get('text'),'scores':{}}
        if quality not in ('unknown','unclear','clear','no_speech'):raise ValueError('标注可辨程度无效')
        if quality=='clear':
            if not isinstance(entry.get('text'),str) or not normalized(entry['text']):raise ValueError('可辨语音必须有人工原话')
            reference=normalized(entry['text'])
            for engine in engines:
                if engine not in sample:continue
                actual=normalized(sample[engine]['text']);edits=distance(reference,actual);total=totals[engine]
                total['speech_samples']+=1;total['reference_characters']+=len(reference);total['character_edits']+=edits;total['exact_matches']+=actual==reference
                item['scores'][engine]={'character_edits':edits,'reference_characters':len(reference),'cer':round(edits/len(reference),6)}
        elif quality=='no_speech':
            for engine in engines:
                if engine not in sample:continue
                false_activation=bool(normalized(sample[engine]['text']));totals[engine]['no_speech_samples']+=1;totals[engine]['false_activations']+=false_activation
                item['scores'][engine]={'false_activation':false_activation}
        else:item['excluded_from_scoring']=True
        result['samples'].append(item)
    for total in totals.values():total['cer']=round(total['character_edits']/total['reference_characters'],6) if total['reference_characters'] else None
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--report',type=Path,required=True);parser.add_argument('--references',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    result=score(json.loads(args.report.read_text()),json.loads(args.references.read_text()))
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result['engines'],ensure_ascii=False,indent=2))

if __name__=='__main__':main()

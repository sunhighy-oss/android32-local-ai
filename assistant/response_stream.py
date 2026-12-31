from .reply_policy import SentenceBudget,take_complete_sentence,previous_sentence_keys
"""Cancellable streaming HTTP child and an ordered sentence speech pipeline."""
import json
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time


def completion_events(url,payload,folder,cancel):
    folder=Path(folder)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=folder,suffix='.json') as request, tempfile.TemporaryFile() as errors:
        json.dump(payload,request,ensure_ascii=False);request.flush()
        process=subprocess.Popen([sys.executable,'-m','assistant.request','--stream',url,request.name,'180'],stdout=subprocess.PIPE,stderr=errors)
        events=queue.Queue(maxsize=64);stop=threading.Event()
        def reader():
            try:
                while not stop.is_set():
                    line=process.stdout.readline(65537)
                    if not line:break
                    if len(line)>65536:raise ValueError('模型流式事件过大')
                    event=json.loads(line)
                    while not stop.is_set():
                        try:events.put(event,timeout=.1);break
                        except queue.Full:pass
            except Exception as error:
                while not stop.is_set():
                    try:events.put({'type':'reader_error','error':str(error)},timeout=.1);break
                    except queue.Full:pass
        thread=threading.Thread(target=reader,daemon=True);thread.start();deadline=time.monotonic()+195
        try:
            while True:
                if cancel.is_set():raise RuntimeError('任务已取消')
                if time.monotonic()>deadline:raise RuntimeError('模型流式请求超时')
                try:event=events.get(timeout=.05)
                except queue.Empty:
                    if process.poll() is not None and not thread.is_alive():
                        errors.seek(0);raise RuntimeError('模型流式请求未完成：'+errors.read()[-1500:].decode('utf-8','replace'))
                    continue
                if event.get('type')=='reader_error':raise RuntimeError(event['error'])
                if event.get('type') not in ('delta','done','meta'):raise RuntimeError('模型流式事件类型无效')
                yield event
                if event['type']=='done':return
        finally:
            stop.set()
            if process.poll() is None:
                process.terminate()
                try:process.wait(2)
                except subprocess.TimeoutExpired:process.kill();process.wait()
            thread.join(1);process.stdout.close()


def take_sentence(text,final=False,first=False):
    end=re.search(r'[。！？!?；;\n]',text)
    if first:
        clause=re.search(r'[，,：:]',text[12:48])
        if clause:
            index=12+clause.end()
            if not end or index<end.end():return text[:index],text[index:]
    if end:return text[:end.end()],text[end.end():]
    if len(text)>=60:
        prefix=text[:60];split=max(prefix.rfind('，'),prefix.rfind(','),prefix.rfind('：'))
        index=split+1 if split>=12 else 60
        return text[:index],text[index:]
    if final:return text,''
    return '',text


class CancelPair:
    def __init__(self,user,local):self.user=user;self.local=local
    def is_set(self):return self.user.is_set() or self.local.is_set()


def reply_pipeline(events,speak,task,cancel,enabled=True,started=None,allow_repetition=False,policy=None,previous_text=''):
    started=time.monotonic() if started is None else started
    stop=threading.Event();finished=threading.Event();combined=CancelPair(cancel,stop)
    speech=queue.Queue(maxsize=16);spoken=[];speech_errors=[];speech_seconds=[0.0]
    task.update(response_streaming=True,stage='generating_and_speaking',tts_status='queued' if enabled else 'disabled')
    task.setdefault('timings',{})
    def consumer():
        while not combined.is_set():
            try:part=speech.get(timeout=.05)
            except queue.Empty:
                if finished.is_set():return
                continue
            if speech_errors:continue
            before=time.monotonic()
            try:
                if combined.is_set():return
                if 'tts_first_dispatch_s' not in task['timings']:task['timings']['tts_first_dispatch_s']=round(before-started,3)
                task['tts_status']='speaking';speak(part,combined);spoken.append(part)
            except Exception as error:
                if not combined.is_set():speech_errors.append(str(error))
            finally:speech_seconds[0]+=time.monotonic()-before
    thread=threading.Thread(target=consumer,daemon=True,name='reply-tts') if enabled else None
    if thread:thread.start()
    parts=[];pending='';seen=set();completed=False;limited=False;count=0;failure=None;budget=SentenceBudget(policy);complete_tts=bool((policy or {}).get('complete_sentence_tts'));previous_keys=previous_sentence_keys(previous_text)
    def deliver(part):
        if not part.strip():
            parts.append(part);return True
        key=re.sub(r'\W+','',part)
        if key in previous_keys:
            task['skipped_previous_sentences']=task.get('skipped_previous_sentences',0)+1;return True
        if not allow_repetition and len(key)>=12 and key in seen:
            task['response_limited']='repeated_sentence';task['warning']='已省略模型重复生成的段落。';return False
        seen.add(key);parts.append(part)
        if 'reply_first_new_sentence_s' not in task['timings']:task['timings']['reply_first_new_sentence_s']=round(time.monotonic()-started,3)
        if enabled:
            while not combined.is_set():
                try:speech.put(part.strip(),timeout=.05);break
                except queue.Full:pass
            if combined.is_set():raise RuntimeError('任务已取消')
        if budget.accept(part):
            task['response_limited']='focused_boundary' if (policy or {}).get('focus') else 'brief_boundary' if (policy or {}).get('mode')=='brief' else 'requested_sentence_boundary'
            task['llm_finish_reason']='local_sentence_boundary'
            task['warning']='已按所选角度补充，可选择其他角度。' if (policy or {}).get('focus') else '已简要回答，可选择详细展开。' if (policy or {}).get('mode')=='brief' else '已按指定句数收尾。'
            return False
        return True
    iterator=iter(events)
    try:
        for event in iterator:
            if combined.is_set():raise RuntimeError('任务已取消')
            if event['type']=='meta':
                phase=event.get('phase')
                if phase not in ('request_started','headers_received','first_content','stream_complete'):raise ValueError('模型计时阶段无效')
                details={k:event[k] for k in ('since_request_s','server_timings','usage','request_id') if k in event}
                details['observed_since_reply_s']=round(time.monotonic()-started,3)
                task.setdefault('llm_transport',{})[phase]=details
                continue
            if event['type']=='done':
                completed=True;task['llm_finish_reason']=event.get('finish_reason');break
            delta=event.get('text')
            if not isinstance(delta,str):raise ValueError('模型文字片段无效')
            count+=len(delta)
            if count>16000:raise ValueError('模型回答超过流式长度上限')
            if delta and 'llm_first_token_s' not in task['timings']:task['timings']['llm_first_token_s']=round(time.monotonic()-started,3)
            pending+=delta
            while True:
                part,tail=take_complete_sentence(pending) if complete_tts else take_sentence(pending,first=not parts)
                if not part:break
                pending=tail
                if not deliver(part):limited=True;pending='';break
            task['result']=''.join(parts)+('' if complete_tts else pending)
            if limited:break
        if not completed and not limited:raise RuntimeError('模型流式回答中断，未自动重试')
        if pending and complete_tts and task.get('llm_finish_reason')=='length':
            task['response_truncated']=True;task['unfinished_tail']=pending.strip()
        elif pending:deliver(pending)
        result=''.join(parts).strip();task['result']=result
        if not result:raise RuntimeError('未获得新的完整补充内容，请换个角度提问' if previous_keys else '模型未生成完整回答，请重新提问')
        if task.get('llm_finish_reason')=='length':task['response_truncated']=True;task['warning']='本段尚未展开完，可继续补充。' if complete_tts else '回答达到本次长度上限，可继续追问展开。'
    except Exception as error:
        failure=error;stop.set()
        task['warning']='回答中断；已收到的文字保留，已播报部分不会自动重播。'
    finally:
        close=getattr(iterator,'close',None)
        if close:
            try:close()
            except Exception as error:
                failure=failure or error;stop.set()
        task['stage']='reply_interrupted' if failure else 'speaking_remaining'
        task['timings']['llm_s']=round(time.monotonic()-started,3)
        finished.set();deadline=time.monotonic()+180
        if thread:
            while thread.is_alive():
                if cancel.is_set() or time.monotonic()>deadline:
                    stop.set()
                    if not cancel.is_set():speech_errors.append('分句播报等待超时')
                    break
                thread.join(.05)
            if stop.is_set():thread.join(3)
        task['timings']['reply_total_s']=round(time.monotonic()-started,3)
        if enabled:task['timings']['tts_s']=round(speech_seconds[0],3)
        task['tts_sentences_completed']=len(spoken)
        task['reply_stats']={'chars':len(task.get('result','')),'terminal_sentences':budget.sentences,'requested_sentences':(policy or {}).get('requested_sentences')}
        task['tts_status']='disabled' if not enabled else ('cancelled' if cancel.is_set() else 'partial_failed' if failure or speech_errors else 'completed')
        if speech_errors:task['warning']='回答文字已保留，分句播报失败：'+speech_errors[0]
    if cancel.is_set():raise RuntimeError('任务已取消')
    if failure:raise failure
    return task['result']

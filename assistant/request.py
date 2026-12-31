"""Isolated, cancellable model HTTP request with useful server error details."""
import json
import math
import time
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_json(url,payload,timeout=180):
    if not 1<=timeout<=3600:raise ValueError("模型请求超时须在1到3600秒之间")
    request=Request(url,data=payload,headers={'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=timeout) as response:
            body=response.read(4*1024*1024+1)
    except HTTPError as error:
        try:detail=error.read(65536).decode('utf-8','replace')
        finally:error.close()
        try:
            parsed=json.loads(detail);detail=parsed.get('error',parsed.get('message',detail))
            if isinstance(detail,dict):detail=detail.get('message') or json.dumps(detail,ensure_ascii=False)
        except (ValueError,AttributeError):pass
        raise ValueError('模型接口 HTTP '+str(error.code)+'：'+str(detail)[:1500]) from None
    except TimeoutError:
        raise ValueError('模型推理等待超过'+str(timeout)+'秒，请检查输入大小及视觉日志') from None
    except URLError as error:
        raise ValueError('无法连接模型接口：'+str(error.reason)) from None
    if len(body)>4*1024*1024:raise ValueError('模型响应过大')
    return json.loads(body)


def main():
    try:
        result=request_json(sys.argv[1],Path(sys.argv[2]).read_bytes(),int(sys.argv[3]) if len(sys.argv)>3 else 180)
        sys.stdout.write(json.dumps(result,ensure_ascii=False))
    except Exception as error:
        print('模型请求失败：'+str(error),file=sys.stderr);raise SystemExit(1)



def stream_events(url,payload,timeout=180,diagnostics=False):
    """Bounded OpenAI-compatible SSE parser; EOF alone is not successful completion."""
    if not 1<=timeout<=3600:raise ValueError('模型请求超时无效')
    request=Request(url,data=payload,headers={'Content-Type':'application/json','Accept':'text/event-stream'})
    total=0;data=[];finish=None;first=False;metrics={};usage={};request_id=None
    started=time.monotonic()
    def meta(phase):
        return {'type':'meta','phase':phase,'since_request_s':round(time.monotonic()-started,3)}
    if diagnostics:yield meta('request_started')
    with urlopen(request,timeout=timeout) as response:
        if diagnostics:yield meta('headers_received')
        if 'text/event-stream' not in response.headers.get('Content-Type',''):raise ValueError('模型未返回流式事件，请关闭试用开关使用原模式')
        while True:
            line=response.readline(65537);total+=len(line)
            if len(line)>65536 or total>4*1024*1024:raise ValueError('模型流式响应过大')
            if not line:raise ValueError('模型流式响应中断，未收到结束标记')
            line=line.rstrip(b'\r\n')
            if line:
                if line.startswith(b'data:'):data.append(line[5:].lstrip())
                continue
            if not data:continue
            event=b'\n'.join(data).decode('utf-8');data=[]
            if event=='[DONE]':
                if diagnostics:yield dict(meta('stream_complete'),server_timings=metrics,usage=usage,request_id=request_id)
                yield {'type':'done','finish_reason':finish};return
            value=json.loads(event)
            if diagnostics:
                ident=value.get('id')
                if isinstance(ident,str):request_id=ident[:128]
                for name in ('prompt_n','prompt_ms','prompt_per_token_ms','prompt_per_second','predicted_n','predicted_ms','predicted_per_token_ms','predicted_per_second','cache_n'):
                    number=(value.get('timings') or {}).get(name)
                    if type(number) in (int,float) and 0<=number<=1e12 and math.isfinite(number):metrics[name]=number
                for name in ('prompt_tokens','completion_tokens','total_tokens'):
                    number=(value.get('usage') or {}).get(name)
                    if type(number) is int and 0<=number<=10000000:usage[name]=number
            if value.get('error'):raise ValueError('模型流式接口错误：'+str(value['error'])[:1000])
            choices=value.get('choices',[])
            if not choices:continue
            choice=choices[0];content=(choice.get('delta') or {}).get('content')
            if content is not None:
                if not isinstance(content,str):raise ValueError('模型流式文字格式无效')
                if content:
                    if diagnostics and not first:yield meta('first_content')
                    first=True
                    yield {'type':'delta','text':content}
            if choice.get('finish_reason') is not None:finish=choice['finish_reason']


def stream_main():
    try:
        for event in stream_events(sys.argv[2],Path(sys.argv[3]).read_bytes(),int(sys.argv[4]),diagnostics=True):
            print(json.dumps(event,ensure_ascii=False),flush=True)
    except Exception as error:
        print('模型流式请求失败：'+str(error),file=sys.stderr);raise SystemExit(1)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--stream':stream_main()
    else:main()

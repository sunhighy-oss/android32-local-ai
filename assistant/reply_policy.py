"""Explicit response length preferences with protection for structured requests."""
import re


def build_policy(user,style='brief'):
    if style not in ('brief','detailed'):raise ValueError('回答篇幅选项无效')
    negative=r'不(?:用|必|需要)|无(?:需|须)|不要'
    cleaned=re.sub('(?:'+negative+r')(?:详细展开|详细|展开|长篇)(?:回答|介绍|说明)?','简短',user)
    explicit_short=bool(re.search(r'简短|简要|简述|简答|简单回答|简单点|一句话|一两句|不要展开',cleaned))
    detail=bool(re.search(r'详细|展开|完整|逐字|原文|背诵|长篇|代码|清单|步骤|教程|表格|分别|对比|比较|所有|全部|列出|分步',cleaned))
    count=None
    match=re.search(r'(?:用|共|分|以|只要)?\s*([一二两三四五六七八九十]{1,3}|[1-9][0-9]?)\s*句话',cleaned)
    if match:
        value=match.group(1).replace('两','二')
        if value.isdigit():count=int(value)
        elif '十' in value:
            left,_,right=value.partition('十')
            if len(left)<=1 and len(right)<=1 and (not left or left in '一二三四五六七八九') and (not right or right in '一二三四五六七八九'):count=(('一二三四五六七八九'.index(left)+1) if left else 1)*10+(('一二三四五六七八九'.index(right)+1) if right else 0)
        elif len(value)==1:count='一二三四五六七八九'.index(value)+1
    mode='detailed' if detail or (count and count>3) or (style=='detailed' and not explicit_short) else 'brief'
    structured=bool(re.search(r'代码|原文|逐字|背诵|清单|步骤|教程|表格|分别|对比|比较|所有|全部|列出|分步',cleaned))
    return {'mode':mode,'selected_style':style,'requested_sentences':count,'target_chars':60 if mode=='brief' else None,
            'max_sentences':count or 2,'max_tokens':128 if mode=='brief' else 160,'boundary_stop':(mode=='brief' or bool(count)) and not structured,'complete_sentence_tts':mode=='detailed' and not structured}


def policy_prompt(policy,compact=True):
    # Stable system prefix lets the server reuse earlier conversation tokens across styles.
    prompt='手机离线助手。默认60字内，先答重点；不确定就说明，按要求展开。'
    if not compact:prompt='你是手机离线助手。先直接回答，避免铺垫、重复和Markdown。不确定就说明，不要编造。'+prompt
    return prompt


def take_complete_sentence(text):
    guard=SentenceBudget({})
    for index,char in enumerate(text):
        guard.accept(char)
        if not guard.stack and (guard.boundary or re.search(r'[。！？!?][”’"\')\]】）]+$',text[:index+1])):
            return text[:index+1],text[index+1:]
    return '',text


def previous_sentence_keys(text):
    keys=set()
    while text:
        part,tail=take_complete_sentence(text)
        if not part:break
        key=re.sub(r'\W+','',part)
        if len(key)>=12:keys.add(key)
        text=tail
    return keys


class SentenceBudget:
    """Stop only outside balanced quotes/brackets and after terminal punctuation."""
    def __init__(self,policy):
        self.policy=policy or {};self.stack=[];self.sentences=0;self.chars=0;self.boundary=False;self.previous=''
    def accept(self,text):
        pairs={'“':'”','‘':'’','（':'）','(':')','[':']','【':'】'}
        for char in text:
            self.chars+=1
            if char in pairs:self.stack.append(pairs[char]);self.boundary=False
            elif self.stack and char==self.stack[-1]:self.stack.pop();self.boundary=False
            elif char=='"':
                if self.stack and self.stack[-1]=='"':self.stack.pop()
                else:self.stack.append('"')
                self.boundary=False
            elif char=="'" and ((self.stack and self.stack[-1]=="'") or not (self.previous.isascii() and self.previous.isalnum())):
                if self.stack and self.stack[-1]=="'":self.stack.pop()
                else:self.stack.append("'")
                self.boundary=False
            elif char in '。！？!?' and not self.stack:
                if not self.boundary:self.sentences+=1
                self.boundary=True
            elif not char.isspace():self.boundary=False
            self.previous=char
        if not self.policy.get('boundary_stop') or not self.boundary or self.stack:return False
        if self.sentences>=self.policy.get('max_sentences',2):return True
        return not self.policy.get('requested_sentences') and self.chars>=self.policy.get('target_chars',60)

"""Local topic hints only: no model call and no claim that every angle is applicable."""
import re
from .media import fold


def checked_focus(value):
    if not isinstance(value,str):raise ValueError('补充角度须为文字')
    label=value.strip()
    if not 1<=len(label)<=30 or any(ord(c)<32 for c in label):raise ValueError('补充角度须为1至30字且不含换行')
    key=re.sub(r'\s+',' ',fold(label)).casefold().strip(' ，。！？!?.,;；:：')
    if not any(char.isalnum() for char in key):raise ValueError('请填写具体补充角度')
    return label,key


def focus_suggestions(question):
    text=fold(question)
    if re.search(r'红楼梦|水浒传|三国演义|西游记|小说|文学',text):
        return ['人物关系','故事主线','写作特色']
    return ['补充背景','举例说明','解释细节']


def structured_focus(label):
    return bool(re.search(r'代码|逐字|原文|背诵|完整清单|所有步骤|表格|列表|列出',label))

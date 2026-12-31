"""Navigation over existing text: never rechunk or rewrite the imported document."""
from bisect import bisect_right
import re

HEADING=re.compile(r'^[ \t]*(?P<title>第[零〇一二两三四五六七八九十百千0-9]{1,12}[章节回卷部篇][^\r\n]{0,70}|(?:chapter|part|section)[ \t]+[0-9ivxlcdm]+(?:[ \t:：.][^\r\n]{0,70})?)[ \t]*$',re.M|re.I)


def utf16_index(text,offset):
    if type(offset) is not int or offset<0:raise ValueError('段内位置无效')
    units=0
    for index,char in enumerate(text):
        if units==offset:return index
        units+=2 if ord(char)>0xffff else 1
        if units>offset:raise ValueError('段内位置不能切断完整字符')
    if units==offset:return len(text)
    raise ValueError('段内位置无效')


def preview(text,offset=0):
    start=utf16_index(text,offset)
    return ' '.join(text[start:start+80].split())[:80]


def navigation(rows,kind,styled=()):
    if not rows:return []
    starts=[];cursor=0
    for row in rows:starts.append(cursor);cursor+=len(row['text'])
    def locate(absolute):
        index=min(len(rows)-1,bisect_right(starts,absolute)-1)
        local=max(0,absolute-starts[index]);row=rows[index]
        return row['number'],len(row['text'][:local].encode('utf-16-le'))//2
    entries={};begin=0
    while begin<len(rows):
        end=begin+1
        while end<len(rows) and rows[end]['section']==rows[begin]['section']:end+=1
        text=''.join(row['text'] for row in rows[begin:end]);section=rows[begin]['section'] or '正文'
        title=section;source='page' if kind=='pdf' else 'section'
        first=next((line.strip() for line in text.splitlines() if line.strip()),'')
        if kind=='epub' and first and len(first)<=80:title=section+' · '+first
        entries[(rows[begin]['number'],0)]={'title':title[:120],'source':source}
        for match in HEADING.finditer(text):
            position,offset=locate(starts[begin]+match.start('title'))
            entries[(position,offset)]={'title':match.group('title').strip()[:120],'source':'heading'}
        begin=end
    for item in styled:
        entries[(item['position'],item['offset'])]={'title':item['title'][:120],'source':'word_heading'}
    result=[];row_map={r['number']:r for r in rows}
    for (position,offset),item in sorted(entries.items()):
        row=row_map.get(position)
        if row is not None:result.append(dict(item,position=position,offset=offset,preview=preview(row['text'],offset)))
    return result


def docx_headings(path,rows):
    """Match common Word heading styles onto already-stored body text only."""
    import zipfile
    import xml.etree.ElementTree as ET
    body_rows=[r for r in rows if r['section']=='正文']
    if not body_rows:return []
    with zipfile.ZipFile(path) as bundle:
        if sum(i.file_size for i in bundle.infolist())>100*1024*1024:raise ValueError('DOCX解压内容过大')
        def xml(name):
            if bundle.getinfo(name).file_size>16*1024*1024:raise ValueError('DOCX章节过大')
            return ET.fromstring(bundle.read(name))
        def local(node):return node.tag.rsplit('}',1)[-1]
        def attr(node,name):return next((v for k,v in node.attrib.items() if k.rsplit('}',1)[-1]==name),'')
        def outline(node):return any(local(n)=='outlineLvl' and attr(n,'val') in ('0','1','2','3','4','5') for n in node.iter())
        styles={}
        if 'word/styles.xml' in bundle.namelist():
            for style in xml('word/styles.xml'):
                if local(style)=='style':styles[attr(style,'styleId')]=style
        def heading_style(ident,seen=()):
            if ident in seen or len(seen)>20:return False
            if re.fullmatch(r'(?:heading|标题)\s*[1-6]',ident,re.I):return True
            style=styles.get(ident)
            if style is None:return False
            if outline(style):return True
            for node in style:
                if local(node)=='name' and re.fullmatch(r'(?:heading|标题)\s*[1-6]',attr(node,'val'),re.I):return True
                if local(node)=='basedOn' and heading_style(attr(node,'val'),(*seen,ident)):return True
            return False
        def paragraphs(node):
            if local(node) in ('del','moveFrom'):return
            if local(node)=='p':yield node;return
            for child in node:yield from paragraphs(child)
        def text(node):
            name=local(node)
            if name in ('del','moveFrom','instrText','delText'):return ''
            if name=='t':return node.text or ''
            if name in ('br','cr'):return '\n'
            if name=='tab':return '\t'
            return ''.join(text(child) for child in node)
        starts=[];total=0
        for row in body_rows:starts.append(total);total+=len(row['text'])
        body=''.join(r['text'] for r in body_rows);cursor=0;found=[]
        for paragraph in paragraphs(xml('word/document.xml')):
            value=text(paragraph).strip()
            if not value:continue
            at=body.find(value,cursor)
            if at<0:continue
            cursor=at+len(value)
            properties=next((n for n in paragraph if local(n)=='pPr'),None)
            if properties is None:continue
            styled=outline(properties) or any(local(n)=='pStyle' and heading_style(attr(n,'val')) for n in properties)
            if styled and len(value)<=120:
                index=min(len(body_rows)-1,bisect_right(starts,at)-1);row=body_rows[index]
                offset=len(row['text'][:at-starts[index]].encode('utf-16-le'))//2
                found.append({'position':row['number'],'offset':offset,'title':' '.join(value.split())})
        return found

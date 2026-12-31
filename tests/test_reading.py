import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from assistant.reading import ReadingLibrary,chunks,extract,decode_text


class ReadingTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.library=ReadingLibrary(self.root)
    def tearDown(self):self.temp.cleanup()
    def test_export_text_preserves_parsed_body_and_all_reading_state(self):
        import hashlib
        text=('第一章 😀 Greek Ελληνικά\n保留空格  和标点。\n'*30)+'末尾'
        path=self.root/'export.txt';path.write_text(text);book=self.library.import_file(path,'export.txt');ident=book['id'];self.library.progress(ident,1,2,'story');self.library.add_bookmark(ident,1,2,'位置');self.library.archive(ident,True)
        before=self.library.book(ident);marks=self.library.bookmarks(ident);out=io.BytesIO();info=self.library.export_text(ident,out)
        self.assertEqual(out.getvalue(),text.encode('utf-8'));self.assertEqual(info,{'bytes':len(text.encode('utf-8')),'sha256':hashlib.sha256(text.encode('utf-8')).hexdigest()})
        self.assertEqual(self.library.book(ident),before);self.assertEqual(self.library.bookmarks(ident),marks)
        with patch('assistant.reading.MAX_EXPORT',1):
            with self.assertRaisesRegex(ValueError,'8MB'):self.library.export_text(ident,io.BytesIO())
        with self.assertRaises(ValueError):self.library.export_text('f'*64,io.BytesIO())
    def test_find_multiple_hits_cursor_overlap_and_utf16(self):
        path=self.root/'find.txt';path.write_text('😀aaaa');book=self.library.import_file(path,'find.txt');ident=book['id'];self.library.progress(ident,0,2,'story');before=self.library.book(ident)
        first=self.library.find(ident,'aa',limit=2);self.assertEqual([h['offset'] for h in first['items']],[2,3]);self.assertTrue(first['has_more'])
        second=self.library.find(ident,'aa',first['next_position'],first['next_offset'],2);self.assertEqual([h['offset'] for h in second['items']],[4]);self.assertFalse(second['has_more']);self.assertEqual(self.library.book(ident),before)
        self.assertEqual(self.library.find(ident,'不存在')['items'],[])
        for args in ({'query':''},{'query':'x'*81},{'query':'aa','limit':0},{'query':'aa','limit':True},{'query':'aa','after_position':-1,'after_offset':0},{'query':'aa','after_position':0,'after_offset':1}):
            with self.subTest(args=args),self.assertRaises(ValueError):self.library.find(ident,**args)
    def test_find_next_batch_cross_chunk_hits_have_no_duplicates(self):
        path=self.root/'many-hits.txt';path.write_text('前'*219+'重复词'+('😀 重复词 '*25));book=self.library.import_file(path,'many.txt');ident=book['id']
        first=self.library.find(ident,'重复词');self.assertEqual(len(first['items']),20);self.assertTrue(first['has_more'])
        second=self.library.find(ident,'重复词',first['next_position'],first['next_offset']);self.assertEqual(len(second['items']),6);self.assertFalse(second['has_more'])
        positions=[(item['position'],item['offset']) for page in (first,second) for item in page['items']];self.assertEqual(len(set(positions)),26);self.assertEqual(positions,sorted(positions))
        for page in (first,second):
            for hit in page['items']:
                parts=self.library.page(ident,hit['position'],2)['parts'];suffix=parts[0]['text'].encode('utf-16-le')[hit['offset']*2:].decode('utf-16-le')+''.join(p['text'] for p in parts[1:]);self.assertTrue(suffix.startswith('重复词'))
    def test_search_hit_offsets_use_utf16_for_emoji_and_cross_chunk_positions(self):
        path=self.root/'hit.txt'
        for text,query in [('😀'+'甲'*218+'跨段关键词后文。','跨段关键词'),('😀开头 Public TEXT。','public text')]:
            with self.subTest(query=query):
                path.write_text(text);book=self.library.import_file(path,'命中位置.txt');before=self.library.book(book['id'])
                hit=next(item for item in self.library.catalog(query,scope='all')['books'] if item['id']==book['id'])
                parts=self.library.page(book['id'],hit['search_position'],2)['parts'];prefix=parts[0]['text'].encode('utf-16-le')[hit['search_offset']*2:].decode('utf-16-le')+''.join(p['text'] for p in parts[1:])
                self.assertTrue(self.library.search_fold(prefix).startswith(query));self.assertEqual(self.library.book(book['id']),before)
        from contextlib import closing
        with closing(self.library.connect()) as db:
            db.execute('DELETE FROM chunks WHERE book=?',(book['id'],));db.executemany('INSERT INTO chunks VALUES(?,?,?,?)',[(book['id'],0,'同一节','😀前'),(book['id'],1,'同一节','跨'),(book['id'],2,'同一节','界目标')]);db.commit()
        hit=next(item for item in self.library.catalog('跨界',scope='all')['books'] if item['id']==book['id'])
        self.assertEqual((hit['search_position'],hit['search_offset']),(1,0))
    def test_content_search_crosses_chunks_and_preserves_original_preview_and_state(self):
        path=self.root/'body.txt';text='甲'*219+'跨段关键词 Public TEXT。'+'乙'*300;path.write_text(text)
        book=self.library.import_file(path,'普通文档.txt');ident=book['id'];self.library.progress(ident,0,2,'story');before=self.library.book(ident)
        self.assertEqual(self.library.catalog('跨段关键词')['total'],0)
        result=self.library.catalog('跨段关键词',scope='all');self.assertEqual(result['total'],1);self.assertIn('跨段关键词',result['books'][0]['search_preview'])
        result=self.library.catalog('public text',scope='all');self.assertIn('Public TEXT',result['books'][0]['search_preview'])
        self.assertEqual(self.library.book(ident),before);self.assertEqual(''.join(p['text'] for p in self.library.page(ident,0,100)['parts']),text)
        self.library.archive(ident,True);self.assertEqual(self.library.catalog('跨段关键词',scope='all')['total'],0)
        self.assertEqual(self.library.catalog('跨段关键词',scope='all',archived=True)['total'],1)
        with patch('assistant.reading.time.monotonic',side_effect=[0,6]):
            with self.assertRaisesRegex(ValueError,'未返回部分'):self.library.catalog('跨段关键词',scope='all',archived=True)
        with self.assertRaises(ValueError):self.library.catalog(scope='unknown')
    def test_content_search_does_not_join_different_sections_and_paginates_title_hits(self):
        from contextlib import closing
        path=self.root/'section.txt';path.write_text('边界目标');book=self.library.import_file(path,'独立文档.txt')
        with closing(self.library.connect()) as db:
            db.execute('DELETE FROM chunks WHERE book=?',(book['id'],));db.executemany('INSERT INTO chunks VALUES(?,?,?,?)',[(book['id'],0,'第一节','边界'),(book['id'],1,'第二节','目标')]);db.commit()
        self.assertEqual(self.library.catalog('边界目标',scope='all')['total'],0)
        for i in range(6):
            path.write_text('正文'+str(i));self.library.import_file(path,'查找_'+str(i)+'.txt')
        first=self.library.catalog('查找_',limit=2,scope='all');second=self.library.catalog('查找_',start=2,limit=2,scope='all');last=self.library.catalog('查找_',start=99,limit=2,scope='all')
        self.assertEqual(first['total'],6);self.assertEqual(last['start'],4)
        ids=[b['id'] for p in (first,second,last) for b in p['books']];self.assertEqual(len(set(ids)),6)
    def test_archive_restore_reimport_preserves_body_marks_and_progress_clock(self):
        path=self.root/'archive.txt';path.write_text('第一章 保存\n需要保留的正文。'*30)
        item=self.library.import_file(path,'archive.txt');ident=item['id'];self.library.progress(ident,1,2,'story');self.library.add_bookmark(ident,1,2,'续读')
        before=self.library.book(ident);parts=self.library.page(ident,0,100)['parts'];marks=self.library.bookmarks(ident)
        archived=self.library.archive(ident,True,False);self.assertEqual(archived,dict(before,archived=1))
        self.assertEqual(self.library.catalog()['total'],0);self.assertEqual(self.library.books(),[])
        self.assertEqual(self.library.catalog('archive',archived=True)['books'][0]['id'],ident)
        self.assertEqual(self.library.page(ident,0,100)['parts'],parts);self.assertEqual(self.library.bookmarks(ident),marks)
        with self.assertRaisesRegex(ValueError,'已改变'):self.library.archive(ident,False,False)
        self.assertEqual(ReadingLibrary(self.root).book(ident)['archived'],1)
        self.assertEqual(self.library.archive(ident,False,True),before)
        self.library.archive(ident,True);self.assertEqual(self.library.import_file(path,'same-content.txt'),before)
        for value in (1,'true',None):
            with self.subTest(value=value),self.assertRaises(ValueError):self.library.archive(ident,value)
        with self.assertRaises(ValueError):self.library.catalog(archived='1')
    def test_archive_column_migration_keeps_existing_progress(self):
        import sqlite3
        from contextlib import closing
        old=self.root/'old';old.mkdir()
        with closing(sqlite3.connect(old/'reading.sqlite3')) as db:
            db.executescript("CREATE TABLE books(id TEXT PRIMARY KEY,title TEXT,format TEXT,characters INTEGER,chunks INTEGER,position INTEGER DEFAULT 0,offset INTEGER DEFAULT 0,style TEXT DEFAULT 'normal',updated REAL,warning TEXT DEFAULT '');CREATE TABLE chunks(book TEXT,number INTEGER,section TEXT,text TEXT,PRIMARY KEY(book,number));")
            db.execute('INSERT INTO books VALUES(?,?,?,?,?,?,?,?,?,?)',('a'*64,'旧书','txt',3,1,0,2,'story',123,''));db.execute('INSERT INTO chunks VALUES(?,?,?,?)',('a'*64,0,'正文','旧文字'));db.commit()
        upgraded=ReadingLibrary(old);book=upgraded.book('a'*64);self.assertEqual((book['archived'],book['offset'],book['updated']),(0,2,123));self.assertEqual(upgraded.catalog()['total'],1)
    def test_rename_preserves_content_progress_sync_clock_and_bookmarks(self):
        path=self.root/'rename.txt';path.write_text('第一章 开始\n原文与阅读进度😀。'*30)
        book=self.library.import_file(path,'old.txt');ident=book['id'];self.library.progress(ident,1,2,'story')
        self.library.add_bookmark(ident,1,2,'我的位置')
        before=self.library.book(ident);parts=self.library.page(ident,0,100)['parts'];marks=self.library.bookmarks(ident)
        renamed=self.library.rename(ident,' 我的标题 ','old.txt')
        expected=dict(before,title='我的标题');self.assertEqual(renamed,expected);self.assertEqual(self.library.book(ident),expected)
        self.assertEqual(self.library.page(ident,0,100)['parts'],parts);self.assertEqual(self.library.bookmarks(ident),marks)
        self.assertEqual(self.library.import_file(path,'original-file.txt')['title'],'我的标题')
        self.assertEqual(ReadingLibrary(self.root).book(ident)['title'],'我的标题')
        with self.assertRaisesRegex(ValueError,'已改变'):self.library.rename(ident,'overwrite','old.txt')
        for invalid in ('','  ','x'*81,'../file','a\\b','a\nb',chr(0xd800)):
            with self.subTest(title=repr(invalid)),self.assertRaises(ValueError):self.library.rename(ident,invalid)
        self.assertEqual(self.library.book(ident),expected)
    def test_catalog_search_pagination_literal_characters_and_saved_progress(self):
        from contextlib import closing
        with closing(self.library.connect()) as conn:
            conn.executemany('INSERT INTO books(id,title,format,characters,chunks,updated) VALUES(?,?,?,?,?,?)',[(format(i,'064x'),'文档 '+str(i)+'.txt','txt',1,1,5) for i in range(125)])
            conn.execute('UPDATE books SET title=? WHERE id=?',('100%_Notes.txt',format(2,'064x')));conn.commit()
        first=self.library.catalog('',0,50);second=self.library.catalog('',50,50);third=self.library.catalog('',100,50)
        self.assertEqual([len(p['books']) for p in (first,second,third)],[50,50,25]);self.assertEqual(first['total'],125)
        ids=[book['id'] for page in (first,second,third) for book in page['books']];self.assertEqual(len(set(ids)),125);self.assertEqual(ids,sorted(ids,reverse=True))
        self.assertEqual(self.library.catalog('%_')['total'],1);self.assertEqual(self.library.catalog('notes')['total'],1)
        self.assertEqual(self.library.catalog("' OR 1=1 --")['total'],0)
        self.assertEqual(self.library.catalog('文档')['total'],124)
        self.assertEqual(self.library.catalog('',1000,50)['start'],100)
        self.assertEqual(self.library.catalog('不存在',100,50)['start'],0)
        path=self.root/'resume.txt';path.write_text('保存我的阅读进度。')
        book=self.library.import_file(path,'续读.txt');self.library.progress(book['id'],0,2,'story')
        before=self.library.book(book['id']);self.library.catalog('续读');self.assertEqual(self.library.book(book['id']),before)
        for kwargs in ({'start':-1},{'start':True},{'limit':0},{'limit':101},{'query':'x'*81}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):self.library.catalog(**kwargs)
    def test_verbatim_chunks_never_drop_or_rewrite_source(self):
        text=('第一句。Hello world!\n还有emoji😀和空格  。\n'*100)+'末尾'
        pieces=list(chunks(text));self.assertEqual(''.join(pieces),text);self.assertTrue(all(len(p)<=220 for p in pieces))
    def test_encodings_bookmark_survive_reimport_and_restart(self):
        original='你好😀，这是一本书。\n第二段。'*50
        path=self.root/'book.txt';path.write_bytes(original.encode('utf-16'))
        book=self.library.import_file(path,'book.txt');self.assertEqual(book['characters'],len(original))
        self.library.progress(book['id'],1,2,'story')
        reopened=ReadingLibrary(self.root).import_file(path,'another-name.txt')
        self.assertEqual((reopened['position'],reopened['offset'],reopened['style']),(1,2,'story'))
        page=self.library.page(book['id'],0,100)
        self.assertEqual(''.join(part['text'] for part in page['parts']),original)
        self.assertEqual(decode_text('简体中文'.encode('gb18030')),'简体中文')
    def test_epub_reads_spine_order_and_omits_scripts_and_markup(self):
        path=self.root/'book.epub'
        with zipfile.ZipFile(path,'w') as bundle:
            bundle.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
            bundle.writestr('OPS/book.opf','<package><manifest><item id="a" href="a.xhtml"/><item id="b" href="b.xhtml"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
            bundle.writestr('OPS/a.xhtml','<html><head><title>不朗读标题元数据</title></head><body><p>第二章 &amp; 结尾</p><script>bad()</script></body></html>')
            bundle.writestr('OPS/b.xhtml','<html><body><p>第一章</p></body></html>')
        book=self.library.import_file(path,'中文.epub');text=''.join(p['text'] for p in self.library.page(book['id'])['parts'])
        self.assertLess(text.index('第一章'),text.index('第二章'));self.assertNotIn('bad()',text);self.assertNotIn('元数据',text);self.assertIn('&',text)
    def test_invalid_positions_and_empty_documents_are_rejected(self):
        path=self.root/'a.txt';path.write_text('😀你好')
        book=self.library.import_file(path,'a.txt')
        for position,offset,style in ((-1,0,'normal'),(2,0,'normal'),(0,99,'normal'),(0,0,'unknown')):
            with self.assertRaises(ValueError):self.library.progress(book['id'],position,offset,style)
        with self.assertRaises(ValueError):self.library.page('../private')
        self.library.progress(book['id'],book['chunks'],0,'deep')
        path.write_text('  \n')
        with self.assertRaisesRegex(ValueError,'没有'):self.library.import_file(path,'empty.txt')
        with self.assertRaises(ValueError):self.library.import_file(path,'data.exe')
    def test_missing_pdf_parser_has_actionable_error(self):
        with patch.dict('sys.modules',{'pypdf':None}):
            with self.assertRaisesRegex(ValueError,'install-reading-support'):extract(self.root/'test.pdf','pdf')
    def test_pdf_pages_stay_in_order_and_scans_are_not_silently_skipped(self):
        import types
        page=lambda text:types.SimpleNamespace(extract_text=lambda:text)
        reader=types.SimpleNamespace(is_encrypted=False,pages=[page('第一页'),page('第二页')])
        module=types.SimpleNamespace(PdfReader=lambda path:reader)
        with patch.dict('sys.modules',{'pypdf':module}):
            self.assertEqual(extract('x.pdf','pdf'),[('第1页','第一页'),('第2页','第二页')])
            reader.pages.append(page(''))
            self.assertEqual(extract('x.pdf','pdf')[-1],('第3页',''))
            path=self.root/'partially-scanned.pdf';path.write_bytes(b'pdf sample')
            book=self.library.import_file(path,'partially-scanned.pdf');self.assertIn('1页',book['warning'])
            self.assertIn('OCR',book['warning'])
            reader.is_encrypted=True
            with self.assertRaisesRegex(ValueError,'加密'):extract('x.pdf','pdf')

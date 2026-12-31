import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from assistant.reading import ReadingLibrary
from assistant.reader_navigation import utf16_index
from assistant.config import load
from assistant.core import Engine
from assistant.maintenance import runtime_lock


class ReaderNavigationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.lib=ReadingLibrary(self.root)
    def tearDown(self):self.tmp.cleanup()
    def book(self,text,name='sample.txt'):
        path=self.root/name;path.write_text(text);return self.lib.import_file(path,name)
    def test_navigation_crosses_chunks_without_rewriting_text_or_progress(self):
        text='开场说明'*80+'\n第一章 开始\n'+'正文😀'*90+'\n第二章 继续\n'+'后续内容'*90+'\nChapter 3 More\nEnglish text.'
        book=self.book(text);self.lib.progress(book['id'],1,2,'story');before=self.lib.book(book['id'])
        result=self.lib.navigation(book['id']);titles=[i['title'] for i in result['items']]
        self.assertIn('第一章 开始',titles);self.assertIn('第二章 继续',titles)
        self.assertIn('Chapter 3 More',titles)
        for entry in result['items']:
            if entry['source']=='heading':
                part=self.lib.page(book['id'],entry['position'],1)['parts'][0]['text']
                self.assertTrue(part[utf16_index(part,entry['offset']):].startswith(entry['title']))
        self.assertEqual(self.lib.book(book['id']),before)
        self.assertEqual(''.join(p['text'] for p in self.lib.page(book['id'],0,100)['parts']),text)
        self.assertEqual(len(self.lib.navigation(book['id'],0,1)['items']),1)
        with self.assertRaises(ValueError):self.lib.navigation(book['id'],-1)
    def test_word_heading_styles_reimport_preserves_existing_positions(self):
        path=self.root/'styled.docx'
        document='''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:r><w:t>准备工作</w:t></w:r></w:p>
<w:p><w:r><w:t>前面的说明😀。</w:t></w:r></w:p>
<w:p><w:pPr><w:pStyle w:val="H1"/></w:pPr><w:r><w:t>准备工作</w:t></w:r></w:p>
<w:p><w:r><w:t>需要阅读的正文。</w:t></w:r></w:p>
<w:p><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:r><w:t>进一步探索</w:t></w:r></w:p>
</w:body></w:document>'''
        styles='<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:styleId="H1"><w:name w:val="heading 1"/></w:style></w:styles>'
        with zipfile.ZipFile(path,'w') as z:z.writestr('word/document.xml',document);z.writestr('word/styles.xml',styles)
        book=self.lib.import_file(path,'styled.docx');before=''.join(p['text'] for p in self.lib.page(book['id'])['parts'])
        headings=[i for i in self.lib.navigation(book['id'])['items'] if i['source']=='word_heading']
        self.assertEqual([h['title'] for h in headings],['准备工作','进一步探索'])
        self.assertGreater(headings[0]['offset'],0)
        self.lib.progress(book['id'],0,2,'deep');saved=self.lib.book(book['id'])
        with closing(self.lib.connect()) as db:db.execute('DELETE FROM reader_headings');db.commit()
        self.lib.import_file(path,'same-again.docx')
        self.assertEqual(self.lib.book(book['id']),saved)
        self.assertEqual(len([i for i in self.lib.navigation(book['id'])['items'] if i['source']=='word_heading']),2)
        self.assertEqual(''.join(p['text'] for p in self.lib.page(book['id'])['parts']),before)
    def test_epub_spine_navigation_has_titles_and_is_not_claimed_as_full_toc(self):
        path=self.root/'sample.epub'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('META-INF/container.xml','<container><rootfile full-path="book.opf"/></container>')
            z.writestr('book.opf','<package><manifest><item id="a" href="a.xhtml"/><item id="b" href="b.xhtml"/></manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>')
            z.writestr('a.xhtml','<html><body><h1>故事开始</h1><p>原文甲。</p></body></html>')
            z.writestr('b.xhtml','<html><body><h1>继续探索</h1><p>原文乙。</p></body></html>')
        book=self.lib.import_file(path,'sample.epub');result=self.lib.navigation(book['id'])
        self.assertEqual(result['total'],2);self.assertIn('故事开始',result['items'][0]['title'])
        self.assertIn('继续探索',result['items'][1]['title']);self.assertEqual(result['items'][0]['source'],'section')
    def test_bookmarks_utf16_duplicate_rename_delete_and_restart(self):
        book=self.book('😀这里是正文。'*30);other=self.book('另一份正文。','other.txt')
        with self.assertRaises(ValueError):self.lib.add_bookmark(book['id'],0,1)
        mark=self.lib.add_bookmark(book['id'],0,2,'重要位置');self.assertFalse(mark['duplicate'])
        self.assertTrue(self.lib.add_bookmark(book['id'],0,2,'另一个名字')['duplicate'])
        self.lib.edit_bookmark(book['id'],mark['id'],'重新命名')
        reopened=ReadingLibrary(self.root);items=reopened.bookmarks(book['id'])['items'];self.assertEqual(items[0]['label'],'重新命名')
        self.assertTrue(items[0]['preview'].startswith('这里'))
        self.assertFalse(reopened.edit_bookmark(other['id'],mark['id'],delete=True)['deleted'])
        self.assertEqual(reopened.bookmarks(book['id'])['total'],1)
        self.assertTrue(reopened.edit_bookmark(book['id'],mark['id'],delete=True)['deleted'])
        self.assertFalse(reopened.edit_bookmark(book['id'],mark['id'],delete=True)['deleted'])
        with self.assertRaises(ValueError):self.lib.add_bookmark(book['id'],book['chunks'],0)
        with self.assertRaises(ValueError):self.lib.add_bookmark(book['id'],0,0,'bad\nname')
    def test_bookmark_count_is_bounded_but_duplicate_is_idempotent(self):
        book=self.book('字'*150)
        for offset in range(100):self.lib.add_bookmark(book['id'],0,offset)
        self.assertTrue(self.lib.add_bookmark(book['id'],0,0)['duplicate'])
        with self.assertRaisesRegex(ValueError,'100'):self.lib.add_bookmark(book['id'],0,100)
    def test_bookmarks_are_in_database_backup_and_restore(self):
        config=load(self.root/'config.json');config['llm_prewarm']=False;engine=Engine(config)
        try:
            path=self.root/'backup.txt';path.write_text('需要保留书签的文字。')
            book=engine.reading.import_file(path,'backup.txt');mark=engine.reading.add_bookmark(book['id'],0,2,'备份中的书签')
            saved=engine.maintenance.snapshot();engine.reading.edit_bookmark(book['id'],mark['id'],delete=True)
            with runtime_lock(config['config_file']):engine.maintenance.restore(saved['id'],True)
            self.assertEqual(engine.reading.bookmarks(book['id'])['items'][0]['label'],'备份中的书签')
        finally:engine.close()

    def test_archive_status_survives_validated_backup_restore(self):
        config=load(self.root/'archive-config.json');config['llm_prewarm']=False;engine=Engine(config)
        try:
            path=self.root/'archived.txt';path.write_text('归档也保留正文和进度。')
            book=engine.reading.import_file(path,'archived.txt');engine.reading.progress(book['id'],0,2,'story');engine.reading.archive(book['id'],True)
            saved=engine.maintenance.snapshot();engine.reading.archive(book['id'],False)
            with runtime_lock(config['config_file']):engine.maintenance.restore(saved['id'],True)
            restored=engine.reading.book(book['id']);self.assertEqual((restored['archived'],restored['offset']),(1,2));self.assertEqual(engine.reading.catalog()['total'],0)
        finally:engine.close()

    def test_old_database_migration_preserves_text_and_progress(self):
        book=self.book('第一章 原有文档\n正文内容。'*30);self.lib.progress(book['id'],1,2,'story');before=self.lib.book(book['id'])
        original=self.lib.page(book['id'],0,100)['parts']
        with closing(self.lib.connect()) as db:
            db.execute('DROP TABLE reader_bookmarks');db.execute('DROP TABLE reader_headings');db.commit()
        upgraded=ReadingLibrary(self.root)
        self.assertEqual(upgraded.book(book['id']),before);self.assertEqual(upgraded.page(book['id'],0,100)['parts'],original)
        self.assertFalse(upgraded.add_bookmark(book['id'],1,2,'升级后书签')['duplicate'])

"""Read-only unit tests of completeness signals, including short legitimate acts."""
import sys
from pathlib import Path
from io import BytesIO
import unittest
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'data/legal-dataset-study'))
try:
    from audit_document_completeness import screen, extract, parse_dataset_id
finally:
    sys.path.pop(0)


class CompletenessTests(unittest.TestCase):
    def test_short_order(self):
        text = 'CHỦ TỊCH NƯỚC\nCăn cứ luật\nNAY CÔNG BỐ:\nPháp lệnh A.\nĐã được Quốc hội thông qua.'
        self.assertEqual(screen(text, {'loai_van_ban':'Lệnh'})['status'], 'PASS')
        self.assertEqual(screen(text.split('Đã được')[0], {'loai_van_ban':'Lệnh'})['status'], 'REVIEW')

    def test_title_only(self):
        title = 'Về việc ban hành quy chế phối hợp trong việc đăng ký thế chấp'
        self.assertEqual(screen(title, {'title':title})['status'], 'HOLD')
        self.assertNotEqual(screen(title+'\nĐiều 1. Quy định cụ thể.', {'title':title})['status'], 'HOLD')

    def test_broken_middle(self):
        for body, reason in [('Điều 1. A\nĐiều 3. B','ARTICLE_GAP'),
                             ('Điều 3. B','CHECK_START'), ('Danh sách gồm có:', 'ABRUPT_END')]:
            self.assertIn(reason,screen(body, {'loai_van_ban':'Luật'})['reasons'])

    def test_formatting(self):
        for body in ['Điều 1. A\nĐiều2. B\nĐiều 3. C.-',
                     'Điều 1. A\nĐiều 13 mới\nĐiều 2. B./-']:
            found = screen(body, {'loai_van_ban':'Quyết định'})['reasons']
            self.assertNotIn('ARTICLE_GAP',found)
            self.assertNotIn('ABRUPT_END',found)

    def test_indented_articles(self):
        body = '- Điều 1: A    Điều 2. B\nĐiều 3. C'
        self.assertEqual(screen(body, {})['articles'], 3)

    def test_attachment(self):
        title='Điều 1. Ban hành kèm theo Quyết định này bảng giá.'
        self.assertIn('CHECK_ATTACHMENT',screen(title, {})['reasons'])
        self.assertNotIn('CHECK_ATTACHMENT',screen(title+'\nPHỤ LỤC\nMức thu', {})['reasons'])

    def test_table(self):
        doc=Document()
        doc.add_table(rows=1, cols=1).cell(0,0).text='Giá trị bảng'
        data=BytesIO()
        doc.save(data)
        self.assertEqual(extract(data.getvalue()),('Giá trị bảng',1,''))

    def test_empty_and_pointer(self):
        self.assertEqual(screen('', {})['status'],'HOLD')
        self.assertEqual(extract(b'version https://git-lfs.github.com/spec/v1')[2],'LFS_POINTER')

    def test_uuid(self):
        key='b6af8290-49e5-11f1-a584-a703e3944d3a'
        self.assertEqual(parse_dataset_id('62_2026_QD-'+key+'.docx'),key)

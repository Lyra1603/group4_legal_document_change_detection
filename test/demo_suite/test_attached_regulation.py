"""V1 = a Quyết định plus the Quy định it issues, both numbered from Điều 1."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.document_processing.parser.legal_structure_parser import parse_docx
from backend.app.schemas.report_validation import validate_report
from backend.demo import app
from test.demo_suite.test_web_demo import docx

NUMBER = '22/2012/QĐ-UBND'
HEAD = (f'Số: {NUMBER}', 'QUYẾT ĐỊNH', 'Ban hành Quy định ký quỹ')
MAIN = ('Điều 1. Ban hành kèm theo Quyết định này Quy định ký quỹ.', 'Điều 2. Hiệu lực sau 10 ngày.', 'Điều 3. Chánh Văn phòng thi hành.')
SIGNED = ('TM. ỦY BAN NHÂN DÂN\nCHỦ TỊCH',)
ATTACHED = ('QUY ĐỊNH', 'Về ký quỹ', f'(Ban hành kèm theo Quyết định số {NUMBER})', 'Chương I', 'QUY ĐỊNH CHUNG',
            'Điều 1. Phạm vi', 'Áp dụng cho dự án.', 'Điều 2. Mức ký quỹ', '1. Mức cũ.', '2. Mức hai.', 'Điều 3. Hoàn trả', 'Điều 4. Xử lý')


def parse(*paragraphs):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'v1.docx'
        path.write_bytes(docx(*paragraphs))
        return parse_docx(path, document_id='v1')


def labels(articles):
    return [a['label'] for a in articles]


class ParserTests(unittest.TestCase):
    def test_attachment_is_kept_apart_from_the_main_articles(self):
        for signed in (SIGNED, ('Nơi nhận:\n- Như Điều 3;',), ()):
            with self.subTest(signed=signed):
                tree = parse(*HEAD, *MAIN, *signed, *ATTACHED)
                self.assertEqual(labels(tree['articles']), ['1', '2', '3'])
                self.assertEqual([(a['title'], labels(a['articles'])) for a in tree['attachments']],
                                 [('QUY ĐỊNH', ['1', '2', '3', '4'])])
                self.assertNotIn('Phạm vi', tree['articles'][-1]['full_text'])
                self.assertIn('AFTER_BODY', {x['region'] for x in tree['outside'] if 'Phạm vi' in x['text']})

    def test_a_title_without_a_new_article_1_is_not_an_attachment(self):
        self.assertEqual(parse(*HEAD, *MAIN, 'QUY ĐỊNH', 'Điều 4. Tiếp theo.')['attachments'], [])

    def test_a_model_charter_inside_an_appendix_is_not_an_attachment(self):
        tree = parse(*HEAD, *MAIN, *SIGNED, 'PHỤ LỤC I', 'ĐIỀU LỆ', 'Điều 1. Mẫu.')
        self.assertEqual((labels(tree['articles']), tree['attachments']), (['1', '2', '3'], []))

    def test_article_headings_with_a_colon(self):
        tree = parse('Điều 1: Thành lập Tổ công tác.', 'Điều 2: Nhiệm vụ:', '1. Kiểm tra.')
        self.assertEqual(labels(tree['articles']), ['1', '2'])
        self.assertEqual(tree['articles'][0]['heading'], 'Thành lập Tổ công tác.')

    def test_a_signature_sample_does_not_end_the_document(self):
        for sample in ('TM. ỦY BAN NHÂN DÂN', 'Nơi nhận:'):
            with self.subTest(sample=sample):
                tree = parse('Điều 1. Một.', 'Điều 2. Cách ghi:', sample, 'CHỦ TỊCH', 'Điều 3. Ba.', *SIGNED, 'Nguyễn Văn A')
                self.assertEqual(labels(tree['articles']), ['1', '2', '3'])
                self.assertIn('CHỦ TỊCH', tree['articles'][1]['full_text'])
                self.assertNotIn('Nguyễn Văn A', tree['articles'][2]['full_text'])


class LinkerTests(unittest.TestCase):
    def link(self, *s, attached=ATTACHED):
        base, amendment = docx(*HEAD, *MAIN, *SIGNED, *attached), docx(*s)
        with TestClient(app) as client:
            response = client.post('/api/compare', files={'doc_v1': ('v1.docx', base), 'doc_s': ('s.docx', amendment)})
        self.assertEqual(response.status_code, 200, response.text[:500])
        report = response.json(); validate_report(report)
        return [(a['target_locator'], a['applicability'], a['before_text'])
                for a in (r['amendment'] for r in report['results'])]

    def test_the_named_part_is_changed(self):
        change = ('1. Sửa đổi Điều 2 như sau:', '“Điều 2. Mới.”')
        attached = [('Điều 2 (Quy định kèm theo)', 'APPLIES', 'Điều 2. Mức ký quỹ\n1. Mức cũ.\n2. Mức hai.')]
        self.assertEqual(self.link(f'Điều 1. Sửa đổi một số điều của Quy định ký quỹ ban hành kèm theo Quyết định số {NUMBER}', *change), attached)
        self.assertEqual(self.link(f'Điều 1. Sửa đổi một số điều của Quyết định số {NUMBER}', '1. Sửa đổi Điều 2, Chương I Quy định như sau:', '“Điều 2. Mới.”'), attached)
        self.assertEqual(self.link(f'Điều 1. Sửa đổi một số điều của Quyết định số {NUMBER}', *change),
                         [('Điều 2', 'APPLIES', 'Điều 2. Hiệu lực sau 10 ngày.')])

    def test_an_unclear_part_is_held_only_when_both_have_the_address(self):
        scope = f'Điều 1. Sửa đổi một số điều của Quyết định số {NUMBER} ban hành quy định về ký quỹ'
        held, = self.link(scope, '1. Sửa đổi Điều 2 như sau:', '“Điều 2. Mới.”')
        self.assertEqual(held[1:], ('UNRESOLVED', None))
        self.assertEqual(self.link(scope, '1. Sửa đổi khoản 1 Điều 2 như sau:', '“1. Mới.”'),
                         [('Điều 2 / khoản 1 (Quy định kèm theo)', 'APPLIES', '1. Mức cũ.')])

    def test_an_article_only_the_attachment_has(self):
        self.assertEqual(self.link(f'Điều 1. Sửa đổi một số điều của Quyết định số {NUMBER}', '1. Bãi bỏ Điều 4.'),
                         [('Điều 4 (Quy định kèm theo)', 'APPLIES', 'Điều 4. Xử lý')])

    def test_a_named_attachment_never_falls_back_to_the_decision(self):
        short = ATTACHED[:7]  # the Quy định has only Điều 1
        found, = self.link(f'Điều 1. Sửa đổi một số điều của Quy định ký quỹ ban hành kèm theo Quyết định số {NUMBER}',
                           '1. Bãi bỏ Điều 3.', attached=short)
        self.assertEqual(found[1:], ('UNRESOLVED', None))

    def test_a_new_article_is_added_to_the_attachment(self):
        found, = self.link(f'Điều 1. Sửa đổi một số điều của Quy định ký quỹ ban hành kèm theo Quyết định số {NUMBER}',
                           '1. Bổ sung Điều 2a vào sau Điều 2 như sau:', '“Điều 2a. Thêm.”')
        self.assertTrue(found[0].startswith('Điều 2a') and found[0].endswith('(Quy định kèm theo)'), found)
        self.assertEqual(found[1], 'APPLIES')


if __name__ == '__main__':
    unittest.main()

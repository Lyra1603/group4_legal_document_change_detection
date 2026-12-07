"""Literal document-scope replacements: source occurrences, no inferred text."""
import unittest
from fastapi.testclient import TestClient
from backend.demo import app
from backend.app.schemas.report_validation import validate_report
from test.demo_suite.test_web_demo import base_docx,amendment_docx,docx

class WholePhraseTests(unittest.TestCase):
    def compare(self,base,s):
        with TestClient(app) as c:
            response=c.post('/api/compare',files={'doc_v1':('v1.docx',base),'doc_s':('s.docx',s)})
        self.assertEqual(response.status_code,200,response.text[:500]);r=response.json();validate_report(r);return r

    def test_every_occurrence_has_distinct_position_and_independent_diff(self):
        report=self.compare(base_docx('Điều 2. Thẩm quyền','1. Cơ quan cũ và Cơ quan cũ.','Điều 3. Khác','Cơ quan cũ.'),
            amendment_docx('Thay cụm từ “Cơ quan cũ” bằng cụm từ “Cơ quan mới”.'))
        self.assertEqual(len(report['results']),3)
        self.assertEqual(len({r['amendment']['target_locator'] for r in report['results']}),3)
        for r in report['results']:
            a=r['amendment'];self.assertEqual(a['before_text'].count('Cơ quan cũ')-a['after_text'].count('Cơ quan cũ'),1)
            self.assertEqual(a['after_basis'],'DERIVED');self.assertIsNotNone(r['text_diff']);self.assertTrue(a['needs_review'])

    def test_quoted_document_words_do_not_override_inherited_target(self):
        report=self.compare(base_docx('Điều 2. Nội dung','Văn bản B được áp dụng.'),
            amendment_docx('Thay cụm từ “Văn bản B” bằng cụm từ “Văn bản C”.'))
        self.assertIsNotNone(report['results'][0]['text_diff'])

    def test_wrong_or_unknown_document_never_applies(self):
        for s in [docx('Điều 1. Sửa đổi','Thay cụm từ “Cũ” bằng cụm từ “Mới”.'),
                  docx('Điều 1. Sửa đổi một số điều của Văn bản B','Thay cụm từ “Cũ” bằng cụm từ “Mới”.')]:
            report=self.compare(base_docx('Điều 2. Nội dung','Cũ.'),s)
            self.assertTrue(all(r['text_diff'] is None for r in report['results']))
            self.assertTrue(all(r['amendment']['after_text'] is None for r in report['results']))

    def test_no_match_is_explicit_not_fabricated(self):
        report=self.compare(base_docx('Điều 2. Nội dung','Không có cụm từ đó.'),
            amendment_docx('Thay cụm từ “Cơ quan cũ” bằng cụm từ “Cơ quan mới”.'))
        self.assertEqual(len(report['results']),1)
        self.assertIsNone(report['results'][0]['text_diff'])
        self.assertIn('PHRASE_NOT_FOUND',{w['code'] for w in report['warnings']})

    def test_unowned_header_match_is_preserved_for_review(self):
        report=self.compare(docx('Văn bản mẫu A','Cơ quan cũ','Điều 2. Nội dung','Nội dung khác.'),
            amendment_docx('Thay cụm từ “Cơ quan cũ” bằng cụm từ “Cơ quan mới”.'))
        self.assertIsNone(report['results'][0]['text_diff'])
        self.assertIn('PHRASE_OWNER_NOT_UNIQUE',{w['code'] for w in report['warnings']})


    def test_match_limit_is_explicit_without_partial_application(self):
        report=self.compare(base_docx('Điều 2. Nội dung','Cũ '*501),
            amendment_docx('Thay cụm từ “Cũ” bằng cụm từ “Mới”.'))
        self.assertEqual(len(report['results']),1)
        self.assertIsNone(report['results'][0]['text_diff'])
        self.assertIn('PHRASE_MATCH_LIMIT',{w['code'] for w in report['warnings']})

if __name__=='__main__':unittest.main()

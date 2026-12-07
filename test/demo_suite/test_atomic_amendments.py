"""Real API regressions for atomic operations; no provider calls."""
import unittest
from fastapi.testclient import TestClient
from backend.demo import app
from backend.app.schemas.report_validation import validate_report
from test.demo_suite.test_web_demo import base_docx,amendment_docx

class AtomicAmendmentTests(unittest.TestCase):
    def compare(self,base,*s):
        with TestClient(app) as client:
            response=client.post('/api/compare',files={'doc_v1':('v1.docx',base),'doc_s':('s.docx',amendment_docx(*s))})
        self.assertEqual(response.status_code,200,response.text[:500])
        report=response.json();validate_report(report);return report

    def test_mixed_clause_changes_have_separate_source_bound_results(self):
        report=self.compare(base_docx('Điều 3. Quyền','6. Nội dung cũ.'),
            'Sửa đổi khoản 6 và bổ sung khoản 6a, 6b Điều 3 như sau:',
            '“6. Nội dung mới.','6a. Quyền thứ nhất.','6b. Quyền thứ hai.”')
        values=[r['amendment'] for r in report['results']]
        self.assertEqual([v['operation'] for v in values],['AMEND','ADD','ADD'])
        self.assertEqual([v['after_text'] for v in values],['6. Nội dung mới.','6a. Quyền thứ nhất.','6b. Quyền thứ hai.'])
        self.assertEqual(len({v['amendment_id'] for v in values}),3)
        self.assertEqual(len({v['instruction']['quote'] for v in values}),1)
        self.assertTrue(all(r['text_diff'] is not None for r in report['results']))
        self.assertTrue(all(v['needs_review'] for v in values))
        self.assertIsNone(values[1]['before_text'])
        self.assertEqual(values[1]['target_unit_ids'],[])

    def test_repeal_has_known_absence_and_real_before(self):
        report=self.compare(base_docx('Điều 4. Thẩm quyền','1. Quy định cũ.','2. Quy định bị bãi bỏ.'),
            'Sửa đổi khoản 1 và bãi bỏ khoản 2 Điều 4 như sau:','“1. Quy định mới.”')
        amended,repealed=report['results']
        self.assertEqual(repealed['amendment']['operation'],'REPEAL')
        self.assertEqual(repealed['amendment']['after_basis'],'ABSENT')
        self.assertIsNone(repealed['amendment']['after_text'])
        self.assertIn('Quy định bị bãi bỏ.',repealed['amendment']['before_text'])
        self.assertIsNotNone(repealed['text_diff'])
        self.assertEqual(report['status'],'PARTIAL')

    def test_added_article_requires_absent_target_and_existing_anchor(self):
        for base,usable in [(base_docx('Điều 19. Cũ','Nội dung cũ.'),True),
            (base_docx('Điều 18. Cũ','Nội dung cũ.'),False),
            (base_docx('Điều 19. Cũ','Cũ.','Điều 19a. Đã tồn tại','Nội dung.'),False)]:
            with self.subTest(usable=usable):
                report=self.compare(base,'Bổ sung Điều 19a vào sau Điều 19:','“Điều 19a. Mới','1. Quy định mới.”')
                r,=report['results'];self.assertEqual(r['text_diff'] is not None,usable)
                self.assertIsNone(r['amendment']['before_text'])
                if usable:self.assertIn('sau Điều 19',r['amendment']['target_locator'])

    def test_ambiguous_payload_or_unparsed_mixed_command_never_applied(self):
        for command,payload in [
            ('Sửa đổi khoản 6 và bổ sung khoản 6a Điều 3 như sau:','“6. Mới.\n7. Nhãn sai.”'),
            ('Sửa đổi khoản 6 và bổ sung 6a Điều 3 như sau:','“6. Mới.\n6a. Không rõ.”'),
            ('Sửa đổi khoản 6 và bổ sung khoản 6a Điều 3 như sau:','“6. Mới.\n6a. Thứ nhất.\n6a. Trùng.”')]:
            with self.subTest(command=command,payload=payload):
                report=self.compare(base_docx('Điều 3. Quyền','6. Cũ.'),command,payload)
                self.assertTrue(all(r['text_diff'] is None for r in report['results']))
                self.assertTrue(all(r['amendment']['after_text'] is None for r in report['results']))

    def test_repeal_list_does_not_require_quote(self):
        report=self.compare(base_docx('Điều 7. Quyền','1. Giữ nguyên.','2. Bỏ hai.','3. Bỏ ba.'),'Bãi bỏ các khoản 2, 3 Điều 7.')
        self.assertEqual(len(report['results']),2)
        self.assertTrue(all(r['amendment']['operation']=='REPEAL' and r['amendment']['after_basis']=='ABSENT' for r in report['results']))
        self.assertTrue(all(r['text_diff'] is not None for r in report['results']))

    def test_atomic_operations_still_require_verified_document_identity(self):
        report=self.compare(base_docx('Điều 3. Quyền','6. Cũ.'),
            'Sửa đổi khoản 6 và bổ sung khoản 6a Điều 3 của Văn bản B như sau:',
            '“6. Mới.','6a. Thêm.”')
        self.assertTrue(all(r['text_diff'] is None for r in report['results']))
        self.assertTrue(all(r['amendment']['before_text'] is None for r in report['results']))


    def test_single_added_article_rejects_another_peer_heading(self):
        for other in ('Điều 19b. Điều khác', 'Điều 19a. Tiêu đề bị lặp'):
            with self.subTest(other=other):
                report = self.compare(base_docx('Điều 19. Nội dung cũ', 'Nội dung cũ.'),
                    'Bổ sung Điều 19a vào sau Điều 19:',
                    '“Điều 19a. Điều mới', '1. Nội dung 19a.', other, '1. Nội dung ngoài phạm vi.”')
                result, = report['results']
                self.assertIsNone(result['text_diff'])
                self.assertIsNone(result['amendment']['after_text'])
                self.assertTrue(result['amendment']['needs_review'])

    def test_clause_payload_rejects_embedded_article_heading(self):
        report = self.compare(base_docx('Điều 3. Nội dung cũ', '6. Nội dung cũ.'),
            'Sửa đổi khoản 6 và bổ sung khoản 6a Điều 3 như sau:',
            '“6. Nội dung sửa đổi.', '6a. Nội dung thêm.', 'Điều 4. Điều khác.”')
        self.assertTrue(report['results'])
        self.assertTrue(all(result['text_diff'] is None for result in report['results']))

if __name__=='__main__':unittest.main()

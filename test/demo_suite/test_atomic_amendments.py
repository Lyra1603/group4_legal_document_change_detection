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

    def test_implicit_new_article_list_preserves_quoted_payload(self):
        report = self.compare(base_docx('Điều 12. Cũ', 'Nội dung cũ.'),
            'Bổ sung các Điều 12a, 12b và 12đ như sau:',
            '“Điều 12 a. Mới', '1. Nội dung a.', 'Điều 12b. Mới',
            '1. Nội dung b.', 'Điều 12đ. Mới', '1. Nội dung đ.”')
        results = report['results']
        self.assertEqual(len(results), 3)
        for row, label, payload in zip(results, ('12a', '12b', '12đ'), (
                'Điều 12 a. Mới\n1. Nội dung a.', 'Điều 12b. Mới\n1. Nội dung b.', 'Điều 12đ. Mới\n1. Nội dung đ.')):
            item = row['amendment']
            self.assertEqual(item['target_locator'], f'Điều {label} (sau Điều 12)')
            self.assertEqual((item['operation'], item['after_basis']), ('ADD', 'QUOTED'))
            self.assertEqual(item['after_text'], payload)
            self.assertTrue(any(e['document_id'] == 's' and e['quote'] == payload for e in item['evidence']))
            self.assertTrue(any(e['document_id'] == 'v1' and 'Điều 12.' in e['quote'] for e in item['evidence']))
            self.assertIsNone(item['before_text'])
            self.assertEqual(item['target_unit_ids'], [])
            self.assertTrue(item['needs_review'])
            self.assertIsNotNone(row['text_diff'])

    def test_implicit_article_failures_show_no_diff_or_payload(self):
        for base, command, payload, code in [
            (('Điều 11. Cũ', 'Cũ.'), 'Bổ sung Điều 12a như sau:', ('“Điều 12a. Mới.”',), 'ADD_ANCHOR_NOT_UNIQUE'),
            (('Điều 12. Cũ', 'Cũ.', 'Điều 12. Trùng', 'Trùng.'), 'Bổ sung Điều 12a như sau:',
             ('“Điều 12a. Mới.”',), 'ADD_ANCHOR_NOT_UNIQUE'),
            (('Điều 12. Cũ', 'Cũ.', 'Điều 12a. Đã có'), 'Bổ sung Điều 12a như sau:',
             ('“Điều 12a. Mới.”',), 'ADD_TARGET_EXISTS'),
            (('Điều 12. Cũ', 'Cũ.'), 'Bổ sung các Điều 12a, 12b như sau:',
             ('“Điều 12b. Mới', 'Điều 12a. Mới.”'), 'QUOTED_TARGET_MISMATCH'),
            (('Điều 12. Cũ', 'Cũ.'), 'Bổ sung Điều 12a như sau:',
             ('“Điều 12a. Mới', 'Điều 13. Ngoài phạm vi.”'), 'QUOTED_TARGET_MISMATCH'),
            (('Điều 12. Cũ', 'Cũ.'), 'Bổ sung Điều 12a như sau:',
             ('“Điều 12a. Chưa đóng',), 'UNSUPPORTED_INSTRUCTION'),
        ]:
            with self.subTest(code=code, base=base):
                report = self.compare(base_docx(*base), command, *payload)
                row, = report['results']
                self.assertIsNone(row['text_diff'])
                self.assertIsNone(row['amendment']['after_text'])
                self.assertTrue(row['amendment']['needs_review'])
                self.assertIn(code, {warning['code'] for warning in report['warnings']})

    def test_new_article_without_anchor_phrase_sits_after_the_same_numbered_article(self):
        """"Bổ sung Điều 10a như sau:" is how 08/2014/TT-BTP adds articles to 05/2011/TT-BTP."""
        report = self.compare(base_docx('Điều 10. Cũ', 'Nội dung cũ.'),
            'Bổ sung Điều 10a như sau:', '“Điều 10a. Mới', '1. Quy định mới.”')
        result, = report['results']
        self.assertIsNotNone(result['text_diff'])
        self.assertEqual(result['amendment']['operation'], 'ADD')
        self.assertEqual(result['amendment']['target_locator'], 'Điều 10a (sau Điều 10)')
        self.assertIsNone(result['amendment']['before_text'])
        self.assertEqual(result['amendment']['after_text'], 'Điều 10a. Mới\n1. Quy định mới.')

    def test_a_list_of_new_articles_is_split_by_its_own_headings(self):
        """The source writes "Điều 12 a." for Điều 12a; the payload stays verbatim."""
        report = self.compare(base_docx('Điều 12. Cũ', 'Nội dung cũ.'),
            'Bổ sung các Điều 12a, 12b và 12đ như sau:',
            '“Điều 12 a. Thứ nhất', '1. Nội dung a.', 'Điều 12b. Thứ hai', '1. Nội dung b.',
            'Điều 12đ. Thứ ba', '1. Nội dung đ.”')
        values = [row['amendment'] for row in report['results']]
        self.assertEqual([value['target_locator'] for value in values],
                         ['Điều 12a (sau Điều 12)', 'Điều 12b (sau Điều 12)', 'Điều 12đ (sau Điều 12)'])
        self.assertEqual([value['after_text'] for value in values],
                         ['Điều 12 a. Thứ nhất\n1. Nội dung a.', 'Điều 12b. Thứ hai\n1. Nội dung b.',
                          'Điều 12đ. Thứ ba\n1. Nội dung đ.'])
        self.assertTrue(all(row['text_diff'] is not None for row in report['results']))

    def test_new_article_lists_that_do_not_match_their_payload_stay_for_review(self):
        for command, payload in [
                ('Bổ sung các Điều 12a, 12b như sau:', ('“Điều 12a. Một', '1. A.”')),
                ('Bổ sung các Điều 12a, 12b như sau:', ('“Điều 12b. Hai', '1. B.', 'Điều 12a. Một', '1. A.”')),
                ('Bổ sung các Điều 12a, 12b như sau:',
                 ('“Điều 12 a. Một', 'Điều 99. Ngoài phạm vi', 'Điều 12b. Hai.”')),
                ('Bổ sung Điều 12a như sau:', ('“Điều 12a. Một', '1. A.', 'Điều 13. Khác', '1. C.”')),
                ('Bổ sung Điều 25 như sau:', ('“Điều 25. Mới', '1. A.”')),
                ('Bổ sung Điều 11a như sau:', ('“Điều 11a. Mới', '1. A.”'))]:
            with self.subTest(command=command, payload=payload[0]):
                report = self.compare(base_docx('Điều 12. Cũ', 'Nội dung cũ.'), command, *payload)
                self.assertTrue(report['results'])
                self.assertTrue(all(row['text_diff'] is None for row in report['results']))

    def test_an_added_point_is_compared_with_its_absence_not_called_a_missing_target(self):
        report = self.compare(base_docx('Điều 3. Cũ', '1. Nội dung cũ.'),
            'Bổ sung điểm e khoản 1 Điều 3 như sau:', '“e) Nội dung mới.”')
        codes = {warning['code'] for warning in report['warnings']}
        self.assertNotIn('TARGET_NOT_UNIQUE', codes)
        result, = report['results']
        # The khoản it belongs to exists in V1, so the new điểm has a place to sit.
        self.assertEqual(result['amendment']['target_locator'], 'Điều 3 / khoản 1 / điểm e (bổ sung)')
        self.assertEqual(result['amendment']['before_text'], '')
        self.assertEqual(result['amendment']['after_text'], 'e) Nội dung mới.')
        self.assertIsNotNone(result['text_diff'])

    def test_multiple_clauses_and_missing_replacement_stay_separate(self):
        base = base_docx('Điều 19. Cũ', '1. Cũ một.', '2. Cũ hai.')
        report = self.compare(base, 'Sửa đổi khoản 1, khoản 2 Điều 19 như sau:',
                              '“1. Mới một.”')
        first, second = report['results']
        self.assertIsNotNone(first['text_diff'])
        self.assertEqual(first['amendment']['after_text'], '1. Mới một.')
        self.assertIsNone(second['text_diff'])
        self.assertEqual(second['amendment']['target_locator'], 'Điều 19 / khoản 2')
        self.assertIn('ATOMIC_PAYLOAD_MISSING', {w['code'] for w in report['warnings']})

    def test_real_multi_operation_instructions_keep_source_and_scope(self):
        from pathlib import Path
        from backend.app.document_processing.parser.legal_structure_parser import parse_docx
        from backend.app.document_processing.document_adapter import adapt_documents
        from backend.app.document_processing.amendment_linker import link_amendments
        root = Path(__file__).resolve().parents[2] / 'data/raw/case_10'
        boundary = adapt_documents([
            parse_docx(root / '05_2011_TT-BTP.docx', document_id='v1'),
            parse_docx(root / '08_2014_TT-BTP.docx', document_id='s')])
        items, warnings = link_amendments(boundary, verified_base_number='05/2011/TT-BTP')
        expected = {67: (4, 4), 120: (3, 3), 129: (3, 3),
                    142: (3, 3), 154: (3, 3), 162: (2, 2)}
        for block, (total, applied) in expected.items():
            with self.subTest(block=block):
                selected = [a for a in items if a['instruction']['source_refs'] == [f'block:{block}']]
                self.assertEqual(len(selected), total)
                self.assertEqual(sum(a['applicability'] == 'APPLIES' for a in selected), applied)
        points = [a for a in items if a['target_locator'] == 'Điều 12 / khoản 1 / điểm 1.2']
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]['operation'], 'REPEAL')
        self.assertTrue(points[0]['before_text'].startswith('1.2.'))

    def test_single_numeric_point_does_not_replace_its_parent_clause(self):
        report = self.compare(base_docx('Điều 7. Cũ', '2. Khoản cha.',
                                        '2.1. Cũ một.', '2.2. Giữ nguyên.'),
                              'Sửa đổi điểm 2.1 khoản 2 Điều 7 như sau:', '“2.1. Mới một.”')
        row, = report['results']
        self.assertEqual(row['amendment']['target_locator'], 'Điều 7 / khoản 2 / điểm 2.1')
        self.assertEqual(row['amendment']['before_text'], '2.1. Cũ một.')
        self.assertIsNotNone(row['text_diff'])

    def test_explicit_clause_range_is_expanded(self):
        report = self.compare(base_docx('Điều 6. Cũ', '1. Một.', '2. Hai.', '3. Ba.'),
                              'Bãi bỏ từ khoản 1 đến khoản 3 Điều 6.')
        self.assertEqual([r['amendment']['target_locator'] for r in report['results']],
                         ['Điều 6 / khoản 1', 'Điều 6 / khoản 2', 'Điều 6 / khoản 3'])
        self.assertTrue(all(r['text_diff'] is not None for r in report['results']))

    def test_point_suffixes_are_kept_as_separate_addresses(self):
        report = self.compare(base_docx('Điều 2. Cũ', '2. Khoản cha.', 'e) Cũ.'),
                              'Sửa đổi điểm e, bổ sung điểm e1 và điểm e2 khoản 2 Điều 2 như sau:',
                              '“e) Mới.', 'e1) Thêm một.', 'e2) Thêm hai.”')
        values = [row['amendment'] for row in report['results']]
        self.assertEqual([v['target_locator'] for v in values],
                         ['Điều 2 / khoản 2 / điểm e', 'Điều 2 / khoản 2 / điểm e1',
                          'Điều 2 / khoản 2 / điểm e2'])
        self.assertTrue(all(row['text_diff'] is not None for row in report['results']))

if __name__=='__main__':unittest.main()

"""Exercise real HTTP/Parser/Linker paths for the merge-blocking regressions."""
import unittest

from fastapi.testclient import TestClient

from backend.demo import app
from backend.app.schemas.report_validation import validate_report
from test.demo_suite.test_web_demo import docx, base_docx, amendment_docx


class LinkerRegressionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def compare(self, before, amendment):
        response = self.client.post('/api/compare', files={
            'doc_v1': ('v1.docx', before), 'doc_s': ('s.docx', amendment)})
        self.assertEqual(response.status_code, 200, response.text[:500])
        report = response.json()
        validate_report(report)
        return report

    def assert_blocked(self, report, applicability='UNRESOLVED'):
        self.assertEqual(len(report['results']), 1)
        result = report['results'][0]
        item = result['amendment']
        self.assertEqual(item['applicability'], applicability)
        self.assertIsNone(item['before_text'])
        self.assertIsNone(item['after_text'])
        self.assertIsNone(result['text_diff'])
        self.assertIsNone(result['semantic_diff'])
        self.assertIsNone(result['scoring'])
        self.assertTrue(item['needs_review'])
        self.assertTrue(item['review_reason'])
        self.assertTrue(item['instruction']['quote'])
        return item

    def test_different_name_without_number_never_modifies_selected_v1(self):
        instruction = 'Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của Văn bản B.'
        report = self.compare(docx('Văn bản A','Điều 2. Thời hạn','30 ngày.'),
                              docx('Điều 1. Sửa đổi',instruction))
        item = self.assert_blocked(report)
        self.assertNotEqual(item['target_document'], 'v1')
        self.assertEqual(item['instruction']['quote'], instruction)

    def test_missing_base_number_is_unknown_not_other_document(self):
        report = self.compare(docx('Điều 2. Thời hạn','30 ngày.'),
            docx('Điều 1. Sửa đổi','Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của Thông tư số 34/2017/TT-BTC.'))
        self.assert_blocked(report)

    def test_unqualified_instruction_without_verified_scope_is_unresolved(self):
        report = self.compare(docx('Điều 2. Thời hạn','30 ngày.'),
                              docx('Điều 1. Sửa đổi','Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.'))
        self.assert_blocked(report)

    def test_direct_name_overrides_inherited_document_number(self):
        report = self.compare(docx('Số: 34/2017/TT-BTC','Điều 2. Thời hạn','30 ngày.'),
            docx('Điều 1. Sửa đổi một số điều của Thông tư số 34/2017/TT-BTC',
                 'Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của Văn bản B.'))
        self.assert_blocked(report)

    def test_name_prefix_is_not_identity_match(self):
        report = self.compare(docx('Văn bản AB','Điều 2. Thời hạn','30 ngày.'),
            docx('Điều 1. Sửa đổi','Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của Văn bản A.'))
        self.assert_blocked(report)

    def test_exact_name_and_document_number_can_resolve_v1(self):
        for header, target in [('VĂN BẢN MẪU A','Văn bản mẫu A'),('Số: 34/2017/TT-BTC','Thông tư số 34/2017/TT-BTC')]:
            with self.subTest(header=header):
                report = self.compare(docx(header,'Điều 2. Thời hạn','30 ngày.'),
                    docx('Điều 1. Sửa đổi',f'Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của {target}.'))
                result = report['results'][0]
                self.assertEqual(result['amendment']['target_document'],'v1')
                self.assertEqual(result['amendment']['applicability'],'APPLIES')
                self.assertIn('15 ngày',result['amendment']['after_text'])
                self.assertIsNotNone(result['text_diff'])

    def test_different_verified_numbers_are_other_document(self):
        report = self.compare(docx('Số: 34/2017/TT-BTC','Điều 2. Thời hạn','30 ngày.'),
            docx('Điều 1. Sửa đổi','Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của Thông tư số 99/2020/TT-BTC.'))
        self.assert_blocked(report,'OTHER_DOCUMENT')

    def test_number_in_article_body_is_not_document_identity(self):
        report = self.compare(docx('Điều 2. Thời hạn','Số: 34/2017/TT-BTC','30 ngày.'),
            docx('Điều 1. Sửa đổi','Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của Thông tư số 34/2017/TT-BTC.'))
        self.assert_blocked(report)

    def test_unknown_operations_cannot_become_amend_via_quoted_text(self):
        instructions = [f'{action} Điều 2 như sau:' for action in ['Chuyển','Tách','Hợp nhất','Đánh lại số']]
        instructions += [f'Điều 2 được {action} như sau:' for action in ['chuyển','tách','hợp nhất','đánh lại số']]
        for instruction in instructions:
            with self.subTest(instruction=instruction):
                report = self.compare(base_docx('Điều 2. Nội dung','Nội dung cũ.'),
                    amendment_docx(instruction,'“Điều 2. Nội dung mới.”'))
                item = self.assert_blocked(report,'APPLIES')
                self.assertEqual(item['operation'],'UNRESOLVED')
                self.assertEqual(item['instruction']['quote'],instruction)
                self.assertIn('UNSUPPORTED_OPERATION',{w['code'] for w in report['warnings']})

    def test_unsupported_item_does_not_drop_a_supported_sibling(self):
        report = self.compare(base_docx('Điều 2. Nội dung','30 ngày.'),
            amendment_docx('Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.',
                           'Chuyển Điều 2 như sau:','“Điều 2. Nội dung mới.”'))
        self.assertEqual(len(report['results']),2)
        self.assertIsNotNone(report['results'][0]['text_diff'])
        self.assertIsNone(report['results'][1]['text_diff'])
        self.assertEqual(report['results'][1]['amendment']['operation'],'UNRESOLVED')


    def test_whole_article_replacement_can_quote_only_new_clauses(self):
        for command in ['Điều 2 được sửa đổi như sau:', 'Sửa đổi Điều 2 như sau:']:
            with self.subTest(command=command):
                report = self.compare(base_docx('Điều 2. Nội dung cũ',
                    '1. Nghĩa vụ cũ.', '2. Thời hạn cũ.'),
                    amendment_docx(command, '“1. Nghĩa vụ mới.', '2. Thời hạn mới.”'))
                result, = report['results']
                item = result['amendment']
                self.assertEqual(item['after_text'], '1. Nghĩa vụ mới.\n2. Thời hạn mới.')
                self.assertEqual(item['after_basis'], 'QUOTED')
                self.assertIn('Nghĩa vụ cũ.', item['before_text'])
                self.assertIsNotNone(result['text_diff'])
                self.assertTrue(item['needs_review'])
                self.assertTrue(any(e['quote'] == item['after_text'] for e in item['evidence']))

    def test_clause_led_article_exception_rejects_mismatched_or_partial_payloads(self):
        for payload in ['“Điều 3. Nội dung sai.”', '“2. Thiếu phần đầu.”',
                        '“a) Chỉ là một điểm.”', '“1. Nội dung.\nĐiều 3. Văn bản khác.”',
                        '“1. Nội dung.\n1. Khoản trùng.”']:
            with self.subTest(payload=payload):
                report = self.compare(base_docx('Điều 2. Nội dung cũ', '1. Nội dung cũ.'),
                    amendment_docx('Điều 2 được sửa đổi như sau:', payload))
                self.assert_blocked(report, 'APPLIES')
                self.assertIn('QUOTED_TARGET_MISMATCH', {w['code'] for w in report['warnings']})

    def test_real_case09_clause_led_article_preserves_source_quote(self):
        from pathlib import Path
        from docx import Document
        from backend.app.demo_runner import run_demo_analysis
        from backend.app.pipeline import DocumentInput, run_comparison
        root = Path(__file__).resolve().parents[2]
        base = root / 'data/raw/case_09/100_2006_NĐ-CP.docx'
        amendment = root / 'data/raw/case_09/85_2011_NĐ-CP.docx'
        # Match shared-service behavior for the hash-bound catalog identity;
        # this is file identity, not a verification of the historical V1.
        report = run_comparison([DocumentInput('v1','BASE',base.name,base),
            DocumentInput('s','AMENDMENT',amendment.name,amendment)], 'case09-regression',
            analysis_runner=lambda parsed,cid,deadline: run_demo_analysis(parsed,cid,deadline,
                verified_base_number='100/2006/NĐ-CP'))
        validate_report(report)
        result = next(r for r in report['results']
                      if r['amendment']['instruction']['quote'].startswith('2. Điều 10'))
        item = result['amendment']
        expected = '\n'.join(p.text for p in Document(str(amendment)).paragraphs[21:23])[1:-1]
        self.assertEqual(item['after_text'], expected)
        self.assertEqual(item['target_locator'], 'Điều 10')
        self.assertEqual(item['operation'], 'AMEND')
        self.assertEqual(item['after_basis'], 'QUOTED')
        self.assertIsNotNone(result['text_diff'])


    def test_s_effect_clause_does_not_hide_verified_deadline_change(self):
        base = base_docx('Điều 2. Thời hạn',
                         '1. Người nộp hồ sơ phải thông báo trong thời hạn 30 ngày.')
        amended = amendment_docx('Sửa đổi khoản 1 Điều 2 như sau:',
            '“1. Người nộp hồ sơ phải thông báo trong thời hạn 15 ngày.”',
            'Điều 2. Điều khoản thi hành',
            'Thông tư này có hiệu lực từ ngày 1 tháng 1 năm 2020.')
        result, = self.compare(base, amended)['results']
        effect, = result['amendment']['effect_info']
        change, = result['semantic_diff']['changes']
        aspect, = change['aspects']
        self.assertEqual(effect['scope'], 'AMENDMENT_DOCUMENT')
        self.assertTrue(effect['needs_review'])
        self.assertTrue(change['needs_review'])
        self.assertIn(effect['review_reason'], change['review_reason'])
        self.assertTrue(change['is_meaningful_change'])
        self.assertEqual((aspect['field_group'], aspect['old_value'], aspect['new_value']),
                         ('TIME_QUANTITY', '30 ngày', '15 ngày'))


class AddedUnitTests(unittest.TestCase):
    """A unit S adds has no counterpart in V1, so absence is what it is compared with."""

    V1 = ('Điều 10. Phí đăng ký', '1. Người yêu cầu nộp phí theo quy định.',
          'Điều 11. Điều khoản thi hành')
    setUp = LinkerRegressionTests.__dict__['setUp']
    compare = LinkerRegressionTests.__dict__['compare']
    assert_blocked = LinkerRegressionTests.__dict__['assert_blocked']

    def test_a_new_article_quoted_under_its_own_label_is_compared_with_its_absence(self):
        report = self.compare(base_docx(*self.V1), amendment_docx(
            'Bổ sung Điều 10a sau Điều 10 như sau:',
            '“Điều 10a. Phí cấp lại', '1. Người yêu cầu nộp phí cấp lại.”'))
        result, = report['results']
        item = result['amendment']
        self.assertEqual((item['operation'], item['applicability']), ('ADD', 'APPLIES'))
        self.assertEqual(item['target_locator'], 'Điều 10a (sau Điều 10)')
        self.assertEqual(item['target_unit_ids'], [])
        self.assertIsNone(item['before_text'])
        self.assertIn('Điều 10a. Phí cấp lại', item['after_text'])
        self.assertEqual(item['after_basis'], 'QUOTED')
        self.assertIsNotNone(result['text_diff'])
        # The reviewer still confirms the context; nothing here claims legal effect.
        self.assertTrue(item['needs_review'])
        self.assertNotIn('TARGET_NOT_UNIQUE', {warning['code'] for warning in report['warnings']})

    def test_a_new_article_is_placed_by_the_article_it_extends_when_no_place_is_named(self):
        report = self.compare(base_docx(*self.V1), amendment_docx(
            'Bổ sung Điều 10a như sau:', '“Điều 10a. Phí cấp lại', '1. Nộp phí cấp lại.”'))
        item = report['results'][0]['amendment']
        # The letter suffix says the new article sits right after Điều 10 of V1.
        self.assertEqual((item['applicability'], item['target_locator']),
                         ('APPLIES', 'Điều 10a (sau Điều 10)'))
        self.assertEqual(item['before_text'], None)

    def test_a_new_article_with_no_place_and_no_article_to_extend_stays_for_review(self):
        report = self.compare(base_docx(*self.V1), amendment_docx(
            'Bổ sung Điều 40 như sau:', '“Điều 40. Phí cấp lại', '1. Nộp phí cấp lại.”'))
        item = self.assert_blocked(report)
        self.assertIn('ADD_ANCHOR_NOT_UNIQUE', {warning['code'] for warning in report['warnings']})
        self.assertIn('vị trí chèn', item['review_reason'])

    def test_a_named_insertion_position_must_exist_in_v1(self):
        for number in ('10a', '40'):
            with self.subTest(number=number):
                report = self.compare(base_docx(*self.V1), amendment_docx(
                    f'Bổ sung Điều {number} sau Điều 99 như sau:', f'“Điều {number}. Nội dung mới.”'))
                self.assert_blocked(report)
                self.assertIn('ADD_ANCHOR_NOT_UNIQUE', {warning['code'] for warning in report['warnings']})

    def test_a_new_article_quoted_under_another_label_is_never_accepted(self):
        report = self.compare(base_docx(*self.V1), amendment_docx(
            'Bổ sung Điều 10a sau Điều 10 như sau:', '“Điều 11. Phí cấp lại', '1. Nộp phí.”'))
        item = self.assert_blocked(report)
        self.assertIn('QUOTED_TARGET_MISMATCH', {warning['code'] for warning in report['warnings']})
        self.assertIn('không khớp', item['review_reason'])

    def test_a_payload_holding_a_second_article_is_out_of_the_instruction_scope(self):
        report = self.compare(base_docx(*self.V1), amendment_docx(
            'Bổ sung Điều 10a sau Điều 10 như sau:', '“Điều 10a. Phí cấp lại', '1. Nộp phí.',
            'Điều 10b. Điều khác', '1. Nội dung ngoài phạm vi.”'))
        item = self.assert_blocked(report)
        self.assertIn('QUOTED_TARGET_MISMATCH', {w['code'] for w in report['warnings']})
        self.assertIn('phạm vi chỉ dẫn bổ sung', item['review_reason'])

    def test_an_added_unit_without_any_quoted_text_is_never_invented(self):
        report = self.compare(base_docx(*self.V1), amendment_docx('Bổ sung Điều 10a sau Điều 10.'))
        item = self.assert_blocked(report)
        self.assertIn('UNSUPPORTED_INSTRUCTION', {warning['code'] for warning in report['warnings']})
        self.assertIn('chưa có đoạn trích nguyên văn', item['review_reason'])


if __name__ == '__main__':
    unittest.main()

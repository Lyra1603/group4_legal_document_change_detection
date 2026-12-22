"""Export every semantic group and the decision on each selected finding."""
from io import BytesIO
import unittest
from docx import Document
from backend.app.direct_report_docx import build_direct_report_docx, compact_statement
from backend.app.change_analysis.llm_semantic import GROUP_LABELS


class DirectReportDocxTests(unittest.TestCase):
    def test_direct_sources_survive_empty_retrieval_and_summary(self):
        source = dict(document_id='s', source_refs=['block:17'],
                      quote='Mức 30% áp dụng từ ngày 01/10/2023.')
        row = dict(text_diff={'changes': []}, amendment={
            'applicability': 'APPLIES', 'target_locator': 'Điều 16 / khoản 5',
            'instruction': source, 'evidence': [source],
            'context': {'evidence': [dict(document_id='ref', source_refs=['block:1'],
                                          quote='Chỉ là ngữ cảnh bổ sung')]},
        })
        report = dict(amendment_document={'filename': 'S.docx'}, targets=[
            {'target_id': 'V1', 'report': {'results': [row]}, 'retrieval': {'items': []}},
        ], direct_conclusion={'targets': [], 'statistics': {
            'targets_with_diff': 1, 'target_count': 1, 'compared': 1, 'unresolved_instructions': 0,
        }})
        target = report['targets'][0]
        target['retrieval'].update(state='NOT_RUN', retrieval_attempted=False,
                                   issues=['RETRIEVAL_NO_ELIGIBLE_AMENDMENT'])
        target['report']['warnings'] = [
            dict(code='RETRIEVAL_NO_ELIGIBLE_AMENDMENT', message='Không có mục đủ điều kiện.')]
        document = Document(BytesIO(build_direct_report_docx(report)))
        paragraphs = [p.text for p in document.paragraphs]
        self.assertIn('Ngữ cảnh truy xuất — Không có mục đủ điều kiện.', paragraphs)
        self.assertIn('Nguồn đối chiếu trực tiếp', paragraphs)
        self.assertIn('Điều 16 / khoản 5', paragraphs)
        self.assertIn('s · block:17', paragraphs)
        self.assertEqual(paragraphs.count(source['quote']), 1)
        self.assertNotIn('Chỉ là ngữ cảnh bổ sung', paragraphs)

    def test_grouped_subrows_and_review_decisions(self):
        statements = [
            dict(claim_id='a', group='RIGHTS_DUTIES_ACTIONS', operation='ADD', locator='Điều 1',
                 text='Bản cũ chưa có quy định này. Bản mới yêu cầu kê khai chính xác số đơn đăng ký.'),
            dict(claim_id='b', group='RIGHTS_DUTIES_ACTIONS', operation='ADD', locator='Điều 2',
                 text='Bản mới bổ sung nghĩa vụ cung cấp tài liệu.'),
            dict(claim_id='c', group='TIME_QUANTITY', operation='AMEND', locator='Điều 3',
                 text='Thời hạn giảm từ 30 ngày xuống còn 15 ngày.'),
        ]
        report = dict(amendment_document={'filename': 'S.docx'}, targets=[{'target_id': 'V1'}, {'target_id': 'V2'}],
                      review_decisions={'a': 'AGREE', 'b': 'REJECT'},
                      direct_conclusion=dict(statistics={'targets_with_diff': 1, 'target_count': 2, 'compared': 3,
                                                         'unresolved_instructions': 1},
                                             targets=[dict(target_id='V1', statistics={'compared': 3},
                                                           claim_count=3, statements=statements)]))
        document = Document(BytesIO(build_direct_report_docx(report)))
        self.assertEqual(len(document.tables), 2)
        first, second = document.tables
        self.assertEqual(len(first.rows), 11)
        self.assertEqual(len(second.rows), 10)
        for table in document.tables:
            labels = {row.cells[0].text for row in table.rows[2:]}
            self.assertEqual(labels, set(GROUP_LABELS.values()))
        self.assertEqual(first.cell(0, 1).text, 'Kết luận')
        self.assertEqual(first.cell(1, 2).text, 'Ý kiến người dùng')
        right = [row.cells[2].text for row in first.rows[2:]]
        self.assertIn('Đồng ý', right)
        self.assertIn('Từ chối', right)
        self.assertIn('Chưa có kết luận', right)
        self.assertIn('Bổ sung yêu cầu kê khai chính xác số đơn đăng ký.', compact_statement(statements[0]))
        self.assertTrue(all(not row.cells[1].text and not row.cells[2].text for row in second.rows[2:]))

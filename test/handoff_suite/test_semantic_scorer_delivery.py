"""Synthetic DOCX cases through the comparison API used by the web demo."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from backend.app.schemas.report_validation import validate_report
from backend.shared_demo import create_app
from test.demo_suite.test_web_demo import amendment_docx, base_docx


MEANING = ('Bên giao tài sản phải thông báo trong thời hạn 30 ngày.',
           'Bên nhận tài sản có thể thông báo trong thời hạn 15 ngày.')
WORDING = ('Bên nhận tài sản phải nộp hồ sơ chậm nhất vào ngày 15.',
           'Bên nhận tài sản phải nộp hồ sơ không muộn hơn ngày 15.')
UNKNOWN = ('Cơ quan xem xét hồ sơ.', 'Cơ quan xem xét hồ sơ theo Điều 7.')
SPELLING = ('Người nộp hồ sơ phải nộp đúng thởi hạn.',
            'Người nộp hồ sơ phải nộp đúng thời hạn.')
NEGATION = (SPELLING[0], 'Người nộp hồ sơ không phải nộp đúng thời hạn.')
CASES = {
    'meaning': [MEANING],
    'wording': [WORDING],
    'insufficient_evidence': [UNKNOWN],
    'spelling': [SPELLING],
    'negation': [NEGATION],
    'multiple_changes': [MEANING, WORDING, UNKNOWN],
}


def compare(client, pairs):
    base, directives = [], []
    for article, (before, after) in enumerate(pairs, start=2):
        base.extend([f'Điều {article}. Quy định', f'1. {before}'])
        directives.extend([f'Sửa đổi khoản 1 Điều {article} như sau:',
                           f'“1. {after}”'])
    return client.post('/api/compare', files={
        'doc_v1': ('synthetic-v1.docx', base_docx(*base)),
        'doc_s': ('synthetic-s.docx', amendment_docx(*directives)),
    })


class SemanticScorerDeliveryTests(unittest.TestCase):
    def test_api_reports_and_scoring_join(self):
        expected = {
            MEANING: (True, 'RIGHTS_DUTIES_ACTIONS', None),
            WORDING: (False, 'WORDING_ONLY', 'LOW'),
            UNKNOWN: (None, None, None),
            SPELLING: (False, 'WORDING_ONLY', 'LOW'),
            NEGATION: (None, None, None),
        }
        with TemporaryDirectory() as runtime, TestClient(
            create_app(settings={}, runtime=Path(runtime))
        ) as client:
            for case, pairs in CASES.items():
                with self.subTest(case=case):
                    response = compare(client, pairs)
                    self.assertEqual(response.status_code, 200, response.text)
                    report = response.json()
                    validate_report(report)
                    self.assertEqual(report['status'], 'PARTIAL')
                    self.assertFalse(report['errors'])
                    self.assertEqual(len(report['results']), len(pairs))
                    ids = set()
                    for row, pair in zip(report['results'], pairs):
                        change, = row['semantic_diff']['changes']
                        score, = row['scoring']
                        self.assertEqual(change['change_id'], score['change_id'])
                        self.assertNotIn(change['change_id'], ids)
                        ids.add(change['change_id'])
                        self.assertEqual((change['is_meaningful_change'], score['category'],
                                          score['significance']), expected[pair])
                        for quote, document in zip((change['old_quote'], change['new_quote']),
                                                   ('v1', 's')):
                            self.assertTrue(any(ref['document_id'] == document and ref['source_refs']
                                                and quote in ref['quote'] for ref in change['evidence']))
                        self.assertTrue(score['review_reason'])
                        self.assertIs(score['is_critical'], False if pair in (WORDING, SPELLING) else None)
                        if pair == MEANING:
                            self.assertEqual({a['field_group'] for a in change['aspects']}, {
                                'SUBJECT_OBJECT', 'RIGHTS_DUTIES_ACTIONS', 'TIME_QUANTITY',
                            })


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--export':
        output = Path(sys.argv[2])
        output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory() as runtime, TestClient(
            create_app(settings={}, runtime=Path(runtime))
        ) as client:
            for name, pairs in CASES.items():
                response = compare(client, pairs)
                response.raise_for_status()
                report = response.json()
                validate_report(report)
                (output / f'{name}.json').write_text(
                    json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    else:
        unittest.main()

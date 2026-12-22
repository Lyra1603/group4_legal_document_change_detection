import unittest

from backend.app.document_processing.amendment_linker import _aligned_clause, _quoted
from data.gold.eval.loader import HERE, load_groups, predictions
from data.gold.eval.match import compare_sides
import json


class StrictSourcesTests(unittest.TestCase):
    def test_contextual_title_requires_matching_single_clause(self):
        for value in ['Điều 3. Tên\n1. Một.', 'Điều 2. Tên\n1. Một.\n2. Hai.',
                      'Điều 2. Tên\n2. Hai.', 'Điều 2. Tên\n1. Một.\nĐiều 3. Khác']:
            self.assertEqual(_aligned_clause(value, '2', '1'), value)
        self.assertEqual(_aligned_clause('Điều 2. Tên\n1. Một.', '2', '1'), '1. Một.')

    def test_standalone_bridge_and_paired_apostrophes(self):
        blocks = [{'source_ref': str(i), 'text': text} for i, text in
                  enumerate(['Sửa đổi khoản 1 Điều 2', 'như sau:', '"1. Nội dung mới\'\'.'])]
        self.assertEqual(_quoted(blocks, 0)[0], '1. Nội dung mới')
        blocks[1]['text'] = 'Chỉ dẫn khác'
        self.assertIsNone(_quoted(blocks, 0))
        blocks[1]['text'] = 'như sau:'
        blocks[2]['text'] = '"1. Chưa đóng.'
        self.assertIsNone(_quoted(blocks, 0))

    def test_real_source_alignment(self):
        groups = load_groups(HERE)
        for case, ids in [('case_007', [1, 2]), ('case_008', [15]), ('case_009', [3]),
                          ('case_011', [7]), ('case_012', [1]), ('case_013', [1])]:
            gold = json.loads((HERE/case/'gold.json').read_bytes())
            number = next(x['document_number'] for x in groups[case] if x['document_id'] == 'v1')
            found = list(predictions(HERE/case, verified_base_number=number))
            for index in ids:
                with self.subTest(case=case, index=index):
                    d = next(d for d in gold['directives'] if d['amendment_id'] == f'{case}:{index}')
                    hits = [p for p in found if p['applicability'] == 'APPLIES'
                            and p['locator'] == d['target_locator'] and p['operation'] == d['operation']]
                    self.assertEqual(len(hits), 1)
                    p = hits[0]
                    rec = {'errors': []}
                    compare_sides(gold, d, p, rec)
                    if case == 'case_013':
                        self.assertEqual(rec['errors'], ['WRONG_AFTER'])
                        self.assertTrue(rec['before']['match'])
                        self.assertEqual(p['instruction']['source_refs'], ['block:17'])
                    else:
                        self.assertFalse(rec['errors'], rec)
                    if case == 'case_009':
                        self.assertEqual(p['after_basis'], 'DERIVED')
                        self.assertEqual(p['after_text'], '5. ' + p['evidence'][-1]['quote'])
                    if case == 'case_011':
                        self.assertEqual(p['after_basis'], 'ABSENT')
                        self.assertIsNone(p['after_text'])

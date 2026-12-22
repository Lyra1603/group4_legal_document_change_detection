import unittest

from backend.app.document_processing.amendment_linker import iter_directives
from data.gold.eval.loader import HERE, load_groups, predictions


def nested(*lines):
    blocks = [{'text': text, 'source_ref': f'block:{i}'} for i, text in enumerate(lines)]
    return [row[-1] for row in iter_directives(blocks, with_parent=True)]


class NestedDirectivesTests(unittest.TestCase):
    def test_no_leak_to_following_sibling_or_explicit_article(self):
        values = nested('1. Điều 34 được sửa đổi, bổ sung như sau:',
                        'a) Sửa đổi khoản 3 như sau:', '“3. Nội dung.”',
                        'b) Sửa đổi khoản 4 Điều 17 như sau:',
                        '2. Nội dung khác', 'a) Bổ sung khoản 5 như sau:')
        self.assertEqual(values[0][0], '34')
        self.assertEqual(values[1:], [None, None])

    def test_ambiguous_or_conflicting_parent(self):
        for heading in ('1. Sửa đổi Điều 34 và Điều 35 như sau:',
                        '1. Sửa đổi khoản 3 và bổ sung khoản 5 vào Điều 34 như sau:',
                        'Điều 34. Sửa đổi một số điều của Luật số 01/2020/QH14'):
            with self.subTest(heading=heading):
                self.assertIsNone(nested(heading, 'a) Bổ sung khoản 3 như sau:')[-1])

    def test_parent_is_evidence_not_rewritten_instruction(self):
        cases = load_groups(HERE)
        for case, child, parent, expected in [
            ('case_011', 51, 50, ['Điều 34 / khoản 1 / điểm b']),
            ('case_014', 41, 40, ['Điều 9 / khoản 1', 'Điều 9 / khoản 2']),
        ]:
            number = next(row['document_number'] for row in cases[case] if row['document_id'] == 'v1')
            results = list(predictions(HERE / case, verified_base_number=number))
            applied = [r for r in results if r['instruction']['source_refs'] == [f'block:{child}']]
            self.assertEqual([r['locator'] for r in applied], expected)
            for r in applied:
                self.assertEqual(r['applicability'], 'APPLIES')
                self.assertNotIn('Điều', r['instruction']['quote'])
                self.assertTrue(any(v['document_id'] == 's' and f'block:{parent}' in v['source_refs']
                                    for v in r['evidence']))
            self.assertFalse(any(r['instruction']['source_refs'] == [f'block:{parent}'] for r in results))

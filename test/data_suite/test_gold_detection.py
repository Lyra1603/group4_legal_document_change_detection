import unittest

from data.gold.eval.layers.detection import scores
from data.gold.eval.match import classify, diagnose


def item(key, text, status='APPLIES', locator='A'):
    return dict(amendment_id=key, instruction={'source_refs': ['block:1']},
                locator=locator, target_locator=locator, operation='ADD',
                after_text=text, applicability=status, review_reason=None)


def run_case(expected, predicted):
    gold = {'directives': expected}
    return classify('case_001', gold, predicted, diagnose(gold, predicted)[0])


class DetectionTests(unittest.TestCase):
    def test_held_cannot_claim_gold(self):
        rows = run_case([item('g', 'a')], [item('p', 'a', 'UNRESOLVED')])
        self.assertEqual([r['group'] for r in rows], ['HELD', 'MISSED'])
        summary = scores(rows, 1)
        self.assertEqual(summary['legacy']['f1'], 1)
        self.assertIsNone(summary['loose']['precision'])
        self.assertEqual(summary['loose']['f1'], 0)

    def test_wrong_and_missed(self):
        rows = run_case([item('g', 'a')], [item('p', 'a', locator='B')])
        self.assertEqual([r['group'] for r in rows], ['WRONG', 'MISSED'])
        self.assertEqual(rows[0]['errors'], 'WRONG_TARGET')

    def test_duplicate_order_and_one_to_one(self):
        rows = run_case([item('1', 'a'), item('2', 'b')],
                        [item('p', 'b'), item('q', 'a'), item('r', 'b')])
        self.assertEqual([r['group'] for r in rows], ['MATCH', 'MATCH', 'WRONG'])
        self.assertEqual(scores(rows, 2)['strict']['tp'], 2)

    def test_different_content(self):
        rows = run_case([item('1', 'a')], [item('p', 'b')])
        self.assertEqual(rows[0]['errors'], 'WRONG_AFTER')
        self.assertEqual(scores(rows, 1)['loose']['f1'], 1)
        self.assertEqual(scores(rows, 1)['strict']['f1'], 0)

    def test_held_kind_separates_withheld_gold_from_abstention(self):
        other = dict(item('o', 'x', 'UNRESOLVED'), instruction={'source_refs': ['block:9']})
        rows = run_case([item('g', 'a')], [item('p', 'a', 'UNRESOLVED'), other])
        kinds = {r['prediction']: r.get('held_kind') for r in rows if r['group'] == 'HELD'}
        self.assertEqual(kinds, {'p': 'ON_GOLD', 'o': 'NO_GOLD'})
        summary = scores(rows, 0)
        self.assertEqual((summary['held_on_gold'], summary['held_no_gold']), (1, 1))

    def test_error_table_counts_lost_rows_only(self):
        from data.gold.eval.report import add_errors
        rows = run_case([item('1', 'a'), item('2', 'b')], [item('p', 'a'), item('q', 'z', locator='B')])
        lines = []
        add_errors(lines, rows)
        table = '\n'.join(lines)
        self.assertIn('| WRONG_TARGET |', table)
        self.assertNotIn('| WRONG_AFTER |', table)

    def test_no_denominator(self):
        self.assertIsNone(scores([], 0)['strict']['f1'])
        self.assertIsNone(scores([], 0)['held_rate'])

import unittest

from data.gold.eval.layers.detection import scores
from data.gold.eval.presentation import presentation
from test.data_suite.test_gold_detection import item, run_case


class NormalizedTests(unittest.TestCase):
    def test_presentation_only(self):
        for left, right in [('Xóa.', 'Xoá'), ('Ủy quyền;', 'Uỷ quyền'),
                            ('hòa', 'hoa\u0300'), ('khoẻ', 'khỏe'),
                            ('áp dụng: (i) A (ii) B.', 'áp dụng (i) A (ii) B')]:
            with self.subTest(left=left):
                rows = run_case([item('g', left)], [item('p', right)])
                result = scores(rows, 1)
                self.assertEqual(result['normalized']['tp'], 1)
                self.assertEqual(result['strict']['tp'], 0)
                self.assertEqual(rows[0]['errors'], 'WRONG_AFTER')

    def test_substantive_differences_survive(self):
        for left, right in [('1.000', '1000'), ('3,5%', '35%'), ('xóa', 'xoa'),
                            ('có', 'cò'), ('Điều 3', 'Điều 4'), ('a; b', 'a b'),
                            ('từ: nay', 'từ nay'), ('1: (i) A', '1 (i) A'),
                            ('b) (được bãi bỏ)', 'b)'), ('Có nghĩa vụ', 'Không có nghĩa vụ')]:
            self.assertNotEqual(presentation(left), presentation(right))

    def test_strict_priority_and_held(self):
        rows = run_case([item('a', 'Xóa.'), item('b', 'Xoá')],
                        [item('p', 'Xoá'), item('q', 'Xóa', 'UNRESOLVED')])
        self.assertEqual(rows[0]['gold_id'], 'b')
        self.assertTrue(rows[0]['strict'])
        self.assertEqual(scores(rows, 1)['normalized']['tp'], 1)

    def test_both_sides_required(self):
        g, p = item('g', 'Xóa.'), item('p', 'Xoá')
        g.update(operation='AMEND', before_text='30 ngày')
        p.update(operation='AMEND', before_text='15 ngày')
        self.assertFalse(run_case([g], [p])[0]['normalized'])

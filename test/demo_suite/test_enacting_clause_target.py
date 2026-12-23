"""The number of an amended law can stand only in the enacting clause of S."""
import unittest

from backend.app.document_processing.amendment_linker import enacted_target, iter_directives, target_hint

CLAUSE = ('Quốc hội ban hành Luật sửa đổi, bổ sung một số điều của Luật Tổ chức Tòa', 'án nhân dân số 34/2024/QH15.')
HEADING = 'Điều 1. Sửa đổi, bổ sung một số điều của Luật Tổ chức Tòa án nhân dân'


def blocks(*texts):
    return [dict(source_ref=f'block:{n}', text=text, kind='PARAGRAPH') for n, text in enumerate(texts, 1)]


def targets(*texts):
    return [(target_hint(text, scope)[0], scope_block and scope_block['source_ref'])
            for _, text, scope, _, scope_block in iter_directives(blocks(*texts), with_scope=True)]


COMMAND = ('1. Sửa đổi, bổ sung Điều 4 như sau:', '“Điều 4. Tổ chức”.')


class EnactingClauseTests(unittest.TestCase):
    def test_number_is_read_across_a_line_break_and_quoted_from_its_own_block(self):
        self.assertEqual(targets(*CLAUSE, HEADING, *COMMAND), [(['34/2024/QH15'], 'block:2')])

    def test_another_law_in_the_heading_is_not_given_this_number(self):
        for heading in ('Điều 1. Sửa đổi, bổ sung một số điều của Luật Tổ chức Viện kiểm sát nhân dân',
                        'Điều 1. Sửa đổi, bổ sung một số điều của Luật Tổ chức Tòa án nhân dân và luật khác',
                        'Điều 1. Sửa đổi, bổ sung một số điều của các luật có liên quan'):
            with self.subTest(heading=heading):
                self.assertNotIn('34/2024/QH15', targets(*CLAUSE, heading, *COMMAND)[0][0])

    def test_a_number_in_the_heading_or_command_wins(self):
        numbered = HEADING + ' số 62/2014/QH13'
        self.assertEqual(targets(*CLAUSE, numbered, *COMMAND)[0][0], ['62/2014/QH13'])
        command = '1. Sửa đổi khoản 3 Điều 7 của Luật Trọng tài thương mại số 54/2010/QH12 như sau:'
        self.assertEqual(targets(*CLAUSE, HEADING, command, '“3. Nội dung.”')[0][0], ['54/2010/QH12'])

    def test_recitals_and_two_clauses_prove_nothing(self):
        self.assertIsNone(enacted_target(blocks('Căn cứ Luật Tổ chức Tòa án nhân dân số 34/2024/QH15;', HEADING)))
        other = 'Quốc hội ban hành Luật sửa đổi, bổ sung một số điều của Luật Đất đai số 31/2024/QH15.'
        self.assertIsNone(enacted_target(blocks(*CLAUSE, other, HEADING)))


if __name__ == '__main__':
    unittest.main()

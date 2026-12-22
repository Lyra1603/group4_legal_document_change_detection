"""Ways real documents print a command and its quoted text."""
import unittest

from backend.app.document_processing.amendment_linker import _quoted, _split_payload
from backend.app.document_processing.parser.legal_structure_parser import _lines
from test.demo_suite.test_grouped_and_phrase_commands import Compare
from test.demo_suite.test_web_demo import base_docx, docx

V1 = base_docx('Điều 6. Phạm vi', '1. Một.', '2. Hai:', 'a) Cũ a;', 'b) Cũ b.', '3. Ba:', 'a) Ba a;', 'b) Ba b.',
               'Điều 7. Khác', '1. Mức hỗ trợ là 10 đồng.', '2. Bốn hai.')


def quoted(*texts):
    return _quoted([{'source_ref': f'block:{i}', 'text': t} for i, t in enumerate(texts)], 0)


class QuotationMarkTests(unittest.TestCase):
    def test_two_apostrophes_are_a_double_quote(self):
        self.assertEqual(quoted('1. Sửa đổi khoản 1 như sau:', "''1. Mới.''")[0], '1. Mới.')
        self.assertEqual(quoted('1. Sửa đổi khoản 1 như sau:', "\"1. Mới'';")[0], '1. Mới')

    def test_a_straight_quote_inside_the_payload_does_not_close_it(self):
        value, refs, last = quoted('1. Sửa đổi khoản 1 như sau:', '"1. Ghi rõ "bản sao".', 'Dòng hai."')
        self.assertEqual(value, '1. Ghi rõ "bản sao".\nDòng hai.')
        self.assertEqual((refs, last), (['block:1', 'block:2'], 2))

    def test_a_straight_quote_inside_a_curly_payload_does_not_close_it(self):
        value, _, _ = quoted('1. Sửa đổi khoản 1 như sau:', '“1. Ghi “tự nhiên", “tổng hợp”; "nhân tạo".', 'Dòng hai.”')
        self.assertEqual(value, '1. Ghi “tự nhiên", “tổng hợp”; "nhân tạo".\nDòng hai.')

    def test_a_missing_closing_mark_stops_before_the_next_command(self):
        value, refs, _ = quoted('1. Sửa đổi khoản 1 như sau:', '"1. Ghi rõ "bản sao"', '2. Bãi bỏ khoản 2 Điều 6.')
        self.assertEqual(value, '1. Ghi rõ "bản sao"')
        self.assertEqual(refs, ['block:1'])


class PayloadSplitTests(unittest.TestCase):
    def test_units_run_together_in_one_paragraph(self):
        keys = [('6', '1', None), ('6', '2', None)]
        self.assertEqual(_split_payload('1. Đăng ký hộ tịch.2. Việc khác.', keys),
                         {keys[0]: '1. Đăng ký hộ tịch.', keys[1]: '2. Việc khác.'})

    def test_points_of_several_clauses(self):
        keys = [('6', '2', 'a'), ('6', '3', 'b')]
        self.assertEqual(_split_payload('Điều 6. Phạm vi\n2. Hai:\na) Mới a;\ntiếp;\n3. Ba:\nb) Mới b.', keys),
                         {keys[0]: 'a) Mới a;\ntiếp;', keys[1]: 'b) Mới b.'})
        # A point that no command lists, or a khoản with text of its own, stays with the reader.
        self.assertIsNone(_split_payload('2. Hai:\na) Mới a;\nb) Lạ;\n3. Ba:\nb) Mới b.', keys))
        self.assertIsNone(_split_payload('2. Hai mới.\na) Mới a;\n3. Ba:\nb) Mới b.', keys))


class PayloadFormTests(Compare):
    def compare(self, *s, base=V1):
        return super().compare(*s, base=base)

    def test_labels_without_a_space_or_with_a_full_stop(self):
        items = self.compare('1. Bổ sung điểm c vào sau điểm b khoản 2 Điều 6 như sau:', '“c. Thêm c.”',
                             '2. Sửa đổi khoản 1 Điều 6 như sau:', '“1.Trước ngày hẹn.”')
        self.assertEqual([i['after_text'] for i in items], ['c. Thêm c.', '1.Trước ngày hẹn.'])

    def test_clauses_listed_before_a_passive_verb(self):
        items = self.compare('1. Khoản 1 và khoản 4 Điều 6 được sửa đổi, bổ sung như sau:', '“1. Một mới.', '4. Bốn.”')
        self.assertEqual(self.places(items), [('AMEND', 'Điều 6 / khoản 1', 'QUOTED'), ('ADD', 'Điều 6 / khoản 4', 'QUOTED')])

    def test_bo_cum_tu_removes_words_only(self):
        items = self.compare('1. Bỏ cụm từ “hỗ trợ ” tại khoản 1 Điều 7.')
        self.assertEqual((items[0]['operation'], items[0]['after_text']), ('AMEND', '1. Mức là 10 đồng.'))

    def test_article_amended_and_supplemented_without_its_heading(self):
        items = self.compare('1. Sửa đổi, bổ sung Điều 7 như sau:', '“1. Mới một.', '2. Mới hai.', '3. Mới ba.”')
        self.assertEqual(items[0]['before_text'], '1. Mức hỗ trợ là 10 đồng.\n2. Bốn hai.')
        self.assertEqual(items[0]['after_text'], '1. Mới một.\n2. Mới hai.\n3. Mới ba.')

    def test_payload_missing_a_clause_of_v1_is_not_the_whole_article(self):
        items = self.compare('1. Sửa đổi, bổ sung Điều 6 như sau:', '“1. Mới một.', '2. Mới hai.”')
        self.assertIsNone(items[0]['after_text'])

    def test_title_of_s_is_not_a_command(self):
        items = self.compare(docx('Sửa đổi khoản 1 Điều 6 của Văn bản mẫu A', 'Căn cứ Luật mẫu;',
                                  'Điều 1. Sửa đổi khoản 1 Điều 6 của Văn bản mẫu A như sau:', '“1. Một mới.”'))
        self.assertEqual(self.places(items), [('AMEND', 'Điều 6 / khoản 1', 'QUOTED')])


class TabbedUnitTests(unittest.TestCase):
    def test_a_unit_after_a_tab_starts_a_line_of_its_own(self):
        text = '2. Các bên gồm: \ta) Một doanh nghiệp;\tb) Hai doanh nghiệp;\nCột\ta) giữ nguyên'
        lines = _lines([{'source_ref': 'block:0', 'kind': 'PARAGRAPH', 'text': text}])
        self.assertEqual([x['text'].strip() for x in lines],
                         ['2. Các bên gồm:', 'a) Một doanh nghiệp;', 'b) Hai doanh nghiệp;', 'Cột\ta) giữ nguyên'])
        self.assertTrue(all(text[x['start']:x['end']] == x['text'] for x in lines))


if __name__ == '__main__':
    unittest.main()

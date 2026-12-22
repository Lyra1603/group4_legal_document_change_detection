"""Commands over a whole Mục, points printed with an indent, and several phrase edits in one command."""
import unittest

from backend.app.document_processing.amendment_linker import _phrase_places, _phrase_series, _quoted
from test.demo_suite.test_grouped_and_phrase_commands import Compare
from test.demo_suite.test_web_demo import base_docx

V1 = base_docx('Chương II', 'Mục 1', 'KINH DOANH', 'Điều 6. Vi phạm về giấy phép', '1. Phạt giấy phép:', 'a) Cũ a;', 'b) Cũ b.',
               '2. Phạt 10 đồng.', 'Điều 7. Bảy', '1. Bảy.', 'Mục 2', 'KHÁC', 'Điều 8. Tám', '1. Tám.')


class OnV1(Compare):
    def compare(self, *s, base=V1):
        return super().compare(*s, base=base)


class DivisionTests(OnV1):
    def test_each_printed_article_is_one_item(self):
        items = self.compare('1. Sửa đổi, bổ sung Mục 1 Chương II như sau:', '“Mục 1', 'KINH DOANH', 'Điều 6. Mới',
                          'Một. Điều 6a. Thêm', 'Hai.”')
        read = [(i['operation'], i['target_locator'].split(' (')[0], i['after_text']) for i in items]
        self.assertEqual(read, [('AMEND', 'Điều 6', 'Điều 6. Mới\nMột.'), ('ADD', 'Điều 6a', 'Điều 6a. Thêm\nHai.'),
                                ('UNRESOLVED', 'Điều 7', None)])

    def test_changed_heading_gets_its_own_item(self):
        items = self.compare('1. Sửa đổi Mục 2 Chương II như sau:', '“Mục 2', 'TÊN MỚI', 'Điều 8. Mới', '1. Một.”')
        self.assertEqual([(i['target_locator'], i['applicability']) for i in items],
                         [('Tên Mục 2 Chương II', 'UNRESOLVED'), ('Điều 8', 'APPLIES')])

    def test_article_of_another_part_holds_the_command(self):
        items = self.compare('1. Sửa đổi Mục 1 Chương II như sau:', '“Mục 1', 'KINH DOANH', 'Điều 8. Mới', '1. Một.”')
        self.assertEqual([i['applicability'] for i in items], ['UNRESOLVED'])
        self.assertIsNone(items[0]['after_text'])


class PointListTests(OnV1):
    def test_indented_points_are_not_swallowed(self):
        items = self.compare('1. Bổ sung các điểm c, d vào sau điểm b khoản 1 Điều 6 như sau:', '“c) Mới c;\n d) Mới d.”')
        self.assertEqual([i['after_text'] for i in items], ['c) Mới c;', 'd) Mới d.'])

    def test_a_point_run_on_in_the_same_line_is_held(self):
        items = self.compare('1. Bổ sung các điểm c, d vào sau điểm b khoản 1 Điều 6 như sau:', '“c) Mới c; d) Mới d.”')
        self.assertTrue(items and all(i['after_text'] is None for i in items))

    def test_title_and_units_of_one_article(self):
        items = self.compare('1. Sửa đổi tên Điều 6 và sửa đổi, bổ sung điểm b khoản 1, khoản 2 Điều 6 như sau:',
                          'a) Sửa đổi tên Điều 6 như sau:', '“Điều 6. Tên mới”;', 'b) Sửa đổi điểm b khoản 1 như sau:', '“b) Mới b.”;',
                          'c) Sửa đổi khoản 2 như sau:', '“2. Mới.”.')
        self.assertEqual([(i['before_text'], i['after_text']) for i in items],
                         [('Điều 6. Vi phạm về giấy phép', 'Điều 6. Tên mới'), ('b) Cũ b.', 'b) Mới b.'), ('2. Phạt 10 đồng.', '2. Mới.')])


class PhraseSeriesTests(OnV1):
    def test_places_smaller_than_a_unit(self):
        self.assertEqual(_phrase_places('điểm a khoản 2 Điều 1, tên Mục 1 Chương II và tên Điều 6'),
                         [(('1', '2', 'a'), None, None), (None, None, 'tên Mục 1 Chương II'), (('6', None, None), 'title', None)])
        self.assertIsNone(_phrase_places('Phụ lục I và Điều 6'))

    def test_unreadable_part_holds_the_whole_command(self):
        self.assertIsNone(_phrase_series('Bãi bỏ cụm từ "a" tại Điều 1; giao Bộ trưởng quy định cụm từ "b".'))

    def test_edits_in_order(self):
        items = self.compare('1. Bãi bỏ cụm từ "giấy phép" tại đoạn mở đầu khoản 1 Điều 6; bổ sung cụm từ "tối đa" vào sau cụm từ '
                              '"Phạt" tại khoản 2 Điều 6 và vào trước cụm từ "Bảy" tại khoản 1 Điều 7.')
        self.assertEqual([i['after_text'] for i in items],
                         ['1. Phạt:\na) Cũ a;\nb) Cũ b.', '2. Phạt tối đa 10 đồng.', '1. tối đa Bảy.'])

    def test_repeated_phrase_in_a_title_stays_held(self):
        items = self.compare('1. Thay thế cụm từ "ph" bằng cụm từ "x" tại tên Điều 6.')
        self.assertIsNone(items[0]['after_text'])


class PayloadMarkTests(unittest.TestCase):
    def read(self, *texts):
        return _quoted([{'source_ref': f'block:{i}', 'text': t} for i, t in enumerate(texts)], 0)

    def test_point_label_with_a_slash(self):
        self.assertEqual(self.read('Điều 1. Bổ sung điểm d vào khoản 2 Điều 2 như sau:', 'd/ Mới.', 'Điều 2. Các ông')[0], 'd/ Mới.')


if __name__ == '__main__':
    unittest.main()

"""Commands under a grouping heading, edits of words, and appendices."""
import unittest
from fastapi.testclient import TestClient

from backend.demo import app
from backend.app.document_processing.amendment_linker import _appendices, _heading_units
from backend.app.schemas.report_validation import validate_report
from test.demo_suite.test_web_demo import amendment_docx, base_docx, docx

V1 = base_docx('Điều 3. Phạm vi', '1. Một.', '2. Hai:', 'a) Cũ a;', 'b) Cũ b.', '3. Ba có từ cần tìm ở đây.',
               'Điều 4. Khác', '1. Mức hỗ trợ là 10 đồng.', '2. Bốn hai.')


class Compare(unittest.TestCase):
    def compare(self, *s, base=V1):
        with TestClient(app) as client:
            response = client.post('/api/compare', files={'doc_v1': ('v1.docx', base),
                                                          'doc_s': ('s.docx', s[0] if isinstance(s[0], bytes) else amendment_docx(*s))})
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.report = response.json(); validate_report(self.report)
        return [r['amendment'] for r in self.report['results']]

    def places(self, items):
        return [(i['operation'], i['target_locator'].split(' (')[0], i['after_basis']) for i in items]


class GroupedCommandTests(Compare):
    def test_children_take_the_article_from_a_heading_that_lists_no_units(self):
        items = self.compare('1. Sửa đổi, bổ sung tên Điều và một số khoản, điểm của Điều 3 như sau:',
                             'a) Sửa đổi tên Điều như sau:', '“Điều 3. Phạm vi mới”',
                             'b) Sửa đổi, bổ sung khoản 1 như sau:', '“1. Một mới.”',
                             'c) Bổ sung điểm c vào sau điểm b khoản 2 như sau:', '“c) Thêm c.”')
        self.assertEqual(self.places(items), [
            ('AMEND', 'Điều 3', 'QUOTED'), ('AMEND', 'Điều 3 / khoản 1', 'QUOTED'),
            ('ADD', 'Điều 3 / khoản 2 / điểm c', 'QUOTED')])
        self.assertEqual(items[0]['before_text'], 'Điều 3. Phạm vi')
        self.assertTrue(all(any('một số khoản' in e['quote'] for e in i['evidence']) for i in items))

    def test_children_take_the_clause_too(self):
        items = self.compare('1. Sửa đổi, bổ sung khoản 2 Điều 3 như sau:',
                             'a) Sửa đổi, bổ sung điểm a như sau:', '“a) Mới a;”',
                             'b) Bổ sung các điểm c và d vào sau điểm b khoản 2 như sau:', '“c) Thêm c;', 'd) Thêm d.”')
        self.assertEqual([p[1] for p in self.places(items)],
                         ['Điều 3 / khoản 2 / điểm a', 'Điều 3 / khoản 2 / điểm c', 'Điều 3 / khoản 2 / điểm d'])
        self.assertTrue(all(i['applicability'] == 'APPLIES' for i in items))

    def test_article_heading_of_s_groups_numbered_commands(self):
        items = self.compare(docx('Điều 1. Sửa đổi, bổ sung Điều 3 của Văn bản mẫu A',
                                  '1. Bổ sung điểm c vào khoản 2 Điều 3 như sau:', '“c) Thêm c.”',
                                  '2. Sửa đổi khoản 1 như sau:', '“1. Một mới.”'))
        self.assertEqual([p[1] for p in self.places(items)], ['Điều 3 / khoản 2 / điểm c', 'Điều 3 / khoản 1'])

    def test_a_listed_unit_without_a_command_keeps_the_heading(self):
        items = self.compare('1. Sửa đổi, bổ sung khoản 1, khoản 3 Điều 3 như sau:',
                             'a) Sửa đổi khoản 1 như sau:', '“1. Một mới.”')
        self.assertTrue(any('khoản 3' in i['target_locator'] for i in items))

    def test_an_anchor_v1_lacks_is_not_guessed(self):
        items = self.compare('1. Bổ sung các điểm k và l vào sau điểm i khoản 2 Điều 3 như sau:', '“k) Thêm;', 'l) Thêm.”')
        self.assertTrue(all(i['after_text'] is None for i in items))

    def test_heading_units(self):
        self.assertEqual(_heading_units('Sửa đổi tên Điều và một số điểm của Điều 3 như sau:'), ('3', []))
        self.assertEqual(_heading_units('Sửa đổi, bổ sung khoản 1, điểm d khoản 2, bổ sung khoản 2a sau khoản 2 Điều 8 như sau:'),
                         ('8', [('8', '1', None), ('8', '2', 'd'), ('8', '2a', None)]))
        self.assertIsNone(_heading_units('Bổ sung Điều 5a vào sau Điều 5 như sau:'))


class LetterAfterVaoTests(Compare):
    def test_vao_is_not_read_as_va_plus_a_label(self):
        items = self.compare('1. Bổ sung điểm c vào khoản 2 Điều 3 như sau:', '“c) Thêm c.”')
        self.assertEqual([p[1] for p in self.places(items)], ['Điều 3 / khoản 2 / điểm c'])

    def test_added_clauses_before_vao(self):
        items = self.compare('1. Bổ sung khoản 4 và khoản 5 vào Điều 3 như sau:', '“4. Bốn.', '5. Năm.”')
        self.assertEqual([p[1] for p in self.places(items)], ['Điều 3 / khoản 4', 'Điều 3 / khoản 5'])


class PhraseEditTests(Compare):
    def test_words_added_before_and_after(self):
        items = self.compare('1. Bổ sung cụm từ “mới” vào sau cụm từ “từ cần tìm” tại khoản 3 Điều 3.',
                             '2. Bổ sung cụm từ “, thị xã” vào sau cụm từ “Bốn hai” tại khoản 2 Điều 4.',
                             '3. Bổ sung từ “chỉ” vào trước từ “có” tại khoản 3 Điều 3.')
        self.assertEqual([i['after_text'] for i in items], ['3. Ba có từ cần tìm mới ở đây.', '2. Bốn hai, thị xã.',
                                                            '3. Ba chỉ có từ cần tìm ở đây.'])
        self.assertEqual({i['after_basis'] for i in items}, {'DERIVED'})

    def test_each_listed_unit_is_checked_on_its_own(self):
        items = self.compare('1. Thay thế cụm từ “Cũ” bằng cụm từ “Mới” tại điểm a khoản 2, khoản 3 Điều 3 và khoản 1 Điều 4.')
        self.assertEqual([(i['target_locator'], i['after_text']) for i in items],
                         [('Điều 3 / khoản 2 / điểm a', 'a) Mới a;'), ('Điều 3 / khoản 3', None), ('Điều 4 / khoản 1', None)])

    def test_place_before_the_new_words(self):
        items = self.compare('1. Thay thế cụm từ “10 đồng” tại khoản 1 Điều 4 bằng cụm từ “20 đồng”.')
        self.assertEqual(items[0]['after_text'], '1. Mức hỗ trợ là 20 đồng.')

    def test_part_of_a_word_or_a_repeated_phrase_is_held(self):
        items = self.compare('1. Bổ sung từ “x” vào sau từ “ha” tại Điều 3, Điều 4.')
        self.assertTrue(items and all(i['after_text'] is None for i in items))


class UnlabelledPayloadTests(Compare):
    def test_v1_label_is_kept(self):
        items = self.compare('1. Khoản 1 Điều 4 được sửa đổi, bổ sung như sau:', '“Mức hỗ trợ là 20 đồng. Trả một lần.”')
        self.assertEqual((items[0]['after_text'], items[0]['after_basis']), ('1. Mức hỗ trợ là 20 đồng. Trả một lần.', 'DERIVED'))

    def test_payload_with_another_label_is_held(self):
        items = self.compare('1. Sửa đổi khoản 1 Điều 4 như sau:', '“Mức hỗ trợ:', '5. Năm.”')
        self.assertIsNone(items[0]['after_text'])


class AppendixTests(Compare):
    def test_each_appendix_is_its_own_held_item(self):
        items = self.compare('1. Thay thế Phụ lục I, Phụ lục II bằng Phụ lục I, Phụ lục II ban hành kèm theo Quyết định này.')
        self.assertEqual([(i['target_locator'], i['applicability']) for i in items],
                         [('Phụ lục I', 'UNRESOLVED'), ('Phụ lục II', 'UNRESOLVED')])
        self.assertIn('APPENDIX_NOT_COMPARED', {w['code'] for w in self.report['warnings']})

    def test_body_units_of_the_same_repeal_are_still_read(self):
        self.assertEqual(_appendices('Bãi bỏ khoản 2, Điều 18 và Phụ lục 3 của Thông tư số 16/2017/TT-BCT'),
                         ('Bãi bỏ khoản 2, Điều 18 ', ['Phụ lục 3']))

    def test_an_article_inside_an_appendix_is_not_a_body_article(self):
        self.assertIsNone(_appendices('Sửa đổi Khoản 2 Điều 3 Phụ lục IV - Hợp đồng')[0])
        items = self.compare('1. Sửa đổi khoản 1 Điều 3 Phụ lục I như sau:', '“1. Khác.”')
        self.assertTrue(all(i['after_text'] is None for i in items))

    def test_forms_carry_their_appendix(self):
        self.assertEqual(_appendices('Thay thế các Mẫu số 01, 04, bổ sung Mẫu số 01a sau Mẫu số 01 tại Phụ lục I ban hành kèm theo'),
                         ('', ['Phụ lục I / Mẫu số 01', 'Phụ lục I / Mẫu số 04', 'Phụ lục I / Mẫu số 01a']))


if __name__ == '__main__':
    unittest.main()

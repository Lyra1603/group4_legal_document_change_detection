"""Commands that used to be held: missing marks, several verbs, history of the target document."""
import unittest

from backend.app.document_processing.amendment_linker import _mixed_units, _passive_phrases, _quoted, _split_payload
from backend.app.document_processing.parser.legal_structure_parser import _attachment_starts, _cut_at_annex
from test.demo_suite.test_grouped_and_phrase_commands import Compare
from test.demo_suite.test_web_demo import base_docx

V1 = base_docx('Điều 6. Phạm vi', '1. Một.', '2. Hai:', 'a) Cũ a;', 'b) Cũ b.', '3. Ba, Sở Y tế, Sở Nội vụ.',
               'Điều 7. Khác', '1. Mức hỗ trợ là 10 đồng.', '2. Bốn hai.')


def quoted(*texts):
    return _quoted([{'source_ref': f'block:{i}', 'text': t} for i, t in enumerate(texts)], 0)


class PrintedPayloadTests(unittest.TestCase):
    def test_only_the_closing_mark_is_printed(self):
        value, refs, last = quoted('1. Điều 6 được sửa đổi như sau:', 'Điều 6. Mới', "Dòng hai''.", '2. Bãi bỏ Điều 7.')
        self.assertEqual((value, refs, last), ('Điều 6. Mới\nDòng hai', ['block:1', 'block:2'], 2))

    def test_no_mark_ends_at_the_next_number_of_s(self):
        self.assertEqual(quoted('1. Sửa đổi điểm a khoản 2 Điều 6 như sau:', 'a) Mới;', '2. Bãi bỏ Điều 7.')[0], 'a) Mới;')
        self.assertEqual(quoted('Điều 1. Sửa đổi điểm a khoản 2 Điều 6 như sau:', 'a) Mới;', 'Điều 2. Hiệu lực')[0], 'a) Mới;')

    def test_a_number_that_may_belong_to_the_payload_is_not_an_end(self):
        self.assertIsNone(quoted('1. Sửa đổi Điều 6 như sau:', 'Điều 6. Mới', '1. Một.', '2. Bổ sung ngân sách.', '3. Ba.'))
        self.assertIsNone(quoted('1. Sửa đổi Điều 6 như sau:', 'Điều 6. Mới', 'không có dòng kết thúc'))

    def test_text_that_is_not_the_new_wording(self):
        self.assertIsNone(quoted('1. Sửa đổi khoản 1 Điều 6 như sau:', '1. Mới.', 'Điều 9. Khác”.', '2. Bãi bỏ Điều 7.'))
        self.assertIsNone(quoted('1. Sửa đổi khoản 1 Điều 6 như sau:', '(Theo Phụ lục kèm theo)', '2. Bãi bỏ Điều 7.'))
        self.assertIsNone(quoted('1. Sửa đổi khoản 1 Điều 6 như sau:', '3. Khoản khác.', '2. Bãi bỏ Điều 7.'))
        self.assertIsNone(quoted('1. Sửa đổi Điều 6 như sau:', 'Một câu không nhãn.', '2. Bãi bỏ Điều 7.'))

    def test_the_next_item_of_s_is_not_payload(self):
        value, _, last = quoted('18. Sửa đổi Điều 7 như sau:', '“Điều 7. Mới.”', '19. Trong Nghị định này, từ “a” là “b”.')
        self.assertEqual((value, last), ('Điều 7. Mới.', 1))


class CommandReadingTests(unittest.TestCase):
    def test_each_verb_has_its_own_units(self):
        read = lambda text: [(verb.casefold(), key) for verb, key, _ in _mixed_units(text)]
        self.assertEqual(read('Sửa đổi, bổ sung khoản 2 và bổ sung khoản 4 của Điều 27 như sau:'),
                         [('sửa đổi, bổ sung', ('27', '2', None)), ('bổ sung', ('27', '4', None))])
        self.assertEqual(read('Sửa đổi nơi nộp hồ sơ; sửa đổi Điểm i và bổ sung Điểm k vào Khoản 1 Điều 5 như sau:'),
                         [('sửa đổi', None), ('sửa đổi', ('5', '1', 'i')), ('bổ sung', ('5', '1', 'k'))])

    def test_unreadable_verbs_stay_held(self):
        for text in ('Sửa đổi khoản 1 Điều 5 và bổ sung khoản 3 Điều 6 như sau:', 'Sửa đổi và bổ sung khoản 3 Điều 6 như sau:',
                     'Sửa đổi khoản 1 và bổ sung khoản 1 Điều 6 như sau:', 'Sửa đổi điểm a và bổ sung Điều 6 như sau:'):
            self.assertIsNone(_mixed_units(text), text)

    def test_one_new_phrase_for_several_old_ones(self):
        self.assertEqual(_passive_phrases('Cụm từ "a b" tại Điều 3 và Điều 20, cụm từ "a" tại Điều 19 được thay bằng cụm từ "c".'),
                         [('a b', 'c', None, 'Điều 3 và Điều 20'), ('a', 'c', None, 'Điều 19')])
        self.assertIsNone(_passive_phrases('Cụm từ "a", cụm từ "b" tại Điều 3 được thay bằng cụm từ "c".'))

    def test_points_followed_by_a_whole_clause(self):
        keys = [('15', '3', 'c'), ('15', '6', None)]
        self.assertEqual(_split_payload('c) Mới c.\n6. Sáu:\na) Một.', keys), {keys[0]: 'c) Mới c.', keys[1]: '6. Sáu:\na) Một.'})
        self.assertIsNone(_split_payload('c) Mới c.\n6. Sáu.\nĐiều 16. Khác', keys))
        self.assertIsNone(_split_payload('c) Mới c.\nd) Lạ.\n6. Sáu.', keys))


class HeldFormTests(Compare):
    def compare(self, *s, base=V1):
        return super().compare(*s, base=base)

    def test_mixed_verbs_give_one_item_per_unit(self):
        items = self.compare('1. Sửa đổi, bổ sung khoản 2 và bổ sung khoản 4 của Điều 6 như sau:',
                             '“Điều 6. Phạm vi', '2. Hai mới.', '4. Bốn mới.”')
        self.assertEqual(self.places(items), [('AMEND', 'Điều 6 / khoản 2', 'QUOTED'), ('ADD', 'Điều 6 / khoản 4', 'QUOTED')])
        self.assertEqual([i['after_text'] for i in items], ['2. Hai mới.', '4. Bốn mới.'])

    def test_wording_without_an_address_stays_visible(self):
        items = self.compare('1. Sửa đổi nơi nộp hồ sơ và bổ sung Điểm c vào Khoản 2 Điều 6 như sau:',
                             '“Nơi nộp: Sở.', 'c) Thêm c.”')
        self.assertEqual([(i['target_locator'].split(' (')[0], i['after_text']) for i in items],
                         [('nơi nộp hồ sơ', None), ('Điều 6 / khoản 2 / điểm c', 'c) Thêm c.')])

    def test_added_wording_of_a_unit_v1_has(self):
        items = self.compare('1. Điểm a khoản 2 Điều 6 được bổ sung như sau:', '“a) Cũ a và mới;”')
        self.assertEqual((items[0]['operation'], items[0]['after_text']), ('AMEND', 'a) Cũ a và mới;'))
        # Only part of khoản 2 is printed: it does not stand for the whole of it.
        items = self.compare('1. Khoản 2 Điều 6 được bổ sung như sau:', '“2. Hai:', 'c) Thêm c.”')
        self.assertIsNone(items[0]['after_text'])

    def test_history_of_the_target_document_is_not_a_second_operation(self):
        base = base_docx('Số: 10/2020/TT-BTP', 'Điều 6. Phạm vi', '1. Một.')
        items = self.compare('1. Sửa đổi, bổ sung khoản 1 Điều 6 của Thông tư số 10/2020/TT-BTP được sửa đổi, bổ sung năm 2023 như sau:',
                             '“1. Mới.”', base=base)
        self.assertEqual(items[0]['operation'], 'AMEND')

    def test_a_removed_phrase_takes_its_comma(self):
        items = self.compare('1. Bãi bỏ cụm từ “Sở Y tế” tại khoản 3 Điều 6.')
        self.assertEqual(items[0]['after_text'], '3. Ba, Sở Nội vụ.')

    def test_unlabelled_unmarked_payload_keeps_the_label_of_v1(self):
        items = self.compare('1. Sửa đổi lại Khoản 1, Điều 7 như sau:', 'Mức hỗ trợ là 20 đồng.', '2. Bãi bỏ khoản 2 Điều 7.')
        self.assertEqual((items[0]['after_text'], items[0]['after_basis']), ('1. Mức hỗ trợ là 20 đồng.', 'DERIVED'))


class AttachedRegulationTests(unittest.TestCase):
    def starts(self, *texts):
        return _attachment_starts([{'source_ref': f'block:{i}', 'kind': 'PARAGRAPH', 'text': t} for i, t in enumerate(texts, 1)])

    def test_title_in_capitals_on_one_line(self):
        self.assertEqual(self.starts('Điều 1. Ban hành.', 'QUY ĐỊNH VỀ QUẢN LÝ TÀI SẢN', 'Điều 1: Phạm vi'), [1])
        self.assertEqual(self.starts('Điều 1. Ban hành.', 'Quy định về quản lý tài sản', 'Điều 1: Phạm vi'), [])

    def test_a_quote_left_open_in_a_recital(self):
        texts = ('Căn cứ Nghị định “Về thi hành Luật";', 'Điều 1. Ban hành.', 'QUY ĐỊNH', 'Điều 1. Phạm vi')
        self.assertEqual(self.starts(*texts), [2])
        blocks = [{'source_ref': 'block:1', 'kind': 'PARAGRAPH', 'text': t} for t in (*texts[:2], 'Nơi nhận: như trên')]
        self.assertEqual(len(_cut_at_annex(blocks)[0]), 2)


if __name__ == '__main__':
    unittest.main()

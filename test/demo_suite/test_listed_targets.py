"""Instructions that name several units, and target numbers inside a title."""
import unittest
from fastapi.testclient import TestClient
from backend.demo import app
from backend.app.schemas.report_validation import validate_report
from backend.app.document_processing.amendment_linker import (
    _named_codes, _split_payload, link_amendments, locator_list)
from backend.app.document_processing.document_adapter import adapt_documents
from test.demo_suite.test_web_demo import base_docx, amendment_docx


class TitleNumberTests(unittest.TestCase):
    def test_number_inside_the_target_title_is_not_a_second_target(self):
        text = ('Bãi bỏ Điều 7 của Nghị định số 77/2001/NĐ-CP ngày 22 tháng 10 năm 2001 của Chính phủ '
                'quy định chi tiết về đăng ký kết hôn theo Nghị quyết số 35/2000/QH10 của Quốc hội')
        self.assertEqual(_named_codes(text), ['77/2001/NĐ-CP'])

    def test_coordinated_targets_stay_separate(self):
        self.assertEqual(len(_named_codes('Luật Đất đai số 31/2024/QH15, Luật Nhà ở số 27/2023/QH15')), 2)
        self.assertEqual(len(_named_codes('Luật A số 1/2020/QH14 quy định về x và Luật B số 2/2021/QH15')), 2)

    def test_prior_amending_number_without_title_words_is_kept(self):
        self.assertEqual(len(_named_codes('Nghị định số 1/2020/NĐ-CP, Nghị định số 2/2021/NĐ-CP')), 2)


class LocatorListTests(unittest.TestCase):
    def test_smaller_units_bind_to_the_next_larger_one(self):
        self.assertEqual(locator_list('Bãi bỏ điểm b khoản 7 Điều 6, khoản 2 Điều 12 của Thông tư số 8/2018/TT-BTP'),
                         [('6', '7', 'b'), ('12', '2', None)])
        self.assertEqual(locator_list('Bãi bỏ quy định tại điểm b khoản 1 Điều 1 và Điều 7 của Nghị định'),
                         [('1', '1', 'b'), ('7', None, None)])
        self.assertEqual(locator_list('Sửa đổi, bổ sung điểm a, điểm b khoản 4 Điều 17 như sau:'),
                         [('17', '4', 'a'), ('17', '4', 'b')])

    def test_a_point_after_a_clause_binds_to_the_next_clause(self):
        self.assertEqual(locator_list('Bãi bỏ điểm b khoản 1, điểm b khoản 2 và khoản 5 Điều 34 Thông tư số 11/2022/TT-NHNN.'),
                         [('34', '1', 'b'), ('34', '2', 'b'), ('34', '5', None)])
        self.assertEqual(locator_list('Bãi bỏ khoản 1, điểm a khoản 2 Điều 3.'), [('3', '1', None), ('3', '2', 'a')])

    def test_bare_labels_repeat_the_level_before_them(self):
        self.assertEqual(locator_list('Sửa đổi, bổ sung các khoản 5, 6, 7 Điều 34 như sau:'),
                         [('34', '5', None), ('34', '6', None), ('34', '7', None)])

    def test_unreadable_lists_are_not_guessed(self):
        for text in ('Sửa đổi khoản 1 đến khoản 3 Điều 2', 'Sửa đổi điểm a Điều 3',
                     'Sửa đổi khoản 1 điểm a Điều 3', 'Sửa đổi khoản 2 Điều 3 Mục 2',
                     'Bãi bỏ Điều 3 của Quyết định số 71/2011/QĐ-UBND và các Điều 5, Điều 7'):
            with self.subTest(text=text):
                self.assertIsNone(locator_list(text))

    def test_payload_splits_only_on_exactly_the_listed_labels(self):
        keys = [('34', '5', None), ('34', '6', None)]
        parts = _split_payload('Điều 34. Tên\n5. Năm.\ntiếp\n6. Sáu.', keys)
        self.assertEqual(parts, {keys[0]: '5. Năm.\ntiếp', keys[1]: '6. Sáu.'})
        self.assertIsNone(_split_payload('5. Năm.\n7. Bảy.', keys))
        self.assertIsNone(_split_payload('Lời dẫn\n5. Năm.\n6. Sáu.', keys))


class ListedTargetApiTests(unittest.TestCase):
    def compare(self, base, *s):
        with TestClient(app) as client:
            response = client.post('/api/compare', files={'doc_v1': ('v1.docx', base),
                                                          'doc_s': ('s.docx', amendment_docx(*s))})
        self.assertEqual(response.status_code, 200, response.text[:500])
        report = response.json(); validate_report(report)
        self.report = report
        return [r['amendment'] for r in report['results']]

    def warning_codes(self):
        return {w['code'] for w in self.report.get('warnings', [])}

    def test_one_instruction_over_existing_and_new_clauses(self):
        values = self.compare(base_docx('Điều 3. Phí', '5. Cũ năm.'),
                              'Sửa đổi, bổ sung các khoản 5, 6 Điều 3 như sau:',
                              '“Điều 3. Phí', '5. Mới năm.', '6. Mới sáu.”')
        self.assertEqual([(v['operation'], v['target_locator'].split(' (')[0]) for v in values],
                         [('AMEND', 'Điều 3 / khoản 5'), ('ADD', 'Điều 3 / khoản 6')])
        self.assertEqual([v['after_text'] for v in values], ['5. Mới năm.', '6. Mới sáu.'])
        self.assertEqual(values[0]['before_text'], '5. Cũ năm.')
        self.assertEqual(len({v['amendment_id'] for v in values}), 2)
        self.assertTrue(all(v['needs_review'] for v in values))

    def test_mislabelled_shared_payload_keeps_every_unit_for_review(self):
        values = self.compare(base_docx('Điều 3. Phí', '5. Cũ năm.', '6. Cũ sáu.'),
                              'Sửa đổi các khoản 5, 6 Điều 3 như sau:', '“5. Mới năm.', '7. Lạ.”')
        self.assertEqual(len(values), 2)
        self.assertTrue(all(v['after_text'] is None for v in values))

    def test_points_across_articles_are_listed_separately(self):
        values = self.compare(base_docx('Điều 1. Một', '1. Khoản.', 'a) A.', 'b) B.', 'Điều 2. Hai', 'Nội dung.'),
                              'Bãi bỏ điểm b khoản 1 Điều 1 và Điều 2 của Văn bản mẫu A.')
        self.assertEqual([v['target_locator'] for v in values], ['Điều 1 / khoản 1 / điểm b', 'Điều 2'])
        self.assertTrue(all(v['operation'] == 'REPEAL' for v in values))

    def test_phrase_removed_from_listed_units_is_not_a_unit_repeal(self):
        values = self.compare(base_docx('Điều 7. Cũ', '3. Giao hoặc đấu thầu.', '4. Đặt hoặc đấu thầu.'),
                              'Bãi bỏ cụm từ “hoặc đấu thầu” tại khoản 3, 4 Điều 7 của Văn bản mẫu A.')
        self.assertTrue(values)
        self.assertFalse(any(v['operation'] == 'REPEAL' and v['applicability'] == 'APPLIES' for v in values))

    def test_phrase_repeal_edits_each_unit_and_never_repeals_it(self):
        base = base_docx('Điều 7. Cũ', '3. Theo mẫu A.', '4. Theo mẫu A.')
        for command in ('Bãi bỏ cụm từ “mẫu A” tại khoản 3, 4 Điều 7 của Văn bản mẫu A.',
                        'Bãi bỏ cụm từ "mẫu A" tại khoản 3, 4 Điều 7 của Văn bản mẫu A.',
                        'Bãi bỏ cụm từ ‘mẫu A’ tại khoản 3, 4 Điều 7 của Văn bản mẫu A.',
                        'Bãi bỏ cụm từ «mẫu A» tại khoản 3, 4 Điều 7 của Văn bản mẫu A.',
                        'Bãi bỏ nội dung “mẫu A” tại khoản 3, 4 Điều 7 của Văn bản mẫu A.'):
            with self.subTest(command=command):
                values = self.compare(base, command)
                self.assertEqual([(v['operation'], v['after_basis'], v['after_text']) for v in values],
                                 [('AMEND', 'DERIVED', '3. Theo.'), ('AMEND', 'DERIVED', '4. Theo.')])

    def test_phrase_repeal_missing_from_one_unit_holds_only_that_unit(self):
        values = self.compare(base_docx('Điều 7. Cũ', '3. Theo mẫu A.', '4. Theo mẫu Ab.'),
                              'Bãi bỏ cụm từ “mẫu A” tại khoản 3, 4 Điều 7 của Văn bản mẫu A.')
        self.assertEqual([v['after_basis'] for v in values], ['DERIVED', 'UNRESOLVED'])
        self.assertIn('PHRASE_NOT_FOUND', self.warning_codes())

    def test_partial_repeal_without_a_quoted_phrase_is_held(self):
        value, = self.compare(base_docx('Điều 7. Cũ', '3. Theo mẫu A.'),
                              'Bãi bỏ nội dung quy định về mẫu tại khoản 3 Điều 7 của Văn bản mẫu A.')
        self.assertEqual((value['operation'], value['applicability']), ('UNRESOLVED', 'UNRESOLVED'))

    def test_repeal_list_separated_by_semicolons(self):
        values = self.compare(base_docx('Điều 5. Cũ', '2. Hai.', 'Điều 8. Tám', '2. Hai.'),
                              'Bãi bỏ khoản 2 Điều 8; khoản 2 Điều 5 của Văn bản mẫu A.')
        self.assertEqual([(v['operation'], v['target_locator'], v['applicability']) for v in values],
                         [('REPEAL', 'Điều 8 / khoản 2', 'APPLIES'), ('REPEAL', 'Điều 5 / khoản 2', 'APPLIES')])

    def test_whole_unit_repeal_still_applies(self):
        value, = self.compare(base_docx('Điều 7. Cũ', '3. Ba.', '4. Bốn.'),
                              'Bãi bỏ khoản 3 Điều 7 của Văn bản mẫu A.')
        self.assertEqual((value['operation'], value['applicability']), ('REPEAL', 'APPLIES'))

    def test_quote_across_a_printed_page_break_cites_only_its_own_blocks(self):
        values = self.compare(base_docx('Điều 3. Phí', '1. Cũ.'),
                              'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Phần đầu của câu', '',
                              'CÔNG BÁO/Số 695 + 696/Ngày 18-5-2025\t73', 'và phần sau.”')
        value, = values
        self.assertEqual(value['after_text'], '1. Phần đầu của câu\nvà phần sau.')

    def test_a_number_alone_in_a_quote_is_payload(self):
        for value in ('30', '2025', '15%', '5.000.000'):
            with self.subTest(value=value):
                result, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'),
                                       'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Thời hạn là', value, 'ngày.”')
                self.assertEqual(result['after_text'], f'1. Thời hạn là\n{value}\nngày.')
                self.assertNotIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def page_break(self, number, header):
        result, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'),
                               'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Thời hạn là', number, '', header, 'ngày.”')
        return result['after_text']

    def test_number_confirmed_by_the_header_page_is_dropped(self):
        self.assertEqual(self.page_break('73', 'CÔNG BÁO/Số 695 + 696/Ngày 18-5-2025\t73'),
                         '1. Thời hạn là\nngày.')
        self.assertEqual(self.page_break('74', '74\tCÔNG BÁO/Số 695 + 696/Ngày 18-5-2025'),
                         '1. Thời hạn là\nngày.')
        self.assertNotIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def test_number_that_differs_from_the_header_page_is_payload(self):
        self.assertEqual(self.page_break('30', 'CÔNG BÁO/Số 695 + 696/Ngày 18-5-2025\t73'),
                         '1. Thời hạn là\n30\nngày.')
        self.assertNotIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def test_number_beside_a_header_without_page_is_kept_for_review(self):
        self.assertEqual(self.page_break('30', 'CÔNG BÁO/Số 695 + 696/Ngày 18-5-2025'),
                         '1. Thời hạn là\n30\nngày.')
        self.assertIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def test_page_numbers_on_their_own_lines_are_dropped_when_they_run_on(self):
        header = 'CÔNG BÁO/Số 295 + 296/Ngày 05-3-2015'
        result, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'),
                               'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Thời hạn là', header, '71',
                               'ba mươi', header, '72', 'ngày.”')
        self.assertEqual(result['after_text'], '1. Thời hạn là\nba mươi\nngày.')
        self.assertNotIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def test_numbers_around_one_header_do_not_confirm_each_other(self):
        header = 'CÔNG BÁO/Số 695 + 696/Ngày 18-5-2025'
        for lines, kept in [
                (('30', header, '31'), '30\n31'),
                # Another header confirms 31 only; 30 stays for review.
                (('30', header, '31', 'hoặc', header, '32'), '30\nhoặc'),
                # Either side could be the page: keep both.
                ((header, '29', 'và', '30', header, '31', 'hoặc', header, '32'), '30\n31\nhoặc')]:
            with self.subTest(lines=lines):
                result, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'),
                                       'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Thời hạn là', *lines, 'ngày.”')
                self.assertIn(kept, result['after_text'])
                self.assertIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def test_commands_merged_into_one_block_are_read_separately(self):
        values = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.', 'Điều 5. Phí', '1. Phí cũ.', '2. Hai.'),
                              '1. Sửa đổi, bổ sung khoản 1 Điều 3 \n\t“1. Mới một.”; \n'
                              '\t2. Sửa đổi, bổ sung khoản 1 Điều 5 \n\t“1. Phí mới,', 'phần sau.”; ')
        self.assertEqual([v['target_locator'].split(' (')[0] for v in values],
                         ['Điều 3 / khoản 1', 'Điều 5 / khoản 1'])
        self.assertEqual([v['after_text'] for v in values], ['1. Mới một.', '1. Phí mới,\nphần sau.'])
        # Both commands still cite the one block they were printed in.
        self.assertEqual(values[0]['instruction']['source_refs'], values[1]['instruction']['source_refs'])

    def test_command_inside_an_open_quote_is_not_split_out(self):
        value, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.', 'Điều 5. Phí', '1. Phí cũ.'),
                              'Sửa đổi khoản 1 Điều 3 như sau:',
                              '“1. Mẫu lệnh gồm\n2. Sửa đổi khoản 1 Điều 5\n“1. Ví dụ.” là hết.”')
        self.assertTrue(value['target_locator'].startswith('Điều 3 / khoản 1'))
        self.assertIn('2. Sửa đổi khoản 1 Điều 5', value['after_text'])

    def test_unclosed_quote_does_not_swallow_the_commands_after_it(self):
        values = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.', '2. Hai.'),
                              '1. Sửa đổi, bổ sung khoản 1 Điều 3 như sau:', '“1. Mới, thiếu ngoặc đóng.',
                              'Điều 2. Bãi bỏ một số quy định tại Thông tư số 22/2019/TT-NHNN',
                              '1. Bãi bỏ khoản 2 Điều 3 Thông tư số 22/2019/TT-NHNN.',
                              'Phụ lục', 'Ghi cụm từ: “Dùng cho thực phẩm”.')
        self.assertFalse(any('Bãi bỏ' in (v['after_text'] or '') for v in values))
        # The unit is located, but its new text stays unknown rather than guessed.
        self.assertEqual([(v['after_text'], v['after_basis']) for v in values
                          if v['target_locator'].startswith('Điều 3 / khoản 1')], [(None, 'UNRESOLVED')])
        self.assertTrue(any(v['instruction']['quote'].startswith('1. Bãi bỏ khoản 2 Điều 3') for v in values))

    def test_closed_quote_may_contain_a_command_naming_a_document(self):
        value, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'),
                              'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Hiệu lực:',
                              '1. Bãi bỏ khoản 2 Điều 3 Thông tư số 22/2019/TT-NHNN.', 'Hết.”')
        self.assertIn('Bãi bỏ khoản 2 Điều 3 Thông tư', value['after_text'])

    def test_number_that_breaks_the_page_run_is_kept_for_review(self):
        header = 'CÔNG BÁO/Số 295 + 296/Ngày 05-3-2015'
        result, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'),
                               'Sửa đổi khoản 1 Điều 3 như sau:', '“1. Thời hạn là', '30', header, '71',
                               'hoặc', header, '72', 'ngày.”')
        self.assertEqual(result['after_text'], '1. Thời hạn là\n30\nhoặc\nngày.')
        self.assertIn('PAGE_NUMBER_UNVERIFIED', self.warning_codes())

    def test_article_said_to_be_supplemented_gains_the_quoted_clause(self):
        values = self.compare(base_docx('Điều 7. Sổ', '1. Có.', '6. Sáu.'),
                              'Điều 7 được bổ sung như sau:', '“7. Bảy mới.”')
        value, = values
        self.assertEqual(value['operation'], 'ADD')
        self.assertTrue(value['target_locator'].startswith('Điều 7 / khoản 7'))
        self.assertEqual(value['after_text'], '7. Bảy mới.')

    def test_points_listed_by_the_parent_inherit_its_clause(self):
        values = self.compare(base_docx('Điều 5. Cũ', '2. Hai:', 'd) Cũ d.', 'k) Cũ k.'),
                              '1. Sửa đổi, bổ sung điểm d và bổ sung điểm m khoản 2 Điều 5 như sau:',
                              'a) Sửa đổi, bổ sung điểm d như sau:', '“d) Mới d.”',
                              'b) Bổ sung điểm m như sau:', '“m) Mới m.”')
        self.assertEqual([(v['operation'], v['target_locator'].split(' (')[0], v['after_text']) for v in values],
                         [('AMEND', 'Điều 5 / khoản 2 / điểm d', 'd) Mới d.'),
                          ('ADD', 'Điều 5 / khoản 2 / điểm m', 'm) Mới m.')])

    def test_lettered_children_inherit_the_article_of_the_parent(self):
        values = self.compare(base_docx('Điều 2. Cũ', '2. Hai:', 'a) Cũ a.'),
                              '1. Sửa đổi, bổ sung Điều 2 như sau:',
                              'a) Sửa đổi, bổ sung điểm a khoản 2 như sau:', '“a) Mới a.”',
                              'b) Bổ sung khoản 3 vào sau khoản 2 như sau:', '“3. Mới ba.”',
                              'c) Bổ sung điểm b vào sau điểm a khoản 2 như sau:', '“b) Mới b.”')
        self.assertEqual([(v['operation'], v['target_locator'].split(' (')[0], v['after_text']) for v in values],
                         [('AMEND', 'Điều 2 / khoản 2 / điểm a', 'a) Mới a.'),
                          ('ADD', 'Điều 2 / khoản 3', '3. Mới ba.'),
                          ('ADD', 'Điều 2 / khoản 2 / điểm b', 'b) Mới b.')])

    def test_command_and_payload_in_one_paragraph(self):
        value, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'), 'Sửa đổi khoản 1 Điều 3 như sau: “1. Mới.”')
        self.assertEqual((value['after_basis'], value['after_text']), ('QUOTED', '1. Mới.'))

    def test_new_title_replaces_the_title_line_only(self):
        value, = self.compare(base_docx('Điều 4. Tên cũ', '1. Giữ nguyên.'),
                              'Sửa đổi tên Điều 4 như sau:', '“Điều 4. Tên mới”')
        self.assertEqual((value['before_text'], value['after_text']), ('Điều 4. Tên cũ', 'Điều 4. Tên mới'))

    def test_part_of_a_unit_is_not_a_whole_replacement(self):
        value, = self.compare(base_docx('Điều 4. Tên', '1. Một.', '2. Hai.'),
                              'Sửa đổi đoạn 2 khoản 1 Điều 4 như sau:', '“1. Chỉ một đoạn.”')
        self.assertEqual((value['applicability'], value['after_basis']), ('APPLIES', 'UNRESOLVED'))
        self.assertIn('UNSUPPORTED_UNIT_PART', self.warning_codes())

    def test_inner_quotation_at_a_line_end_does_not_close_the_payload(self):
        value, = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.'), 'Sửa đổi khoản 1 Điều 3 như sau:',
                              '“1. Ghi “tổng hợp” hay “nhân tạo”.', 'Và phần sau.”')
        self.assertEqual(value['after_text'], '1. Ghi “tổng hợp” hay “nhân tạo”.\nVà phần sau.')

    def test_next_command_with_non_breaking_spaces_ends_the_payload(self):
        values = self.compare(base_docx('Điều 3. Hạn', '1. Cũ.', 'Điều 5. Phí', '1. Phí.'),
                              '1. Sửa\xa0đổi khoản 1 Điều 3 như sau:', '“1. Mới ba.”',
                              '2.\xa0 Sửa\xa0đổi khoản 1 Điều 5 như sau:', '“1. Mới năm.”')
        self.assertEqual([v['after_text'] for v in values], ['1. Mới ba.', '1. Mới năm.'])

    def test_passive_command_without_duoc(self):
        value, = self.compare(base_docx('Điều 5. Phí', '1. Cũ.'),
                              '2. Điều 5 sửa đổi, bổ sung như sau:', '“Điều 5. Phí', '1. Mới.”')
        self.assertEqual((value['target_locator'], value['after_text']), ('Điều 5', 'Điều 5. Phí\n1. Mới.'))


def _boundary(v1, s):
    def parsed(did, texts):
        return [{'source_ref': f'{did}{i}', 'text': t} for i, t in enumerate(texts)]
    article = {'kind': 'ARTICLE', 'label': '7', 'node_id': 'v1:7', 'heading': 'Phí',
               'full_text': '\n'.join(t.strip() for t in v1[1:]),
               'source_refs': [f'v1{i}' for i in range(1, len(v1))], 'children': []}
    return adapt_documents([
        {'document_id': 'v1', 'filename': 'v1.docx', 'source_blocks': parsed('v1', v1), 'articles': [article]},
        {'document_id': 's', 'filename': 's.docx', 'source_blocks': parsed('s', s), 'articles': []}])


class TargetFromTitleTests(unittest.TestCase):
    COMMAND = ['Điều 1. Sửa đổi, bổ sung Điều 7 như sau:', '“Điều 7. Phí mới.”']

    def link(self, title, v1=('Số: 32/2014/TT-BCT', 'Điều 7. Phí', 'Cũ.')):
        return link_amendments(_boundary(list(v1), [title, 'Căn cứ Luật Điện lực;', *self.COMMAND]))

    def test_title_naming_one_document_identifies_the_target(self):
        items, _ = self.link('Thông tư sửa đổi, bổ sung một số điều của Thông tư số 32/2014/TT-BCT')
        self.assertEqual((items[-1]['applicability'], items[-1]['after_text']), ('APPLIES', 'Điều 7. Phí mới.'))
        self.assertIn('s0', [r for e in items[-1]['evidence'] for r in e['source_refs']])

    def test_title_naming_another_or_two_documents_does_not(self):
        items, _ = self.link('Thông tư sửa đổi, bổ sung một số điều của Thông tư số 99/2013/TT-BCT')
        self.assertEqual(items[-1]['applicability'], 'OTHER_DOCUMENT')
        items, _ = self.link('Sửa đổi Thông tư số 32/2014/TT-BCT và Thông tư số 99/2013/TT-BCT')
        self.assertEqual(items[-1]['applicability'], 'UNRESOLVED')

    def test_blank_line_inside_a_block_of_v1_still_resolves(self):
        items, _ = self.link('Sửa đổi Thông tư số 32/2014/TT-BCT', ('Số: 32/2014/TT-BCT', 'Điều 7. Phí\n', 'Cũ.'))
        self.assertEqual((items[-1]['applicability'], items[-1]['before_text']), ('APPLIES', 'Điều 7. Phí\n\nCũ.'))

    def test_running_header_is_left_out_of_the_old_text(self):
        header = 'CÔNG BÁO/Số 295 + 296/Ngày 05-3-2015'
        boundary = _boundary(['Số: 32/2014/TT-BCT', 'Điều 7. Phí', header, 'Cũ.'], ['x'])
        self.assertEqual(boundary.clauses['v1'][0]['content'], 'Điều 7. Phí\nCũ.')

    def test_a_quote_not_found_in_the_source_holds_only_its_item(self):
        boundary = _boundary(['Số: 32/2014/TT-BCT', 'Điều 7. Phí', 'Cũ.'],
                             ['Sửa đổi Thông tư số 32/2014/TT-BCT', *self.COMMAND])
        boundary.clauses['v1'][0]['content'] = 'Điều 7. Không có trong nguồn'
        items, warnings = link_amendments(boundary)
        self.assertEqual((items[-1]['applicability'], items[-1]['after_text']), ('UNRESOLVED', None))
        self.assertIn('EVIDENCE_NOT_VERBATIM', {w['code'] for w in warnings})


if __name__ == '__main__':
    unittest.main()

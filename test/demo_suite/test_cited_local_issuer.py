"""S often cites its own province as "Ủy ban nhân dân tỉnh", without a name."""
import unittest
from types import SimpleNamespace

from backend.app.document_processing.target_lookup import _header_issuer, discover_targets, verify_comparison_base
from backend.app.pipeline import PipelineInputError
from unittest.mock import patch

NUMBER = '22/2012/QĐ-UBND'


def document(*lines):
    return SimpleNamespace(tree={'source_blocks': [dict(source_ref=f'block:{i}', text=x) for i, x in enumerate(lines, 1)]},
                           document=SimpleNamespace(path='unused', filename='s.docx'))


def amendment(province='TỈNH TRÀ VINH', cited='Ủy ban nhân dân tỉnh', head='ỦY BAN NHÂN DÂN'):
    return document('QUYẾT ĐỊNH', 'Về việc sửa đổi Quy định ký quỹ', '______', f'{head} {province}', 'Căn cứ Luật Đầu tư;',
                    f'Điều 1. Sửa đổi một số điều của Quyết định số {NUMBER} ngày 27/8/2012 của {cited}, như sau:',
                    '1. Bãi bỏ Điều 3.')


def base(province='TỈNH TRÀ VINH'):
    return document(f'Số: {NUMBER}', 'Trà Vinh, ngày 27 tháng 8 năm 2012', 'QUYẾT ĐỊNH', 'Ban hành Quy định ký quỹ',
                    f'ỦY BAN NHÂN DÂN {province}', 'Căn cứ Luật Đầu tư;', 'Điều 1. Một.')


class CitedLocalIssuerTests(unittest.TestCase):
    def verify(self, v1, s):
        return verify_comparison_base(v1, s, [], expected_number=NUMBER, verified_number=NUMBER)

    def refused(self, v1, s):
        with self.assertRaises(PipelineInputError) as caught:
            self.verify(v1, s)
        return caught.exception.code

    def test_the_province_of_s_is_meant(self):
        for cited in ('Ủy ban nhân dân tỉnh', 'UBND tỉnh', 'uỷ ban nhân dân tỉnh', 'Ủy ban nhân dân tỉnh Trà Vinh'):
            with self.subTest(cited=cited):
                self.assertEqual(self.verify(base(), amendment(cited=cited)), NUMBER)

    def test_v1_of_another_province_is_refused(self):
        self.assertEqual(self.refused(base('TỈNH TÂY NINH'), amendment()), 'V1_IDENTITY_MISMATCH')

    def test_v1_that_shows_no_authority_is_refused(self):
        self.assertEqual(self.refused(document('Ngày 27 tháng 8 năm 2012', 'Điều 1. Một.'), amendment()), 'V1_IDENTITY_UNVERIFIED')

    def test_no_guess_when_s_does_not_say_who_it_is_or_is_another_level(self):
        self.assertEqual(self.refused(base(), amendment(head='', province='')), 'V1_ISSUER_UNVERIFIED')
        self.assertEqual(self.refused(base(), amendment(province='HUYỆN CÀNG LONG')), 'V1_ISSUER_UNVERIFIED')

    def test_the_council_of_the_same_province(self):
        # UBND of S cites a decision of "Hội đồng nhân dân tỉnh": same province, other body.
        self.assertEqual(self.refused(base(), amendment(cited='Hội đồng nhân dân tỉnh')), 'V1_IDENTITY_MISMATCH')

    def test_spellings_of_one_place_agree(self):
        for left, right in (('TỈNH HÒA BÌNH', 'TỈNH HOÀ BÌNH'), ('TỈNH ĐẮK NÔNG', 'TỈNH ĐĂK NÔNG'),
                            ('TỈNH BÀ RỊA - VŨNG TÀU', 'TỈNH BÀ RỊA-VŨNG TÀU')):
            with self.subTest(left=left):
                self.assertEqual(self.verify(base(left), amendment(right)), NUMBER)
        self.assertEqual(self.refused(base('TỈNH BẮC GIANG'), amendment('TỈNH BẮC NINH')), 'V1_IDENTITY_MISMATCH')

    def test_a_province_in_a_title_is_not_the_issuer(self):
        self.assertEqual(_header_issuer(document('QUYẾT ĐỊNH', 'Về việc giao đất của Ủy ban nhân dân tỉnh Nghệ An',
                                                 'Căn cứ Luật Đất đai;', 'ỦY BAN NHÂN DÂN TỈNH HÀ GIANG').tree['source_blocks']), '')

    def test_the_lookup_drops_candidates_of_other_provinces(self):
        def entry(name):
            return SimpleNamespace(number=NUMBER, issuing_body=name, date='27/08/2012', digest=name, version_note='',
                                   origin='CIVIL_CORPUS', summary=lambda: name)
        catalog = [entry('UBND tỉnh Trà Vinh'), entry('UBND Tỉnh Tây Ninh')]
        with patch('backend.app.document_processing.target_lookup.file_digest', return_value=''):
            target, = discover_targets(amendment(), catalog)['targets']
        self.assertEqual((target['candidates'], target['cited_issuer_status']), (['UBND tỉnh Trà Vinh'], 'RECOGNIZED'))


if __name__ == '__main__':
    unittest.main()

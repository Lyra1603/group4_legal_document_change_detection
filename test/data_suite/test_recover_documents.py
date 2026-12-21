"""Offline tests for the review-only staging area."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'data/legal-dataset-study'))
try:
    import recover_documents as recovery
finally:
    sys.path.pop(0)


class RecoveryTests(unittest.TestCase):
    def test_number_variants(self):
        self.assertTrue(recovery.equivalent('06/2020/QĐ-UBND','6/2020/QĐ-UBND'))
        self.assertTrue(recovery.equivalent('15/2002/TTLT/BTC-BTP','15/2002/TTLT-BTC-BTP'))
        for other in ['6/2021/QĐ-UBND','7/2020/QĐ-UBND','6/2020/QĐ-CTUBND',None]:
            self.assertFalse(recovery.equivalent('06/2020/QĐ-UBND',other))

    def test_attachment_evidence(self):
        for expected, text, html, link in [
            ('ATT01','A\nPHỤ LỤC I\nB','',False),
            ('ATT02','A','A\nPHỤ LỤC I\nB',False),
            ('ATT03','A','A',True),
            ('ATT04','Ban hành kèm theo Quyết định số 123','',False),
            ('ATT05','Ban hành kèm theo Quyết định này','',False),
            ('ATT06','Không phải nộp kèm theo đơn','',False),
        ]:
            self.assertEqual(recovery.attachment(text,html,link), expected)

    def test_stale_or_external_candidate(self):
        with TemporaryDirectory() as tmp, patch.object(recovery,'out',Path(tmp)):
            dest = Path(tmp)/'pdf'
            dest.mkdir()
            path = dest/'example.pdf'
            path.write_bytes(b'abc')
            row = dict(id='12', pdf_path=str(path), pdf_sha256=recovery.digest(b'abc'))
            self.assertEqual(recovery.verified_bytes(row,'pdf'), b'abc')
            path.write_bytes(b'xyz')
            with self.assertRaises(ValueError):
                recovery.verified_bytes(row,'pdf')
            row['pdf_path'] = str(dest.parent/'other.pdf')
            with self.assertRaises(ValueError):
                recovery.verified_bytes(row,'pdf')

    def test_missing_and_empty_are_different(self):
        with TemporaryDirectory() as tmp, patch.object(recovery, 'out', Path(tmp)):
            def check():
                return recovery.inspect_html('42', {}, {}, 'SEARCH_SOURCE')['comparison']
            self.assertEqual(check(), 'MISSING')
            html = Path(tmp)/'html'
            html.mkdir()
            (html/'42.html').write_bytes(b'<body><img src="example"></body>')
            self.assertEqual(check(), 'UNREADABLE')

    def test_mixed_references_stay_uncertain(self):
        text = 'Ban hành kèm theo Quyết định này. Thay thế bản kèm theo Quyết định số 01.'
        self.assertEqual(recovery.attachment(text, text, False), 'ATT05')

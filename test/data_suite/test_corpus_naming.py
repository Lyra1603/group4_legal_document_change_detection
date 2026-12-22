"""Corpus names must round-trip without changing the legal number or ID."""
import unittest

from backend.app.corpus.naming import dataset_docx_filename, parse_dataset_id
from backend.app.document_processing.document_number import dataset_docx_filename as legacy_name


class CorpusNamingTests(unittest.TestCase):
    def test_roundtrip(self):
        uuid = "09c57720-4f75-11f1-a121-7b1f26b7eca0"
        for number, identity in [
            ("01/2021/NQ-HĐTP", "00123"),
            ("05/2011/QĐ-UBND", uuid),
            ("Không số", "999"),
            (None, uuid),
            ("01/2021/NQ-HĐTP", "hhtquyetdinh_657"),
            (None, "hhtquyetdinh_678"),
            ("01/2021/TTLT-" + "BTC-" * 25 + "BTP", uuid),
        ]:
            with self.subTest(number=number, identity=identity):
                name = dataset_docx_filename(number, identity)
                self.assertIs(legacy_name, dataset_docx_filename)
                self.assertEqual(parse_dataset_id(name), identity)
                if number and len(number) > 100:
                    self.assertEqual(len(name), 100)
                    self.assertTrue(name.endswith("~-" + uuid + ".docx"))

    def test_known_text_id_with_hyphens(self):
        identity = "old-record-657"
        name = dataset_docx_filename("01/2021/NQ-HĐTP", identity)
        self.assertEqual(parse_dataset_id(name, {"657", identity}), identity)

    def test_registered_suffix(self):
        self.assertEqual(parse_dataset_id("a-old-23.docx", {"23", "old-23"}), "old-23")
        self.assertIsNone(parse_dataset_id("a-123.docx", {"23"}))
        self.assertIsNone(parse_dataset_id("a-23.pdf"))
        self.assertIsNone(parse_dataset_id("no-id.docx"))

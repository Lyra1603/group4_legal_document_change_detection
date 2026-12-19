import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from backend.app.document_processing.parser import legal_structure_parser as parser


FIXTURE = Path(__file__).resolve().parents[2] / 'data/raw/case_02/08_2020_TT-NHNN.docx'


class DocxResourceLimits(unittest.TestCase):
    def test_real_fixture_with_default_limits(self):
        parsed = parser.parse_docx(FIXTURE)
        self.assertTrue(parsed['source_blocks'])
        self.assertTrue(parsed['articles'])

    def test_ordinary_fixture_over_reduced_package_limits(self):
        cases = [
            ('MAX_DOCX_ENTRIES', 'quá nhiều mục'),
            ('MAX_DOCX_ENTRY_BYTES', 'kích thước giải nén'),
            ('MAX_DOCX_TOTAL_EXPANDED_BYTES', 'kích thước giải nén'),
            ('MAX_DOCX_DOCUMENT_XML_BYTES', 'word/document.xml vượt giới hạn'),
        ]
        for name, detail in cases:
            with self.subTest(name=name), patch.object(parser, name, 1):
                with patch.object(parser.ET, 'fromstring') as xml_parse:
                    with self.assertRaisesRegex(parser.DOCXResourceLimitError, detail):
                        parser.parse_docx(FIXTURE)
                    xml_parse.assert_not_called()

    def test_missing_document_xml_has_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'metadata-only.docx'
            with zipfile.ZipFile(source, 'w') as archive:
                archive.writestr('docProps/core.xml', '<metadata/>')
            with self.assertRaisesRegex(ValueError, 'không có mục word/document.xml'):
                parser.parse_docx(source)

    def test_stream_is_read_with_explicit_bound(self):
        document = zipfile.ZipInfo('word/document.xml')
        xml = b'<body/>'
        document.file_size = len(xml)
        stream = Mock(wraps=io.BytesIO(xml))
        archive = MagicMock()
        archive.infolist.return_value = [document]
        archive.open.return_value.__enter__.return_value = stream
        with patch.object(parser, 'MAX_DOCX_DOCUMENT_XML_BYTES', len(xml)):
            self.assertEqual(parser._bounded_document_xml(archive), xml)
        stream.read.assert_called_once_with(len(xml) + 1)


if __name__ == '__main__':
    unittest.main()

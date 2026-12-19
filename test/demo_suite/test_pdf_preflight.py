from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

from backend.app.document_processing.pdf_to_docx import PdfInputError, convert_uploaded_pdf, preflight_pdf
from backend.app.pipeline import DocumentInput, PipelineInputError, parse_documents

try:
    import pymupdf
except ImportError:
    pymupdf = None


class PdfPreflightTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'input.pdf'

    def save_pdf(self, mode):
        if pymupdf is None:
            self.skipTest('optional PyMuPDF not installed')
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            if mode == 'scan':
                page.insert_image(page.rect, stream=b'P6\n1 1\n255\n\x80\x80\x80')
                page.insert_text((40, 700), '1')
            else:
                page.insert_text((40, 60), 'Extractable text for the review.')
            options = dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw='test-only') if mode == 'encrypted' else {}
            pdf.save(self.path, **options)

    def assert_code(self, code):
        with self.assertRaises(PdfInputError) as error:
            preflight_pdf(self.path)
        self.assertEqual(error.exception.code, code)

    def test_text_pdf_passes_preflight_and_page_budget_precedes_extraction(self):
        self.save_pdf('text')
        preflight_pdf(self.path)
        with patch('backend.app.document_processing.pdf_to_docx.MAX_PDF_PAGES', 0):
            self.assert_code('PDF_TOO_MANY_PAGES')

    def test_scan_with_numeric_footer_reaches_pipeline_as_actionable_input_error(self):
        self.save_pdf('scan')
        with self.assertRaises(PipelineInputError) as error:
            parse_documents([DocumentInput('s', 'AMENDMENT', self.path.name, self.path)],
                            self.path.parent, monotonic() + 10)
        self.assertEqual((error.exception.code, error.exception.document_id), ('PDF_SCAN_UNSUPPORTED', 's'))
        self.assertIn('DOCX', str(error.exception))

    def test_text_pdf_with_blank_page(self):
        self.save_pdf('text')
        with pymupdf.open(self.path) as pdf:
            pdf.new_page()
            pdf.saveIncr()
        preflight_pdf(self.path)

    def test_scan_with_alphabetic_footer(self):
        if pymupdf is None:
            self.skipTest('optional PyMuPDF not installed')
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_image(page.rect, stream=b'P6\n1 1\n255\n\x80\x80\x80')
            page.insert_text((40, page.rect.height - 30), 'Page 1')
            pdf.save(self.path)
        self.assert_code('PDF_SCAN_UNSUPPORTED')

    def test_encrypted_pdf(self):
        self.save_pdf('encrypted')
        self.assert_code('PDF_ENCRYPTED')

    def test_bad_pdf_and_size_budget(self):
        self.save_pdf('text')
        self.path.write_bytes(b'not a PDF')
        self.assert_code('PDF_UNSUPPORTED')
        with patch('backend.app.document_processing.pdf_to_docx.MAX_PDF_BYTES', 1):
            self.assert_code('PDF_TOO_LARGE')

    def test_missing_optional_converter_has_actionable_message(self):
        self.save_pdf('text')
        with patch.dict(sys.modules, {'pdf2docx': None}):
            with self.assertRaises(PdfInputError) as error:
                convert_uploaded_pdf(self.path, self.path.with_suffix('.docx'), kind='other')
        self.assertEqual(error.exception.code, 'PDF_DEPENDENCY_UNAVAILABLE')
        self.assertIn('DOCX', str(error.exception))

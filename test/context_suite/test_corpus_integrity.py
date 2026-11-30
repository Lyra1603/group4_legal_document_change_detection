"""Regression tests for current and legacy corpus catalogue schemas."""
from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch

from test.ci.corpus_integrity import check_baseline, read_rows


class CorpusIntegrityCatalogueTests(unittest.TestCase):
    def test_legacy_baseline_without_download_status_skips_only_success_comparison(self):
        baseline = b'id,title\n1,Legacy document\n'
        deleted_paths = b''
        with patch('test.ci.corpus_integrity.subprocess.check_output',
                   side_effect=[baseline, deleted_paths]):
            captured = StringIO()
            with redirect_stdout(captured):
                removed = check_baseline('legacy-base', {})

        self.assertEqual(removed, 0)
        self.assertIn('predates download_status', captured.getvalue())

    def test_modern_baseline_still_detects_dropped_successful_documents(self):
        baseline = b'id,download_status\n1,success\n2,failed\n'
        with patch('test.ci.corpus_integrity.subprocess.check_output',
                   side_effect=[baseline, b'']):
            with self.assertRaisesRegex(ValueError, 'previously successful'):
                check_baseline('modern-base', {})

    def test_current_catalogue_requires_download_status(self):
        with self.assertRaisesRegex(ValueError, 'missing required column: download_status'):
            read_rows('id,download_path\n1,data/example.docx\n', require_download_status=True)

        columns, rows = read_rows('id,download_status\n1,success\n',
                                  require_download_status=True)
        self.assertIn('download_status', columns)
        self.assertEqual(rows[0]['download_status'], 'success')

"""Offline download-to-DOCX and retry regression tests."""
import csv
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

root=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('download_docx',root/'data/legal-dataset-study/open_document.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
HTML='<html><body><p>Điều 1. Nội dung tiếng Việt.</p></body></html>'

class DownloadDocxTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name)
        self.csv=self.folder/'candidates.csv'
        with self.csv.open('w',encoding='utf-8',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=['id','so_ky_hieu','title'])
            writer.writeheader()
            writer.writerow({'id':'1','so_ky_hieu':'100/2006/NĐ-CP','title':'Nghị định'})
        self.output=self.folder/'result'

    def run_case(self,html=HTML,**options):
        return module.download_documents(['1'],candidates_path=self.csv,output_dir=self.output,
            manifest_path=None,convert_docx=True,
            stream_factory=lambda:iter([{'id':'1','content_html':html}]),**options)

    def test_convert_and_retry_without_fetch(self):
        report=self.run_case()
        self.assertFalse(report['has_errors'],report)
        result=report['results'][0]
        self.assertEqual(result['status'],'converted')
        target=Path(result['path'])
        self.assertEqual(target.name,'100_2006_NĐ-CP-1.docx')
        self.assertFalse(list(self.output.glob('*.report.json')))
        self.assertEqual([p.suffix for p in self.output.iterdir()], ['.docx'])
        before=target.read_bytes()
        def no_network():
            raise AssertionError('Retry must use existing HTML')
        repeated=module.download_documents(['1'],candidates_path=self.csv,output_dir=self.output,
            manifest_path=None,convert_docx=True,stream_factory=no_network)
        self.assertEqual(repeated['results'][0]['status'],'skipped_unverified')
        self.assertEqual(target.read_bytes(),before)

    def test_missing_metadata_uses_html_and_saves_resolution_without_changing_source(self):
        with self.csv.open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=['id','so_ky_hieu','title'])
            writer.writeheader()
            writer.writerow({'id':'1', 'so_ky_hieu':'Không số', 'title':'Văn bản'})
        report = self.run_case('<p>Số: 01/2003/QĐ-BKHCN</p><p>Điều 1. Nội dung</p>')
        self.assertEqual(report['counts'], {'converted':1})
        self.assertEqual(Path(report['results'][0]['path']).name, '01_2003_QĐ-BKHCN-1.docx')
        with self.csv.open(encoding='utf-8-sig') as handle:
            row = next(csv.DictReader(handle))
        self.assertEqual(row['so_ky_hieu'], 'Không số')
        self.assertEqual(row['resolved_document_number'], '01/2003/QĐ-BKHCN')
        self.assertEqual(json.loads(row['document_number_evidence'])[0]['status'], 'missing')
        self.assertEqual(len(row['docx_sha256']), 64)
        retry = self.run_case()
        self.assertEqual(retry['counts'], {'skipped_unverified':1})

    def test_conflicting_number_preserves_html_and_reports_error(self):
        report=self.run_case('<html><body><p>Số: 99/2026/TT-BTP</p></body></html>')
        self.assertTrue(report['has_errors'])
        self.assertEqual(report['results'][0]['status'],'conversion_error')
        self.assertFalse((self.output/'vbpl-1.html').exists())
        self.assertFalse(list(self.output.glob('*.docx')))

    def test_dry_run_creates_no_files(self):
        report=self.run_case(dry_run=True)
        self.assertEqual(report['results'][0]['status'],'would_download_and_convert')
        self.assertEqual(Path(report['results'][0]['path']).name,'100_2006_NĐ-CP-1.docx')
        self.assertFalse(self.output.exists())

    def test_corrupt_docx_is_not_overwritten(self):
        report=self.run_case()
        target=Path(report['results'][0]['path'])
        target.write_bytes(b'corrupt')
        repeated=self.run_case()
        self.assertEqual(repeated['results'][0]['status'],'existing_invalid')
        self.assertEqual(target.read_bytes(),b'corrupt')


    def test_legacy_document_number(self):
        from backend.app.document_processing.document_number import normalize_document_number
        self.assertEqual(normalize_document_number('68-HĐBT'), '68-HĐBT')


    def test_same_number_different_ids_create_distinct_docx(self):
        with self.csv.open('a',encoding='utf-8',newline='') as stream:
            csv.writer(stream).writerow(['2','100/2006/NĐ-CP','Other document'])
        report=module.download_documents(['1','2'],candidates_path=self.csv,output_dir=self.output,
            manifest_path=None,convert_docx=True,
            stream_factory=lambda:iter([{'id':identity,'content_html':HTML} for identity in ('1','2')]))
        self.assertEqual(report['counts'],{'converted':2})
        self.assertEqual({p.name for p in self.output.glob('*.docx')},
                         {'100_2006_NĐ-CP-1.docx','100_2006_NĐ-CP-2.docx'})

"""Source screening and rejection must leave no DOCX behind."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
STUDY=ROOT/'data/legal-dataset-study'
sys.path.insert(0,str(STUDY))
from source_quality import assess_source
spec=importlib.util.spec_from_file_location('source_quality_downloader',STUDY/'open_document.py')
downloader=importlib.util.module_from_spec(spec)
spec.loader.exec_module(downloader)

class SourceQualityTests(unittest.TestCase):
    def test_title_only_record_is_rejected(self):
        row={'id':'113111','title':'Thông tư số 08/2016/TT-BVHTTDL Quy định các biểu mẫu trong hoạt động đăng ký quyền tác giả, quyền liên quan'}
        result=assess_source('<p>Quy định các biểu mẫu trong hoạt động đăng ký quyền tác giả, quyền liên quan</p>',row)
        self.assertEqual(result['decision'],'REJECT')
        self.assertEqual(result['rule'],'TITLE_OR_SUMMARY_ONLY')
        self.assertEqual(len(result['html_sha256']),64)

    def test_short_operative_document_is_not_rejected(self):
        result=assess_source('<p>Điều 1. Bãi bỏ quy định cũ.</p>',{'id':'1','title':'Quyết định bãi bỏ quy định cũ'})
        self.assertNotEqual(result['decision'],'REJECT')

    def test_image_only_has_no_readable_body(self):
        result=assess_source('<body><img src="scan.png"></body>',{'id':'1'})
        self.assertEqual(result['rule'],'NO_READABLE_BODY')

    def test_rejected_source_produces_no_docx(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            with self.assertRaises(downloader.SourceQualityError):
                downloader._save_docx('<p>Quy định các biểu mẫu đăng ký quyền tác giả</p>',{'id':'1','so_ky_hieu':'08/2016/TT-BVHTTDL','title':'Quy định các biểu mẫu đăng ký quyền tác giả'},root)
            self.assertEqual(list(root.glob('*.docx')),[])

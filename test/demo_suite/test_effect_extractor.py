"""Effect extraction reads S's own execution clauses, never quoted amendments."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from backend.app.pipeline import DocumentInput,parse_documents
from backend.app.document_processing.effect_extractor import extract_effect_info
from backend.app.schemas.report_validation import validate_sources
from test.demo_suite.test_web_demo import docx

class EffectExtractorTests(unittest.TestCase):
    def extract(self,*paragraphs):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'s.docx';path.write_bytes(docx(*paragraphs))
            parsed,=parse_documents([DocumentInput('s','AMENDMENT','s.docx',path)],Path(tmp),monotonic()+30)
            effects=extract_effect_info(parsed)
            validate_sources(effects,{'s':{'blocks':parsed.tree['source_blocks']}})
            return effects

    def test_transition_stops_before_next_clause(self):
        effects=self.extract('Điều 2. Điều khoản thi hành',
            '1. Thông tư này có hiệu lực từ ngày 15 tháng 4 năm 2014.',
            '2. Điều khoản chuyển tiếp','a) Hồ sơ đã nộp được tiếp tục xử lý.','b) Giữ điều kiện áp dụng.',
            '3. Trách nhiệm thi hành','Cơ quan chịu trách nhiệm.')
        self.assertEqual(len(effects),2)
        self.assertIn('15 tháng 4 năm 2014',effects[0]['text'])
        self.assertIn('b) Giữ điều kiện áp dụng.',effects[1]['text'])
        self.assertNotIn('Trách nhiệm',effects[1]['text'])
        self.assertTrue(all(e['needs_review'] and 'chưa xác minh' in e['review_reason'] for e in effects))

    def test_quoted_target_effect_is_not_s_effect(self):
        effects=self.extract('Điều 1. Sửa đổi một số điều của Văn bản mẫu A',
            'Sửa đổi Điều 3 như sau:','“Điều 3. Điều khoản thi hành',
            '1. Nghị định này có hiệu lực từ ngày 01 tháng 01 năm 2000.”',
            'Điều 2. Hiệu lực thi hành','1. Thông tư này có hiệu lực từ ngày 15 tháng 4 năm 2014.')
        self.assertEqual(len(effects),1)
        self.assertNotIn('2000',effects[0]['text'])

    def test_dates_in_preamble_or_ordinary_provision_are_not_effects(self):
        self.assertEqual(self.extract('Căn cứ Nghị định có hiệu lực ngày 01/01/2000.',
            'Điều 1. Thủ tục','1. Hồ sơ nộp từ ngày 01 tháng 01 năm 2020.'),[])

    def test_real_case10_exact_source_boundary(self):
        from docx import Document
        root=Path(__file__).resolve().parents[2];path=root/'data/raw/case_10/08_2014_TT-BTP.docx'
        with TemporaryDirectory() as tmp:
            parsed,=parse_documents([DocumentInput('s','AMENDMENT',path.name,path)],Path(tmp),monotonic()+30)
            effects=extract_effect_info(parsed)
            validate_sources(effects,{'s':{'blocks':parsed.tree['source_blocks']}})
        paragraphs=Document(str(path)).paragraphs
        self.assertEqual([e['text'] for e in effects],[paragraphs[242].text,'\n'.join(p.text for p in paragraphs[244:247])])
        self.assertTrue(all('từng thao tác chưa xác minh' in e['applies_to'] for e in effects))

if __name__=='__main__':unittest.main()

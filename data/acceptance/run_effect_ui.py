"""Local Edge smoke for effect information on real case10; no live providers."""
import sys,json,hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright,expect
from backend.app.document_processing.target_lookup import Candidate
from test.ci.web_smoke import web_server

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    base=ROOT/'data/raw/case_10/05_2011_TT-BTP.docx';s=ROOT/'data/raw/case_10/08_2014_TT-BTP.docx'
    candidate=Candidate('05/2011/TT-BTP',base,hashlib.sha256(base.read_bytes()).hexdigest(),'','','acceptance-local','Historical V1 unverified')
    out=ROOT/'data/acceptance/evidence';errors=[];blocked=[]
    with TemporaryDirectory(prefix='pocs_effect_ui_') as tmp,patch('backend.shared_demo.load_catalog',return_value=[candidate]):
        with web_server(Path(tmp)/'no-graph.json',Path(tmp)/'runtime') as url,sync_playwright() as p:
            browser=p.chromium.launch(channel='msedge',headless=True)
            try:
                page=browser.new_page(viewport={'width':1280,'height':900})
                def route(request):
                    if request.request.url.startswith(url):request.continue_()
                    else:blocked.append(request.request.url);request.abort()
                page.route('**/*',route)
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(url);page.get_by_role('button',name='Tôi có sẵn V1',exact=True).click()
                page.locator('#v1-file').set_input_files(str(base));page.locator('#s-file').set_input_files(str(s))
                with page.expect_response(lambda r:r.url.endswith('/api/compare'),timeout=120000) as response:
                    page.locator('#submit-button').click()
                body=response.value.json();assert body['status']=='PARTIAL'
                summary=page.get_by_text('Hiệu lực và chuyển tiếp trích từ S · cần kiểm tra',exact=True).first
                summary.click();details=summary.locator('..')
                expect(details).to_contain_text('15 tháng 4 năm 2014')
                expect(details).to_contain_text('a) Các Trung tâm đăng ký')
                expect(details).to_contain_text('b) Trong trường hợp chưa được cấp mã số')
                expect(details).not_to_contain_text('4. Trách nhiệm thi hành')
                expect(details).to_contain_text('chưa xác nhận phiên bản lịch sử')
                details.screenshot(path=str(out/'effect-ui.png'))
                assert not errors,errors
                (out/'effect-ui.json').write_text(json.dumps({'status':'PASS','scope':'Case10 effect display only; not AC-07','browser':'installed Edge headless','page_errors':errors,'external_requests_blocked':blocked,'s_sha256':hashlib.sha256(s.read_bytes()).hexdigest(),'v1_sha256':candidate.digest,'application_file_sha256':json.loads((out/'run.json').read_text(encoding='utf-8'))['application_file_sha256'],'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'screenshot_sha256':hashlib.sha256((out/'effect-ui.png').read_bytes()).hexdigest()},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                print('PASS Edge: effect date, transition evidence, scope warning, next-clause boundary.')
            finally:browser.close()

if __name__=='__main__':main()

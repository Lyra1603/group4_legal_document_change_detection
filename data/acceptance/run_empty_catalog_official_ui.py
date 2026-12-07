"""Exercise AC-07 with genuinely empty inventory and official-derived V1 with independently readable identity."""
import sys,json,hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from playwright.sync_api import sync_playwright,expect
from test.ci.web_smoke import web_server
from backend.shared_demo import _inspect_upload as real_inspect

def main():
 sys.stdout.reconfigure(encoding='utf-8')
 base=ROOT/'data/acceptance/official-sources/05_2011_TT-BTP-official-derived.docx';s=ROOT/'data/raw/case_10/08_2014_TT-BTP.docx'
 out=ROOT/'data/acceptance/evidence';errors=[];blocked=[];compares=[];received_s=[];reports=[]
 def inspect(upload,document_id,role,callback):
  if role=='AMENDMENT':
   pos=upload.file.tell();received_s.append(hashlib.sha256(upload.file.read()).hexdigest());upload.file.seek(pos)
  return real_inspect(upload,document_id,role,callback)
 with TemporaryDirectory(prefix='pocs_empty_ui_') as tmp,patch('backend.shared_demo.load_catalog',return_value=[]),patch('backend.shared_demo._inspect_upload',side_effect=inspect):
  with web_server(Path(tmp)/'no-graph.json',Path(tmp)/'runtime') as url,sync_playwright() as p:
   browser=p.chromium.launch(channel='msedge',headless=True)
   try:
    page=browser.new_page(viewport={'width':1280,'height':900})
    def route(request):
     if request.request.url.startswith(url):request.continue_()
     else:blocked.append(request.request.url);request.abort()
    page.route('**/*',route)
    # Reproduce the legacy lookup/verify/compare flow documented in this evidence.
    def legacy_config(request):
     response=request.fetch()
     request.fulfill(response=response,json={**response.json(),'s_analysis_enabled':False})
    page.route('**/api/demo/config',legacy_config)
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda r:compares.append(r.url) if r.url.endswith('/api/compare') else None)
    page.on('response',lambda r:reports.append({'http':r.status,'body':r.json()}) if r.url.endswith('/api/compare') else None)
    page.goto(url);page.locator('#s-file').set_input_files(str(s))
    with page.expect_response(lambda r:r.url.endswith('/api/demo/targets')) as response:page.locator('#submit-button').click()
    lookup=response.value.json();assert {t['document_number'] for t in lookup['targets']}=={'05/2011/TT-BTP','22/2010/TT-BTP'}
    assert all(t['status']=='NEEDS_V1' and t['candidates']==[] for t in lookup['targets'])
    with page.expect_response(lambda r:r.url.endswith('/api/demo/targets/verify-v1')) as response:
     page.get_by_label('Bổ sung V1 cho 05/2011/TT-BTP',exact=True).set_input_files(str(base))
    verification=response.value;assert verification.status==200
    expect(page.locator('#target-lookup')).to_contain_text('Đã có báo cáo',timeout=120000)
    expect(page.locator('#results')).to_be_visible()
    expect(page.locator('#target-lookup h4')).to_have_count(2)
    expect(page.locator('#s-list')).to_contain_text(s.name)
    expect(page.get_by_label('Bổ sung V1 cho 22/2010/TT-BTP',exact=True)).to_be_enabled()
    assert len(compares)==1 and not errors
    assert len(reports)==1 and reports[0]['http']==200 and reports[0]['body']['status']=='PARTIAL'
    assert any(r['text_diff'] is not None for r in reports[0]['body']['results'])
    card=page.locator('#target-lookup .result-card').first
    card.screenshot(path=str(out/'empty-catalog-official-ui.png'))
    with page.expect_response(lambda r:r.url.endswith('/api/demo/targets')) as retry:
     page.locator('#submit-button').click()
    assert len(received_s)==2 and all(d==hashlib.sha256(s.read_bytes()).hexdigest() for d in received_s)
    assert {t['document_number'] for t in retry.value.json()['targets']}=={'05/2011/TT-BTP','22/2010/TT-BTP'}
    evidence={'case':'AC-07','overall':'PASS_WITH_OFFICIAL_DERIVED_V1','ui_checks':'PASS: empty inventory; upload verified from actual header; comparison displayed; both targets and original S retained; second upload enabled',
     'lookup':lookup,'verification_http':verification.status,'verification':verification.json(),
     'comparison_reports':reports,'received_s_sha256':received_s,'compare_requests':compares,'page_errors':errors,'external_requests_blocked':blocked,
     'sources':{str(x.relative_to(ROOT)):hashlib.sha256(x.read_bytes()).hexdigest() for x in [s,base]},
     'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
     'application_files':json.loads((out/'run.json').read_text(encoding='utf-8'))['application_file_sha256']}
    (out/'empty-catalog-official-ui.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('AC-07 PASS with official-derived V1: empty catalog, verified upload, comparison shown, S and both targets retained.')
   finally:browser.close()

if __name__=='__main__':main()

"""Browser contract test for pinned integration; no Docker, credentials or LLM.

The explicit retrieval double validates UI/service wiring, not retrieval quality.
"""
from contextlib import contextmanager
import argparse
import asyncio
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event,Thread
from time import monotonic,sleep

import httpx
from docx import Document
from playwright.sync_api import expect,sync_playwright
import uvicorn
from backend.pinned_demo import prepare_sample,make_app
from backend.app.context.document_graph import prepare_pilot,CORPUS_DIR

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'runtime/lightrag/pinned-web-contract'

class RetrievalDouble:
 ready=True
 comparison_id='browser-contract'
 def __init__(self,registry):
  self.registry=registry;self.registry_sources=set(registry.chunks)
 def query(self,text):
  return dict(chunks=[dict(file_path=c.file_source,content=c.indexed_text) for c in self.registry.chunks.values()])

@contextmanager
def web(app):
 server=uvicorn.Server(uvicorn.Config(app,proxy_headers=False,log_level='warning'))
 with socket.socket() as listener:
  listener.bind(('127.0.0.1',0));listener.listen();port=listener.getsockname()[1]
  thread=Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True);thread.start()
  try:
   deadline=monotonic()+15
   while not server.started and monotonic()<deadline and thread.is_alive():sleep(.025)
   if not server.started:raise RuntimeError('CONTRACT_WEB_NOT_READY')
   yield f'http://127.0.0.1:{port}'
  finally:
   server.should_exit=True;thread.join(timeout=15)
   if thread.is_alive():raise RuntimeError('CONTRACT_WEB_STOP_TIMEOUT')


def hold_config(app, gate):
 async def wrapped(scope, receive, send):
  if scope['type']=='http' and scope['path']=='/api/demo/config':
   if not await asyncio.to_thread(gate.wait, 20):
    raise RuntimeError('CONTRACT_CONFIG_GATE_TIMEOUT')
  await app(scope, receive, send)
 return wrapped

def main():
 global OUT
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--channel',default=None)
 parser.add_argument('--semantic-mode',choices=['local','mock'],default='local')
 parser.add_argument('--output-dir',type=Path,default=OUT)
 args=parser.parse_args();OUT=args.output_dir
 OUT.mkdir(parents=True,exist_ok=True)
 outcomes=[]
 with TemporaryDirectory(prefix='pocs_pinned_browser_') as temporary,sync_playwright() as pw:
  folder=Path(temporary);prepared=prepare_sample(folder/'sample');sample=Path(prepared['sample_dir'])
  selection=json.loads(Path(prepared['selection_file']).read_text(encoding='utf-8'))
  _,registry=prepare_pilot(sample,selection,'browser-contract')
  browser=pw.chromium.launch(channel=args.channel,headless=True)
  try:
   for enabled in (True,False):
    app=make_app(sample,selection,folder/('enabled' if enabled else 'disabled'),RetrievalDouble(registry) if enabled else None, settings={'POCS_SEMANTIC_MODE':args.semantic_mode})
    config_ready=Event()
    with web(app if enabled else hold_config(app,config_ready)) as base:
     page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
     page.on('pageerror',lambda error:errors.append(str(error)))
     try:
      if not enabled:
       # Keep config pending to exercise the same first-upload boundary on every runner.
       try:
        with page.expect_request('**/api/demo/config'):
         page.goto(base,wait_until='commit')
        expect(page.locator('#s-file')).to_be_disabled()
        expect(page.locator('#v1-file')).to_be_disabled()
        expect(page.locator('#reference-files')).to_be_disabled()
        expect(page.locator('#sample-select')).to_be_disabled()
       finally:
        config_ready.set()
      else:
       page.goto(base)
      expect(page.locator('#s-file')).to_be_enabled()
      if enabled:
       page.get_by_role('tab',name='Tra cứu đồ thị',exact=True).click()
       graph=page.get_by_role('region',name='Đồ thị quan hệ văn bản pháp luật')
       graph.get_by_label('Tìm theo số hiệu hoặc tên văn bản').fill('99/2022/NĐ-CP')
       graph.get_by_role('button',name='Tìm văn bản',exact=True).click()
       graph.locator('.graph-results').get_by_role('button').filter(has_text='99/2022/NĐ-CP').first.click()
       graph.get_by_role('button',name='Xem bằng chứng quanh nút').click()
       panel=graph.locator('.graph-corpus-retrieval')
       panel.get_by_role('button',name='Truy xuất ngữ cảnh của văn bản',exact=True).click()
       panel.get_by_role('button',name='Mở bằng chứng 99/2022/NĐ-CP',exact=True).click()
       expect(panel.get_by_text('Các đoạn là ứng viên ngữ cảnh; chưa xác nhận trả lời đúng câu hỏi hoặc chứng minh tác động pháp lý.',exact=True)).to_be_visible()
       expect(panel.get_by_text('SHA-256',exact=False)).to_be_visible()
       page.get_by_role('tab',name='Rà soát văn bản',exact=True).click()
      source=next((sample/CORPUS_DIR).glob('*-56666.docx'))
      page.locator('#s-file').set_input_files(source)
      expect(page.locator('#s-list')).to_contain_text(source.name)
      page.get_by_role('button',name='Tìm văn bản gốc',exact=True).click()
      card=page.locator('#target-lookup .result-card').filter(has=page.get_by_role('heading',name='05/2011/TT-BTP',exact=True))
      candidate=card.locator('.report-issue').filter(has_text='05_2011_TT-BTP-26170.docx')
      expect(candidate).to_have_count(1,timeout=120000)
      if enabled:expect(candidate).to_have_attribute('data-index-snapshot-match','true')
      # Step 1 is resumable even before the first V1 has been compared.
      page.reload()
      expect(candidate).to_have_count(1,timeout=120000)
      expect(page.locator('[data-analysis-step="diff"]')).to_be_disabled()
      expect(page.locator('#s-list')).to_contain_text('Đã khôi phục báo cáo')
      page.locator('#s-file').set_input_files(source)
      expect(page.locator('#form-message')).to_contain_text('Đã nạp lại đúng S của phiên trước')
      expect(candidate).to_have_count(1)
      candidate.get_by_role('button',name='Kiểm tra văn bản',exact=True).click()
      preview=page.get_by_role('dialog')
      expect(preview.get_by_role('button',name='Dùng phiên bản này',exact=True)).to_be_enabled(timeout=120000)
      expect(preview.get_by_role('heading', name='05/2011/TT-BTP', exact=False)).to_be_visible()
      expect(preview.locator('.candidate-preview-content')).to_contain_text('Điều 24. Trách nhiệm thi hành')
      preview.get_by_role('button',name='Đóng xem văn bản').click()
      expect(preview).to_have_count(0)
      expect(page.locator('[data-analysis-step="diff"]')).to_be_disabled()
      def preview_unavailable(route):
       response=route.fetch()
       assert response.ok
       payload=response.json()
       payload.update(preview_available=False,blocks=[],warnings=[],message='Không đọc được nội dung xem trước.')
       route.fulfill(response=response,json=payload)
      preview_route='**/api/demo/targets/candidates/*/preview'
      page.route(preview_route,preview_unavailable)
      candidate.get_by_role('button',name='Kiểm tra văn bản',exact=True).click()
      expect(preview.get_by_text('Không đọc được nội dung xem trước.',exact=True)).to_be_visible()
      expect(preview.get_by_role('button',name='Dùng phiên bản này',exact=True)).to_be_enabled(timeout=120000)
      preview.get_by_role('button',name='Dùng phiên bản này',exact=True).click()
      page.unroute(preview_route,preview_unavailable)
      expect(page.get_by_role('heading',name='Báo cáo đối chiếu',exact=True)).to_be_visible(timeout=180000)
      if args.semantic_mode=='mock':
       coverage=page.get_by_role('region',name='Độ bao phủ phân tích LLM')
       expect(coverage).to_contain_text('Phân tích LLM (mô phỏng)')
       expect(coverage).to_contain_text('Phủ đủ vùng thay đổi:')
      # Reload the actual page, verify that the server restores the same report
      # and active step without another comparison POST or semantic invocation.
      # Session storage may only contain the opaque analysis reference and UI state.
      stored=page.evaluate("JSON.parse(sessionStorage.getItem('pocs.analysis.resume.v1'))")
      assert stored and set(stored) <= {'analysisId', 'step', 'targetIndex', 'scroll'}, stored and list(stored)
      assert stored.get('step') in {'documents','diff','conclusion'}
      assert stored.get('targetIndex') is None or type(stored['targetIndex']) is int
      assert isinstance(stored.get('scroll',0), (int, float))
      assert len(stored['analysisId']) == 32
      original_comparison=page.locator('#report-meta').inner_text()
      reload_posts=[]
      def track_post(request):
       if request.method=='POST' and ('/api/demo/analyses' in request.url or '/api/compare' in request.url):
        reload_posts.append(request.url)
      page.on('request',track_post)
      page.reload()
      expect(page.locator('[data-analysis-step="diff"]')).to_have_attribute('aria-current','step',timeout=120000)
      expect(page.locator('#report-meta')).to_have_text(original_comparison,use_inner_text=True)
      expect(page.locator('#diff-target-bar .target-chip.active')).to_contain_text('05/2011/TT-BTP')
      page.locator('[data-analysis-step="documents"]').click()
      page.reload()
      expect(page.locator('#target-lookup')).to_be_visible(timeout=120000)
      expect(page.locator('[data-analysis-step="documents"]')).to_have_attribute('aria-current','step')
      expect(card).to_contain_text('Đã có báo cáo')
      expect(page.locator('#s-list')).to_contain_text('Đã khôi phục báo cáo')
      expect(page.locator('#submit-button')).to_be_disabled()
      page.locator('#s-file').set_input_files(source)
      expect(page.locator('#form-message')).to_contain_text('Đã nạp lại đúng S của phiên trước')
      expect(card).to_contain_text('Đã có báo cáo')
      page.locator('[data-analysis-step="diff"]').click()
      expect(page.locator('#report-meta')).to_have_text(original_comparison,use_inner_text=True)
      assert not reload_posts,reload_posts
      page.remove_listener('request',track_post)
      page.locator('[data-analysis-step="documents"]').click()
      context=card.locator('details.target-context');context.locator('summary').first.click()
      if enabled:
       expect(context.get_by_text('Trạng thái truy xuất: PARTIAL',exact=True)).to_be_visible()
       detail=context.locator('details:has(> button)').first;detail.locator('summary').first.click()
       detail.get_by_role('button',name='Xác minh nguồn trong kho',exact=True).click()
       expect(detail.get_by_text('SHA-256',exact=False)).to_be_visible()
       # Only the isolated sample copy changes; reopening must remove stale success.
       original=source.read_bytes()
       try:
        source.write_bytes(original+b'contract-drift')
        detail.get_by_role('button',name='Xác minh nguồn trong kho',exact=True).click()
        expect(detail.get_by_text('CSV hoặc DOCX đã thay đổi so với snapshot.',exact=False)).to_be_visible()
        expect(detail.get_by_text('SHA-256',exact=False)).to_have_count(0)
       finally:source.write_bytes(original)
      else:
       expect(context.get_by_text('Chưa truy xuất được ngữ cảnh. Báo cáo trước–sau vẫn có thể xem.',exact=True)).to_be_visible()
      page.locator('[data-analysis-step="diff"]').click()
      b_panel=page.locator('#report-items .semantic-b-panel').first
      action=b_panel.get_by_role('button',name='Tìm văn bản liên quan',exact=True)
      expect(action).to_be_visible()
      with page.expect_request(lambda req: req.method=='POST' and req.url.endswith('/semantic-b')) as selected:
       action.click()
      assert selected.value.post_data_json['amendment_id']
      if enabled:
       expect(b_panel.get_by_text('Điểm xuất phát: 05/2011/TT-BTP',exact=False)).to_be_visible()
       citation=b_panel.locator('details').filter(has_text='21/2021/NĐ-CP')
       expect(citation).to_have_count(1)
       citation.locator('summary').click()
       citation.get_by_role('button',name='Kiểm tra lại nguồn B',exact=True).click()
       expect(citation.get_by_text('Nguồn B đã kiểm tra',exact=False)).to_be_visible()
       expect(b_panel.locator('details').filter(has_text='08/2014/TT-BTP')).to_have_count(0)
      else:
       expect(b_panel.get_by_text('Chưa có kho LightRAG ghim',exact=False)).to_be_visible()
      b_panel.screenshot(path=OUT/('enabled.png' if enabled else 'disabled.png'))
      page.locator('[data-analysis-step="conclusion"]').click()
      direct=page.locator('.direct-s-conclusion')
      expect(direct.get_by_role('heading',name='Kết luận chung về S')).to_be_visible()
      expect(direct.get_by_text('1/2 văn bản đích',exact=False)).to_be_visible()
      pending_target=page.locator('.recovery-checklist details').filter(has_text='22/2010/TT-BTP')
      pending_target.locator('summary').click()
      pending_target.get_by_role('button',name='Mở thẻ 22/2010/TT-BTP',exact=True).click()
      expect(page.locator('[data-analysis-step="documents"]')).to_have_attribute('aria-current','step')
      expect(page.locator('#target-lookup [data-target-id="22/2010/TT-BTP"] h4')).to_be_focused()
      expect(card).to_contain_text('Đã có báo cáo')
      page.locator('[data-analysis-step="conclusion"]').click()
      if args.semantic_mode=='mock':
       jump=direct.locator('.jump-diff-btn').first
       expect(jump).to_be_visible()
       jump.click()
       expect(page.locator('#report-items article.jump-highlight')).to_have_count(1)
       page.locator('[data-analysis-step="conclusion"]').click()
       decision=direct.locator('.claim-review-toggle').first
       expect(decision).to_have_attribute('data-review-state','PENDING')
       pending=[]
       review_route='**/api/demo/analyses/*/review-decisions'
       def hold_review(route):
        pending.append(route)
       page.route(review_route,hold_review)
       with page.expect_request(lambda request: request.method=='PATCH' and '/review-decisions' in request.url):
        decision.click()
       docx_button=page.get_by_role('button',name='Tải báo cáo cấp S (DOCX)',exact=True)
       json_button=page.get_by_role('button',name='Tải báo cáo cấp S (JSON)',exact=True)
       expect(docx_button).to_be_disabled()
       expect(json_button).to_be_disabled()
       expect(decision).to_be_disabled()
       assert len(pending)==1
       pending[0].continue_()
       page.unroute(review_route,hold_review)
       expect(decision).to_have_attribute('data-review-state','AGREE')
       expect(docx_button).to_be_enabled()
       expect(json_button).to_be_enabled()
       decision.click()
       expect(decision).to_have_attribute('data-review-state','REJECT')
       decision.click()
       expect(decision).to_have_attribute('data-review-state','PENDING')
       decision.click()
       expect(decision).to_have_attribute('data-review-state','AGREE')
       page.reload()
       expect(page.locator('[data-analysis-step="conclusion"]')).to_have_attribute('aria-current','step',timeout=120000)
       expect(decision).to_have_attribute('data-review-state','AGREE')
       with page.expect_download() as docx_download:
        page.get_by_role('button',name='Tải báo cáo cấp S (DOCX)',exact=True).click()
       exported=Document(docx_download.value.path())
       assert len(exported.tables)==2
       assert any('Đồng ý' in cell.text for table in exported.tables for row in table.rows for cell in row.cells)
       assert all(any('Ý kiến người dùng' in cell.text for row in table.rows for cell in row.cells) for table in exported.tables)
      with page.expect_download() as download:
       page.get_by_role('button',name='Tải báo cáo cấp S (JSON)',exact=True).click()
      report=json.loads(download.value.path().read_text(encoding='utf-8'))
      assert report['direct_conclusion']['statistics']['targets_with_diff']==1
      target=next(t for t in report['targets'] if t['document_number']=='05/2011/TT-BTP')
      assert any(r['text_diff'] is not None for r in target['report']['results'])
      assert bool(target['retrieval']['retrieval_attempted'])==enabled
      if args.semantic_mode=='mock':
       assert any(row['semantic_diff'] and 'coverage' in row['semantic_diff'] for row in target['report']['results'])
       assert any(w['code'].startswith('LLM_') for w in target['report']['warnings'])
      if enabled:
       assert target['retrieval']['relevance_status']=='NOT_ASSESSED'
       search=target['semantic_b_search']
       assert search['state']=='CANDIDATES' and search['legal_impact_confirmed'] is False
       assert all(row['source_verified'] and row['number']!='05/2011/TT-BTP' for row in search['candidates'])
      else:
       assert target['semantic_b_search']['issue']=='SEMANTIC_B_INDEX_REQUIRED'
      assert not errors,errors
      # A stale ID must not leave the old report visible or keep retrying an expired session.
      # The init script runs after pagehide has saved the prior active ID.
      page.add_init_script("sessionStorage.setItem('pocs.analysis.resume.v1', JSON.stringify({analysisId:'00000000000000000000000000000000',step:'diff'}))")
      page.reload()
      expect(page.locator('#form-message')).to_contain_text('Phiên phân tích trước đã hết hạn',timeout=120000)
      expect(page.locator('#target-lookup')).to_be_hidden()
      expect(page.locator('[data-analysis-step="diff"]')).to_be_disabled()
      assert page.evaluate("sessionStorage.getItem('pocs.analysis.resume.v1')") is None
      page.get_by_text('Mở phiên đã lưu trên máy chủ', exact=True).click()
      saved=page.locator('[data-saved-analysis-id="' + report['analysis_id'] + '"]')
      saved.get_by_role('button',name='Mở phiên',exact=True).click()
      expect(page.locator('#form-message')).to_contain_text('Đã khôi phục kết quả phiên trước',timeout=120000)
      assert page.evaluate("JSON.parse(sessionStorage.getItem('pocs.analysis.resume.v1')).analysisId") == report['analysis_id']
      outcomes.append(dict(retrieval_enabled=enabled,text_diff=True,reload_resume=True,browser_errors=errors))
     except Exception:
      page.screenshot(path=OUT/'failure.png',full_page=True)
      raise
     finally:page.close()
  finally:browser.close()
 (OUT/'summary.json').write_text(json.dumps(dict(status='PASSED',kind='EXPLICIT_RETRIEVAL_DOUBLE_NOT_PROVIDER_TEST',cases=outcomes),ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(outcomes,ensure_ascii=False))

if __name__=='__main__':main()

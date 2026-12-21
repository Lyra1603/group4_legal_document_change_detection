"""Open the demo in headless Chromium and exercise the user workflow."""
import argparse
from contextlib import contextmanager
import json
import re
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
import uvicorn

from backend.shared_demo import create_app
from backend.app.change_analysis.semantic_provider import SemanticModel
from test.context_suite.test_llm_semantic import (
    FEE_AFTER, FEE_BEFORE, FEE_REVIEW, LIVE, NUMBERS, answer, fee_review_answer,
)
from test.demo_suite.test_web_demo import docx

REQUEST_TIMEOUT_MS = 120000


def web_server(graph, runtime, *, semantic_cases=None, port=0, service=None, knowledge_results=None,
               snapshot_root=None):
    app = create_app(settings={}, runtime=runtime, document_graph_path=graph,
                     semantic_graph_cases=semantic_cases, service=service, knowledge_results=knowledge_results,
                     snapshot_root=snapshot_root)
    return serve_app(app, port)


@contextmanager
def serve_app(app, port=0):
    server = uvicorn.Server(uvicorn.Config(app, proxy_headers=False, log_level='warning'))
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', port))
        listener.listen()
        port = listener.getsockname()[1]
        thread = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.025)
            if not server.started:
                raise RuntimeError('Demo did not start')
            yield f'http://127.0.0.1:{port}/'
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def dot_number(value):
    return f'{value:,}'.replace(',', '.')


def check_fee_conclusion(page):
    number = NUMBERS[0]
    v1 = docx(f'Số: {number}', 'Điều 2. Quy định thử nghiệm', FEE_BEFORE)
    amendment = docx(f'Điều 1. Sửa đổi một số điều của Nghị định số {number}',
                     'Sửa đổi khoản 1 Điều 2 như sau:', f'“{FEE_AFTER}”')

    def upload(name, content):
        return dict(name=name, mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    buffer=content)

    assessed_answer = answer(
        'RIGHTS_DUTIES_ACTIONS', FEE_BEFORE, FEE_AFTER,
        explanation='Bản mới bổ sung bên được ủy quyền vào nhóm phải nộp phí.',
        affected_party='bên được ủy quyền', impact_rule='SUBSTANTIAL_CHANGE',
        impact_reason='Bản cũ nêu khách hàng thường xuyên. Bản mới thêm bên được ủy quyền.')
    with TemporaryDirectory() as runtime, patch('backend.shared_demo.load_catalog', return_value=[]), patch.object(
            SemanticModel, 'request', side_effect=[fee_review_answer(), assessed_answer]):
        # Each fixture response is for a separate comparison. Recovery has its own tests.
        settings = {**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '0'}
        with serve_app(create_app(settings=settings, runtime=Path(runtime))) as base:
            for assessed in (False, True):
                page.goto(base)
                page.get_by_role('button', name='Tôi có sẵn văn bản gốc (V1)', exact=True).click()
                page.locator('#s-file').set_input_files(upload('s.docx', amendment))
                expect(page.get_by_role('button', name='Tìm văn bản gốc', exact=True)).to_be_enabled()
                page.locator('#v1-file').set_input_files(upload('v1.docx', v1))
                page.get_by_role('button', name='Bắt đầu đối chiếu', exact=True).click()
                card = page.locator('#report-items article.result-card')
                conclusion = card.locator('.item-conclusion')
                expect(conclusion.get_by_role('heading', name='Kết luận và mức tác động')).to_be_visible()
                expect(card.locator('.diff-grid .text-content')).to_have_text([FEE_BEFORE, FEE_AFTER])
                expect(conclusion).not_to_contain_text(FEE_BEFORE)
                expect(conclusion).not_to_contain_text(FEE_AFTER)
                if assessed:
                    expect(conclusion).to_contain_text('1/1 vùng thay đổi')
                    expect(conclusion).to_contain_text('Ai chịu tác động · bên được ủy quyền')
                    expect(conclusion).to_contain_text('Mức tác động LLM đề xuất · Cao')
                    expect(conclusion.locator('.score-entry')).to_contain_text('Mức tác động · Chưa xác định')
                else:
                    expect(conclusion).to_contain_text('0/1 vùng thay đổi')
                    expect(conclusion).to_contain_text('Điểm cần rà soát')
                    expect(conclusion).to_contain_text(FEE_REVIEW)
                    expect(conclusion).to_contain_text('Mức tác động · Chưa xác định')
                    expect(conclusion).to_contain_text('Vùng thay đổi 1')
                    expect(conclusion.locator('.conclusion-review')).not_to_contain_text('và bên được ủy quyền')
                    expect(conclusion.locator('.semantic-aspect, .score-entry')).to_have_count(0)
                evidence = card.locator('details.item-evidence')
                evidence.locator('summary').first.click()
                expect(evidence.get_by_text(FEE_BEFORE, exact=True).first).to_be_visible()
                expect(evidence.get_by_text(FEE_AFTER, exact=True).first).to_be_visible()


def expect_analysis_reset(page):
    """All selectors and displayed data must refer to the current input."""
    expect(page.locator('[data-analysis-step="documents"]')).to_have_attribute(
        'aria-current', 'step')
    expect(page.locator('[data-analysis-step="diff"]')).to_be_disabled()
    expect(page.locator('[data-analysis-step="conclusion"]')).to_be_disabled()
    expect(page.locator('#download-json')).to_be_disabled()
    for selector in ('#target-lookup', '#report-items', '#analysis-conclusion-content'):
        expect(page.locator(selector)).to_be_empty()


def check(page, base, graph, evidence_dir, *, verify_semantic=False):
    path = page.get_by_role('region', name='Đồ thị quan hệ văn bản pháp luật')
    canvas = path.locator('.graph-overview-canvas')
    begin = monotonic()
    page.goto(base)
    graph_tab = page.get_by_role('tab', name='Tra cứu đồ thị')
    review_tab = page.get_by_role('tab', name='Rà soát văn bản')
    expect(review_tab).to_have_attribute('aria-selected', 'true')
    graph_tab.press('Enter')
    expect(graph_tab).to_have_attribute('aria-selected', 'true')
    nodes, edges = len(graph['nodes']), len(graph['edges'])
    amendments = sum(edge['relation'] == 'AMENDS' for edge in graph['edges'])
    semantic_count = 2 if verify_semantic else 0
    edges += semantic_count
    assert nodes and edges and amendments
    all_edges = f'Đang hiện {dot_number(nodes)} nút · {dot_number(edges)} cạnh'
    expect(path.get_by_text(all_edges, exact=True)).to_be_visible(timeout=REQUEST_TIMEOUT_MS)
    # Verify an actual painted Canvas, independently of the status text.
    page.wait_for_function("""
        () => {
          const c = document.querySelector('.graph-overview-canvas');
          const pixels = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
          for (let i = 3; i < pixels.length; i += 4) if (pixels[i]) return true;
          return false;
        }
    """)
    painted_ms = round((monotonic() - begin) * 1000)
    path.get_by_role('button', name='Chỉ hiện nút', exact=True).click()
    path.get_by_role('checkbox', name='Quan hệ trực tiếp', exact=True).check()
    direct_edges = edges - semantic_count
    filtered = (f'Đang hiện {dot_number(nodes)} nút · {dot_number(direct_edges)} / {dot_number(edges)} cạnh đang hiện'
                if verify_semantic else all_edges)
    expect(path.get_by_text(filtered, exact=True)).to_be_visible()
    path.get_by_role('button', name='Hiện tất cả cạnh', exact=True).click()
    expect(path.get_by_text(all_edges, exact=True)).to_be_visible()
    path.get_by_role('button', name='Phóng to', exact=True).click()
    expect(path.get_by_text('140%', exact=True)).to_be_visible()
    expect(canvas).to_be_visible()
    path.get_by_role('button', name='Vừa khung', exact=True).click()
    expect(path.get_by_text('100%', exact=True)).to_be_visible()
    path.get_by_label('Tìm theo số hiệu hoặc tên văn bản').fill('08/2014/TT-BTP')
    path.get_by_role('button', name='Tìm văn bản', exact=True).click()
    path.locator('.graph-results').get_by_role(
        'button', name=re.compile(r'^08\/2014\/TT-BTP ·')).click()
    path.get_by_role('button', name='Xem bằng chứng quanh nút').click()
    path.get_by_role('button', name='Quan hệ trực tiếp · 05/2011/TT-BTP', exact=True).press('Enter')
    expect(path.locator('.graph-evidence')).to_contain_text('Sửa đổi')
    expect(path.locator('.graph-evidence')).to_contain_text('dataset:56666 · block:22')
    expect(path.locator('.graph-evidence')).to_contain_text('1. Sửa đổi khoản 2 Điều 2 như sau:')

    if verify_semantic:
        path.get_by_role('button', name='Toàn bộ đồ thị').click()
        path.get_by_label('Tìm theo số hiệu hoặc tên văn bản').fill('99/2022/NĐ-CP')
        path.get_by_role('button', name='Tìm văn bản', exact=True).click()
        path.locator('.graph-results').get_by_role('button', name=re.compile(r'^99\/2022\/NĐ-CP ·')).click()
        path.get_by_role('button', name='Xem bằng chứng quanh nút').click()
        semantic_filter = path.get_by_role('checkbox', name='Quan hệ ngữ nghĩa', exact=True)
        semantic_edge = path.locator('.graph-edge').filter(has_text='Quan hệ ngữ nghĩa')
        expect(semantic_edge).to_have_count(semantic_count)
        semantic_filter.uncheck()
        expect(semantic_edge).to_have_count(0)
        expect(path.locator('.graph-edge').first).to_be_visible()
        semantic_filter.check()
        direct_filter = path.get_by_role('checkbox', name='Quan hệ trực tiếp', exact=True)
        direct_filter.uncheck()
        expect(path.locator('.graph-edge')).to_have_count(semantic_count)
        direct_filter.check()
        expect(path.locator('.graph-edge').nth(1)).to_be_visible()
        path.locator('.graph-network').screenshot(path=evidence_dir / 'rg04-do-thi.png')
        path.get_by_role('button', name='Quan hệ ngữ nghĩa · 21/2021/NĐ-CP', exact=True).press('Enter')
        evidence = path.locator('.graph-evidence')
        expect(evidence).to_contain_text('dataset:159372 · block:60')
        expect(evidence).to_contain_text('dataset:147004 · block:121')
        expect(evidence).to_contain_text('Điều 6 · Khoản 1 · Điểm a')
        expect(evidence).to_contain_text('Điều 23 · Khoản 2')
        expect(evidence.locator('blockquote')).to_have_count(2)
        evidence.screenshot(path=evidence_dir / 'rg04-hai-dau.png')
        path.get_by_role('button', name='Quan hệ ngữ nghĩa · 91/2015/QH13', exact=True).press('Enter')
        expect(evidence).to_contain_text('dataset:159372 · block:60')
        expect(evidence).to_contain_text('dataset:95942 · block:')
        expect(evidence).to_contain_text('Điều 319 · Khoản 2')
        expect(evidence.locator('blockquote')).to_have_count(2)
        evidence.screenshot(path=evidence_dir / 'blds319-hai-dau.png')

    review_tab.press('Space')
    expect(review_tab).to_have_attribute('aria-selected', 'true')
    # Even the exact fixture bytes must stop at V1 selection on manual upload.
    manual_s = Path(__file__).resolve().parents[2] / 'data/raw/case_02/08_2020_TT-NHNN.docx'
    page.locator('#s-file').set_input_files(manual_s)
    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
    candidate = page.locator('#target-lookup').get_by_role('button', name='Dùng phiên bản này', exact=True)
    expect(candidate).to_be_enabled(timeout=REQUEST_TIMEOUT_MS)
    expect(candidate).to_be_visible()
    expect(page.locator('#lookup-elapsed')).to_contain_text('ms')
    expect(page.locator('[data-analysis-step="diff"]')).to_be_disabled()

    page.get_by_label('Chọn bộ dữ liệu mẫu').select_option('case_02')
    page.get_by_role('button', name='Nạp file mẫu', exact=False).click()
    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
    expect(page.get_by_role('heading', name='Báo cáo đối chiếu')).to_be_visible(timeout=REQUEST_TIMEOUT_MS)
    page.get_by_role('button', name='3. Kết luận', exact=True).click()
    expect(page.get_by_role('heading', name='Báo cáo tổng hợp văn bản S')).to_be_visible()
    expect(page.locator('#analysis-conclusion')).to_contain_text('1/1 đích có kết quả so sánh')
    page.get_by_role('button', name='2. Trước – sau', exact=True).click()
    expect(page.locator('#report-items')).to_contain_text('Khoản 5 Điều 16')
    expect(page.locator('#report-items')).to_contain_text('V1 · Nội dung trước sửa đổi')
    expect(page.locator('#report-items')).to_contain_text('Kết luận và mức tác động')
    expect(page.locator('#report-items')).to_contain_text('Mức tác động')
    expect(page.locator('#report-items')).to_contain_text('Bằng chứng ·')
    expect(page.locator('#report-issues')).to_contain_text('LOCAL_BASELINE_ONLY')
    page.locator('[data-analysis-step="documents"]').click()
    sample_target = page.locator('#target-lookup .result-card').filter(
        has=page.get_by_role('heading', name='22/2019/TT-NHNN', exact=True))
    expect(sample_target.locator('label.file-button')).to_have_count(0)
    page.locator('[data-analysis-step="diff"]').click()
    page.locator('#report-items article.result-card > details.item-evidence > summary').first.click()
    expect(page.locator('#report-items .item-evidence[open] .evidence').first).to_be_visible()
    page.locator('#results').screenshot(path=evidence_dir / 'tuananh-s-case02-report.png')

    page.get_by_role('button', name='1. Tài liệu', exact=True).click()
    amendment_152 = Path(__file__).resolve().parents[2] / 'data/legal-dataset-study/data/lightrag/152_2024_NĐ-CP-171896.docx'
    expect(page.locator('#download-json')).to_be_enabled()
    page.locator('#s-file').set_input_files(amendment_152)
    expect_analysis_reset(page)
    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
    card_62 = page.locator('#target-lookup .result-card').filter(
        has=page.get_by_role('heading', name='62/2015/NĐ-CP', exact=True))
    expect(card_62.locator('.selection-reason')).to_contain_text('đã được sửa đổi, bổ sung', timeout=REQUEST_TIMEOUT_MS)
    expect(card_62.locator('.selection-reason')).to_contain_text('chưa hợp nhất')
    expect(card_62.get_by_role('button', name='Kiểm tra văn bản').first).to_be_visible()
    expect(page.get_by_role('heading', name='Báo cáo đối chiếu')).to_be_hidden()
    card_62.screenshot(path=evidence_dir / 'v1-152-2024.png')

    amendment = Path(__file__).resolve().parents[2] / 'data/legal-dataset-study/data/lightrag/01_2017_NĐ-CP-119683.docx'
    page.locator('#s-file').set_input_files(amendment)
    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
    targets = page.locator('#target-lookup')
    targets.wait_for(state='visible', timeout=REQUEST_TIMEOUT_MS)
    cards = targets.locator('.result-card').filter(has=page.locator('h4'))
    by_number = {card.locator('h4').inner_text(): card for card in cards.all()}
    candidate, missing = by_number['43/2014/NĐ-CP'], by_number['44/2014/NĐ-CP']
    expect(candidate).to_contain_text('43/2014/NĐ-CP', timeout=REQUEST_TIMEOUT_MS)
    expect(candidate).to_contain_text('Có bản ứng viên. Hãy xác nhận đúng phiên bản trước khi đối chiếu.',
                                      timeout=REQUEST_TIMEOUT_MS)
    expect(candidate.locator('.selection-reason')).to_contain_text('43/2014/NĐ-CP')
    expect(missing.locator('.selection-reason')).to_contain_text('44/2014/NĐ-CP')
    expect(missing.locator('.selection-reason')).not_to_contain_text('43/2014/NĐ-CP')
    expect(candidate.get_by_role('button', name='Kiểm tra văn bản').first).to_be_visible(timeout=REQUEST_TIMEOUT_MS)
    expect(candidate.locator('label.file-button')).to_contain_text(
        'Nộp V1 khác cho 43/2014/NĐ-CP', timeout=REQUEST_TIMEOUT_MS)
    expect(missing).to_contain_text('Kho chưa có V1 cho đích này. Hãy bổ sung file nếu có.',
                                    timeout=REQUEST_TIMEOUT_MS)
    expect(missing.locator('label.file-button')).to_contain_text(
        'Bổ sung V1 cho 44/2014/NĐ-CP', timeout=REQUEST_TIMEOUT_MS)
    expect(by_number['47/2014/NĐ-CP']).to_contain_text(
        'Kho chưa có V1 cho đích này. Hãy bổ sung file nếu có.')
    page.locator('#target-lookup').screenshot(path=evidence_dir / 'tuananh-s-multi-target-missing-v1.png')

    # Simulate the server session expiring while the candidate preview remains usable.
    retry_path = '**/api/demo/analyses/*/targets/*'
    page.route(retry_path, lambda route: route.fulfill(status=404, json={
        'detail': {'code': 'ANALYSIS_EXPIRED', 'message': 'Lượt phân tích đã hết hạn.'},
    }), times=1)
    def select_preview():
        candidate.get_by_role('button', name='Kiểm tra văn bản').first.click()
        preview = page.get_by_role('dialog')
        expect(preview.get_by_role('button', name='Dùng phiên bản này')).to_be_enabled(timeout=REQUEST_TIMEOUT_MS)
        preview.get_by_role('button', name='Dùng phiên bản này').click()
    select_preview()
    recovery = targets.get_by_role('button', name='Tạo lượt mới từ tệp S', exact=True)
    expect(recovery).to_be_visible()
    recovery.click()
    expect(recovery).to_have_count(0)
    expect(candidate.get_by_role('button', name='Kiểm tra văn bản').first).to_be_enabled()
    expect(page.locator('#download-json')).to_be_disabled()
    select_preview()
    expect(page.get_by_role('heading', name='Báo cáo đối chiếu')).to_be_visible(timeout=REQUEST_TIMEOUT_MS)
    expect(page.locator('#report-items')).not_to_be_empty(timeout=REQUEST_TIMEOUT_MS)
    check_target_scoped_report(page)
    page.locator('[data-analysis-step="documents"]').click()
    expect(candidate).to_contain_text('Đã có báo cáo', timeout=REQUEST_TIMEOUT_MS)
    expect(missing).to_contain_text('Kho chưa có V1 cho đích này. Hãy bổ sung file nếu có.',
                                    timeout=REQUEST_TIMEOUT_MS)
    page.get_by_role('button', name='3. Kết luận', exact=True).click()
    with page.expect_download() as export:
        page.get_by_role('button', name='Tải báo cáo cấp S (JSON)').click()
    analysis = json.loads(export.value.path().read_text(encoding='utf-8'))
    assert analysis['coverage']['targets_with_diff'] >= 1
    assert analysis['coverage']['indirect_analysis'] == 'NOT_RUN'
    assert any(item['reason'] == 'MISSING_V1' for item in analysis['unresolved_amendments'])
    assert all(t['source_bindings']['s']['content_sha256'] == analysis['amendment_document']['content_sha256']
               for t in analysis['targets'] if t['report'])
    with page.expect_download() as html_export:
        page.get_by_role('button', name='Tải báo cáo HTML', exact=True).click()
    assert html_export.value.suggested_filename.endswith('.html')
    html = html_export.value.path().read_text(encoding='utf-8')
    assert analysis['amendment_document']['content_sha256'] in html
    assert '43/2014/NĐ-CP' in html and '44/2014/NĐ-CP' in html
    # Save a reviewer decision against one concrete target, not the entire analysis.
    notes_desk = page.locator('#case-desk-review')
    notes_desk.locator('details > summary').first.click()
    target_notes = notes_desk.locator('.review-notes-target').filter(has_text='43/2014/NĐ-CP')
    user_note = 'Đã kiểm tra bản gốc của riêng đích 43.'
    target_notes.locator('select').select_option('CHECKED_SOURCE')
    target_notes.locator('textarea').fill(user_note)
    target_id = target_notes.get_attribute('data-target-id')
    with page.expect_download() as case_export:
        notes_desk.get_by_role('button', name='Tải hồ sơ rà soát', exact=True).click()
    archive_download = case_export.value
    archive_bytes = archive_download.path().read_bytes()
    archive = json.loads(archive_bytes)
    assert archive['version'] == 2 and re.fullmatch(r'[a-f0-9]{64}', archive['digest'])
    assert archive['report'] == analysis
    assert {'targetId': target_id, 'status': 'CHECKED_SOURCE', 'note': user_note} in archive['notes']

    page.locator('[data-analysis-step="documents"]').press('Enter')
    open_desk = page.locator('#case-desk-open')
    open_desk.locator('details > summary').first.click()
    archive_input = open_desk.locator('#case-archive-file')
    offline_http_requests = []

    def track_http(request):
        if request.url.startswith(('http://', 'https://')):
            offline_http_requests.append((request.method, request.url))

    page.on('request', track_http)
    try:
        archive_input.set_input_files({
            'name': 'invalid-case.json', 'mimeType': 'application/json', 'buffer': b'not JSON',
        })
        expect(open_desk.locator('[data-tone="error"]')).to_be_visible()
        expect(open_desk.locator('iframe.case-desk-preview')).to_have_count(0)

        archive_input.set_input_files({
            'name': archive_download.suggested_filename, 'mimeType': 'application/json',
            'buffer': archive_bytes,
        })
        expect(open_desk).to_contain_text(re.compile(r'đã lưu|ngoại tuyến', re.IGNORECASE))
        saved_card = open_desk.locator('.case-desk-imported')
        expect(saved_card.get_by_role('heading', name=re.compile('^Bản đã lưu'))).to_contain_text('Bản đã lưu')
        saved_notes = saved_card.locator('.review-notes-target').filter(has_text='43/2014/NĐ-CP')
        expect(saved_notes.locator('textarea')).to_have_value(user_note)
        expect(saved_notes.locator('select')).to_have_value('CHECKED_SOURCE')
        saved_card.locator('details > summary').click()
        expect(saved_card.locator('iframe.case-desk-preview')).to_have_attribute('sandbox', '')
        preview = open_desk.frame_locator('iframe.case-desk-preview')
        expect(preview.locator('body')).to_contain_text(analysis['amendment_document']['content_sha256'])
        expect(preview.locator('body')).to_contain_text('43/2014/NĐ-CP')
        expect(saved_card.locator('[data-integrity="verified"]')).to_be_visible()
        tampered = json.loads(archive_bytes)
        next(entry for entry in tampered['notes'] if entry['targetId'] == target_id)['note'] = 'modified'
        archive_input.set_input_files({
            'name': 'modified-case.json', 'mimeType': 'application/json',
            'buffer': json.dumps(tampered).encode('utf-8'),
        })
        expect(open_desk.locator('[data-tone="error"]')).to_be_visible()
        expect(saved_notes.locator('textarea')).to_have_value(user_note)
        assert not offline_http_requests, f'Opening a saved case used the network: {offline_http_requests}'
    finally:
        page.remove_listener('request', track_http)
    page.locator('[data-analysis-step="conclusion"]').press('Enter')
    if notes_desk.locator('details').first.get_attribute('open') is None:
        notes_desk.locator('details > summary').first.click()
    first_draft_note = 'Nháp chưa tải của văn bản 01/2017.'
    target_notes.locator('textarea').fill(first_draft_note)
    # Remove S after a real exported result, then run from a clean state again.
    page.locator('[data-analysis-step="documents"]').click()
    page.locator('#s-list button').click()
    expect(page.locator('#s-list button')).to_have_count(0)
    expect_analysis_reset(page)
    page.get_by_label('Chọn bộ dữ liệu mẫu').select_option('case_02')
    page.get_by_role('button', name='Nạp file mẫu', exact=False).click()
    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
    expect(page.locator('#report-items')).to_contain_text('Khoản 5 Điều 16', timeout=REQUEST_TIMEOUT_MS)
    expect(page.locator('#download-json')).to_be_enabled()
    # The saved case remains independent of the replacement live report.
    expect(saved_notes.locator('textarea')).to_have_value(user_note)
    page.locator('[data-analysis-step="conclusion"]').press('Enter')
    live_notes_details = notes_desk.locator('details').first
    if live_notes_details.get_attribute('open') is None:
        live_notes_details.locator('summary').first.click()
    expect(notes_desk.locator('.review-notes-target textarea').first).to_have_value('')
    expect(notes_desk.locator('.review-notes-target select').first).to_have_value('PENDING')
    second_draft_note = 'Nháp riêng của văn bản ngân hàng.'
    notes_desk.locator('.review-notes-target textarea').first.fill(second_draft_note)
    notes_desk.locator('.review-notes-target select').first.select_option('NEEDS_FOLLOWUP')
    with page.expect_download() as current_export:
        page.get_by_role('button', name='Tải báo cáo cấp S (JSON)').click()
    second_analysis = json.loads(current_export.value.path().read_text(encoding='utf-8'))
    assert second_analysis['analysis_id'] != analysis['analysis_id']
    page.locator('[data-analysis-step="documents"]').press('Enter')
    page.locator('#s-file').set_input_files(amendment_152)
    expect_analysis_reset(page)
    drafts = open_desk.get_by_role('button', name='Tải hồ sơ chưa lưu', exact=True)
    expect(drafts).to_have_count(2)
    drafts_by_id = {}
    for _ in range(2):
        with page.expect_download() as draft_export:
            drafts.first.click()
        draft = json.loads(draft_export.value.path().read_bytes())
        drafts_by_id[draft['report']['analysis_id']] = draft
    expect(drafts).to_have_count(0)
    assert set(drafts_by_id) == {analysis['analysis_id'], second_analysis['analysis_id']}
    assert {'targetId': target_id, 'status': 'CHECKED_SOURCE', 'note': first_draft_note} in (
        drafts_by_id[analysis['analysis_id']]['notes']
    )
    assert any(n['status'] == 'NEEDS_FOLLOWUP' and n['note'] == second_draft_note
               for n in drafts_by_id[second_analysis['analysis_id']]['notes'])
    expect(saved_notes.locator('textarea')).to_have_value(user_note)

    page.get_by_label('Chọn bộ dữ liệu mẫu').select_option('case_02')
    page.get_by_role('button', name='Nạp file mẫu', exact=False).click()
    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
    expect(page.locator('#report-items')).to_contain_text('Khoản 5 Điều 16', timeout=REQUEST_TIMEOUT_MS)
    documents_step = page.locator('[data-analysis-step="documents"]')
    diff_step = page.locator('[data-analysis-step="diff"]')
    conclusion_step = page.locator('[data-analysis-step="conclusion"]')
    documents_step.press('ArrowRight')
    expect(diff_step).to_be_focused()
    diff_step.press('End')
    expect(conclusion_step).to_be_focused()
    conclusion_step.press('ArrowRight')
    expect(documents_step).to_be_focused()
    # Exercise native keyboard activation and verify focus moves into each panel.
    for name, key, heading in (
        ('documents', 'Enter', '#upload-title'),
        ('conclusion', 'Space', '#analysis-conclusion-title'),
        ('diff', 'Enter', '#results-title'),
    ):
        step = page.locator(f'[data-analysis-step="{name}"]')
        step.press(key)
        expect(step).to_have_attribute('aria-current', 'step')
        expect(page.locator(heading)).to_be_focused()
    # The workbench hides presentation rows, not their canonical report data.
    workbench = page.locator('.reviewer-workbench')
    search = workbench.get_by_role('searchbox')
    status = workbench.get_by_role('status')
    initial_status = status.inner_text()
    search.fill('dieu')
    expect(status).to_have_text(re.compile(r'[1-9]\d*/\d+'))
    search.fill('zz_poCS_no_such_provision')
    expect(status).to_have_text(re.compile(r'0/\d+'))
    expect(workbench.locator('.reviewer-workbench-empty')).to_be_visible()
    workbench.get_by_role('button', name='Xóa bộ lọc').press('Enter')
    expect(search).to_be_focused()
    expect(search).to_have_value('')
    expect(status).to_have_text(initial_status)
    expect(workbench.locator('.reviewer-workbench-empty')).to_be_hidden()

    graph_tab.press('Enter')
    expect(graph_tab).to_have_attribute('aria-selected', 'true')
    expect(path).to_be_visible()
    review_tab.press('Space')
    expect(page.locator('#results')).to_be_visible()
    expect(page.locator('#report-items')).to_contain_text('Khoản 5 Điều 16')
    page.screenshot(path=evidence_dir / 'pocs-desktop-diff.png', full_page=True)

    page.set_viewport_size({'width': 390, 'height': 844})
    page.wait_for_function(
        'document.documentElement.scrollWidth <= innerWidth && document.body.scrollWidth <= innerWidth'
    )
    page.screenshot(path=evidence_dir / 'pocs-mobile-diff.png', full_page=True)
    page.locator('[data-analysis-step="documents"]').press('Enter')
    expect(page.locator('#upload-title')).to_be_focused()
    page.wait_for_function(
        'document.documentElement.scrollWidth <= innerWidth && document.body.scrollWidth <= innerWidth'
    )
    page.screenshot(path=evidence_dir / 'pocs-mobile-documents.png', full_page=True)
    return dict(reset_verified=True, case_desk_verified=True, draft_queue_verified=True, expired_recovery_verified=True, keyboard_navigation_verified=True, workbench_verified=True, mobile_width=390,
                nodes=nodes, edges=edges, first_paint_ms=painted_ms,
                sample_s='case_02', verified_source='dataset:56666 · block:22',
                multi_target_s='01_2017_NĐ-CP', retained_target='43/2014/NĐ-CP',
                missing_v1_targets=['44/2014/NĐ-CP','47/2014/NĐ-CP'],
                screenshots=['tuananh-s-case02-report.png','tuananh-s-multi-target-missing-v1.png'])


def check_target_scoped_report(page):
    """Step 2 lists the instructions of the target on screen, and counts only those.

    One report carries every instruction of S, so an instruction S addresses to another
    document would otherwise be listed here and counted as a failed comparison of this V1.
    """
    scope = page.evaluate("""() => {
        const items = document.querySelector('#report-items');
        const elsewhere = card => [...card.querySelectorAll('.badge')]
            .some(badge => badge.textContent.includes('Văn bản khác'));
        const listed = [...items.querySelectorAll(':scope > article.result-card')];
        const block = items.querySelector('.other-target-block');
        const folded = block ? [...block.querySelectorAll('article.result-card')] : [];
        return {
            listed: listed.length,
            listed_elsewhere: listed.filter(elsewhere).length,
            folded: folded.length,
            folded_elsewhere: folded.filter(elsewhere).length,
            summary: block ? block.querySelector('summary').textContent : '',
            open: block ? block.open : None_,
            stats: [...document.querySelectorAll('#report-summary .stat strong')].map(e => e.textContent),
        };
    }""".replace('None_', 'null'))
    assert scope['listed_elsewhere'] == 0, scope
    assert scope['folded'] == scope['folded_elsewhere'], scope
    assert scope['stats'][0] == str(scope['listed']), scope
    assert scope['stats'][3] == str(scope['folded']), scope
    if scope['folded']:
        assert scope['open'] is False, scope
        assert re.fullmatch(r'\d+ chỉ dẫn thuộc văn bản đích khác · .+', scope['summary']), scope
    return scope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--graph-file', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--semantic-cases', type=Path)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--channel', help='Use msedge to run with Microsoft Edge')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    graph = json.loads(args.graph_file.read_text(encoding='utf-8'))
    with web_server(args.graph_file, args.output_dir / 'runtime', semantic_cases=args.semantic_cases,
                    port=args.port) as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        context = browser.new_context()
        context.tracing.start(screenshots=True, snapshots=True)
        page = context.new_page()
        page_errors = []
        page.on('pageerror', lambda error: page_errors.append(str(error)))
        try:
            result = check(page, base, graph, args.output_dir, verify_semantic=bool(args.semantic_cases))
            check_fee_conclusion(page)
            if page_errors:
                raise AssertionError(page_errors)
        except Exception:
            page.screenshot(path=args.output_dir / 'failure.png', full_page=True)
            context.tracing.stop(path=args.output_dir / 'trace.zip')
            raise
        else:
            context.tracing.stop()
            summary = json.dumps(result, ensure_ascii=False)
            (args.output_dir / 'web-summary.json').write_text(summary + '\n', encoding='utf-8')
            print(summary.encode('ascii', 'backslashreplace').decode('ascii'))
        finally:
            browser.close()


if __name__ == '__main__':
    main()

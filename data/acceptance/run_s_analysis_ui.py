"""Exercise the S report UI with real DOCX and a controlled catalog."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import expect, sync_playwright

from backend.app.document_processing.target_lookup import Candidate
from test.ci.web_smoke import web_server


def main():
    source = ROOT / 'data/raw/case_10/08_2014_TT-BTP.docx'
    upload = ROOT / 'data/acceptance/official-sources/05_2011_TT-BTP-official-derived.docx'
    from_catalog = ROOT / 'data/legal-dataset-study/data/lightrag/22_2010_TT-BTP-25860.docx'
    entry = Candidate('22/2010/TT-BTP', from_catalog, sha256(from_catalog.read_bytes()).hexdigest(),
                      '', '', 'Acceptance catalog', 'Historical version unverified')
    evidence = ROOT / 'data/acceptance/evidence'
    page_errors = []
    with TemporaryDirectory(prefix='pocs_s_analysis_') as tmp:
        folder = Path(tmp)
        with patch('backend.shared_demo.load_catalog', return_value=[entry]):
            with web_server(folder / 'no-graph.json', folder / 'runtime') as url, sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page()
                    page.route('**/*', lambda route: route.continue_()
                               if route.request.url.startswith(url) else route.abort())
                    page.on('pageerror', lambda error: page_errors.append(str(error)))
                    page.goto(url)
                    page.locator('#s-file').set_input_files(source)
                    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
                    panel = page.locator('#target-lookup')
                    expect(panel).to_contain_text('0/2 đích có kết quả so sánh')
                    first = panel.locator('.result-card').filter(
                        has=page.get_by_role('heading', name='05/2011/TT-BTP', exact=True))
                    second = panel.locator('.result-card').filter(
                        has=page.get_by_role('heading', name='22/2010/TT-BTP', exact=True))
                    page.get_by_label('Bổ sung V1 cho 05/2011/TT-BTP', exact=True).set_input_files(upload)
                    expect(first).to_contain_text('Đã có báo cáo', timeout=60000)
                    expect(panel).to_contain_text('1/2 đích có kết quả so sánh')
                    page.get_by_label('Bổ sung V1 cho 22/2010/TT-BTP', exact=True).set_input_files(upload)
                    expect(second).to_contain_text('File có số hiệu 05/2011/TT-BTP', timeout=60000)
                    expect(first).to_contain_text('Đã có báo cáo')
                    second.get_by_role('button', name='Dùng phiên bản này').click()
                    expect(second).to_contain_text('Đã có báo cáo', timeout=60000)
                    expect(first).to_contain_text('Đã có báo cáo')
                    expect(page.locator('#s-list')).to_contain_text(source.name)
                    expect(panel).to_contain_text('Tác động gián tiếp: chưa phân tích.')
                    with page.expect_download() as download:
                        panel.get_by_role('button', name='Tải báo cáo cấp S (JSON)').click()
                    report = json.loads(download.value.path().read_text(encoding='utf-8'))
                    assert [target['selection']['kind'] for target in report['targets']] == ['UPLOADED', 'CATALOG_SELECTED']
                    assert all(any(r['text_diff'] is not None for r in target['report']['results'])
                               for target in report['targets'])
                    assert report['coverage']['targets_with_diff'] == 2
                    assert report['errors'] == [] and not page_errors
                    assert report['indirect_impacts'] is None
                    assert all(target['source_bindings']['s']['content_sha256'] == sha256(source.read_bytes()).hexdigest()
                               for target in report['targets'])
                    (evidence / 's-analysis-ui.json').write_text(
                        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                    print('PASS Edge: two target reports, failed V1 retry, S preservation, JSON export.')
                finally:
                    browser.close()


if __name__ == '__main__':
    main()

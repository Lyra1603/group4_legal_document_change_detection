"""Exercise the S report UI with real DOCX and a controlled catalog."""
import argparse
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'data/acceptance/evidence')
    parser.add_argument('--channel', default='msedge', help='Use chromium for bundled Chromium.')
    args = parser.parse_args()
    source = ROOT / 'data/raw/case_10/08_2014_TT-BTP.docx'
    upload = ROOT / 'data/acceptance/official-sources/05_2011_TT-BTP-official-derived.docx'
    from_catalog = ROOT / 'data/legal-dataset-study/data/lightrag/22_2010_TT-BTP-25860.docx'
    uploaded_source = Candidate('05/2011/TT-BTP', upload, sha256(upload.read_bytes()).hexdigest(),
                                '', '16/02/2011', 'Acceptance catalog', 'Historical version unverified',
                                issuing_body='Bộ Tư pháp')
    entry = Candidate('22/2010/TT-BTP', from_catalog, sha256(from_catalog.read_bytes()).hexdigest(),
                      '', '06/12/2010', 'Acceptance catalog', 'Historical version unverified',
                      issuing_body='Bộ Tư pháp')
    evidence = args.output_dir
    evidence.mkdir(parents=True, exist_ok=True)
    page_errors = []
    with TemporaryDirectory(prefix='pocs_s_analysis_') as tmp:
        folder = Path(tmp)
        with patch('backend.shared_demo.load_catalog', return_value=[uploaded_source, entry]):
            with web_server(folder / 'no-graph.json', folder / 'runtime') as url, sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=None if args.channel == 'chromium' else args.channel,
                                                      headless=True)
                try:
                    page = browser.new_page()
                    page.route('**/*', lambda route: route.continue_()
                               if route.request.url.startswith(url) else route.abort())
                    page.on('pageerror', lambda error: page_errors.append(str(error)))
                    page.goto(url)
                    page.locator('#s-file').set_input_files(source)
                    page.get_by_role('button', name='Tìm văn bản gốc', exact=True).click()
                    panel = page.locator('#target-lookup')
                    conclusion = page.locator('#analysis-conclusion-content')
                    expect(conclusion).to_contain_text('0/2 đích có kết quả so sánh')
                    # Compare switches to Step 2, where the Documents cards are
                    # hidden; keep asserting their state by their stable target IDs.
                    first = panel.locator('[data-target-id="05/2011/TT-BTP"]')
                    second = panel.locator('[data-target-id="22/2010/TT-BTP"]')
                    page.get_by_label('Bổ sung V1 cho 05/2011/TT-BTP', exact=True).set_input_files(upload)
                    expect(first).to_contain_text('Đã có báo cáo', timeout=60000)
                    expect(conclusion).to_contain_text('1/2 đích có kết quả so sánh')
                    page.locator('[data-analysis-step="documents"]').click()
                    page.get_by_label('Bổ sung V1 cho 22/2010/TT-BTP', exact=True).set_input_files(upload)
                    expect(second).to_contain_text('File có số hiệu 05/2011/TT-BTP', timeout=60000)
                    expect(first).to_contain_text('Đã có báo cáo')
                    catalog_button = second.get_by_role('button', name='Kiểm tra văn bản')
                    expect(catalog_button).to_be_enabled()
                    catalog_button.click()
                    preview = page.get_by_role('dialog')
                    expect(preview.get_by_role('button', name='Dùng phiên bản này')).to_be_enabled()
                    with page.expect_response(lambda response: response.request.method == 'POST'
                                              and '/targets/' in response.url) as compared:
                        preview.get_by_role('button', name='Dùng phiên bản này').click()
                    assert compared.value.ok
                    expect(second).to_contain_text('Đã có báo cáo', timeout=60000)
                    page.locator('[data-analysis-step="documents"]').click()
                    expect(catalog_button).to_be_enabled()
                    expect(first).to_contain_text('Đã có báo cáo')
                    expect(page.locator('#s-list')).to_contain_text(source.name)
                    expect(conclusion).to_contain_text('2/2 đích có kết quả so sánh')
                    expect(conclusion).to_contain_text('Chưa có đồ thị cùng cạnh ngữ nghĩa đã xác minh.')
                    page.locator('[data-analysis-step="conclusion"]').click()
                    with page.expect_download() as download:
                        page.get_by_role('button', name='Tải báo cáo cấp S (JSON)').click()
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
                    print('PASS browser: two target reports, failed V1 retry, S preservation, JSON export.')
                finally:
                    browser.close()


if __name__ == '__main__':
    main()

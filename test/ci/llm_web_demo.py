"""Record and check the shared UI on 8002 with two synthetic DOCX targets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from backend.app.context.owned_server import read_provider_env
from backend.app.context.shared_service import SharedContextService
from backend.shared_demo import ROOT
from test.ci.web_smoke import web_server
from test.context_suite.test_llm_semantic import NUMBERS, source_docx


def run(output, env_file, channel):
    bases, amendment = source_docx()
    files = dict(zip(('v1-91-synthetic.docx', 'v1-92-synthetic.docx', 's-synthetic.docx'),
                     [*bases, amendment]))
    output.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (output / name).write_bytes(content)
    settings = read_provider_env(env_file) if env_file else {'POCS_SEMANTIC_MODE': 'mock'}
    service = SharedContextService(ROOT, output / 'runtime', settings)
    mode = service.semantic_model.mode
    if mode not in {'LLM_MOCK', 'LLM_LIVE'}:
        service.close()
        raise ValueError('Configure semantic mock or live mode before recording')
    label = 'LLM mô phỏng' if mode == 'LLM_MOCK' else 'Đề xuất từ LLM'
    with patch('backend.shared_demo.load_catalog', return_value=[]), web_server(
            None, output / 'runtime', port=8002, service=service) as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        context = browser.new_context(viewport={'width': 1152, 'height': 800},
                                      record_video_dir=output, record_video_size={'width': 1152, 'height': 800})
        page = context.new_page()
        video = page.video
        try:
            page.goto(base)
            expect(page.locator('#s-file')).to_be_enabled()
            expect(page.locator('.scope strong')).to_contain_text('LLM')
            page.locator('#s-file').set_input_files(output / 's-synthetic.docx')
            find = page.get_by_role('button', name='Tìm văn bản gốc', exact=True)
            find.scroll_into_view_if_needed()
            page.wait_for_timeout(1300)  # Leave time for viewers to read the selected file.
            find.click()
            targets = page.locator('#target-lookup')
            expect(targets.get_by_role('heading', name=NUMBERS[0], exact=True)).to_be_visible()
            targets.get_by_role('heading', name='Văn bản đích tìm được từ S').scroll_into_view_if_needed()
            page.wait_for_timeout(1500)

            reports = []
            for index, number in enumerate(NUMBERS):
                field = targets.get_by_label(f'Bổ sung V1 cho {number}', exact=True)
                field.locator('..').scroll_into_view_if_needed()
                page.wait_for_timeout(950)
                with page.expect_response(lambda r: '/targets/' in r.url and r.request.method == 'POST',
                                          timeout=90000) as comparison:
                    field.set_input_files(output / list(files)[index])
                report = comparison.value.json()
                reports.append(report)
                items = page.locator('#report-items')
                expect(items).to_contain_text('Kết luận và mức tác động', timeout=12000)
                if index == 0:
                    expect(items.get_by_text(label, exact=True)).to_be_visible(timeout=8000)
                    row = next(r for r in report['targets'][0]['report']['results'] if r['text_diff'])
                    semantic = row['semantic_diff']
                    assert semantic['changes'][0]['is_meaningful_change'] is True
                    assert semantic['changes'][0]['aspects'][0]['field_group'] == 'TIME_QUANTITY'
                    assert not semantic['coverage']['unexplained_indices']
                    evidence = items.locator('.item-evidence[open] .direct-change-sources').first
                    expect(evidence).to_be_visible()
                    expect(evidence).to_contain_text('15 ngày')
                else:
                    expect(items).to_contain_text('Cần kiểm tra')
                    expect(items).to_contain_text('hồ sơ đầy đủ')
                page.wait_for_timeout(3100)
            first, second = reports[-1]['targets']
            assert first['report']['comparison_id'] == reports[0]['targets'][0]['report']['comparison_id']
            assert first['source_bindings']['v1']['content_sha256'] == sha256(bases[0]).hexdigest()
            assert second['source_bindings']['v1']['content_sha256'] == sha256(bases[1]).hexdigest()
            commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
            payload = {'commit': commit, 'mode': mode, 'provider': service.semantic_model.provider or None,
                       'model': service.semantic_model.model or None,
                       'source_sha256': {name: sha256(content).hexdigest() for name, content in files.items()},
                       'report': reports[-1]}
            (output / 'report.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
            context.close()
            video.save_as(output / 'ui-8002.webm')
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--provider-env-file', type=Path)
    parser.add_argument('--channel', help='Use msedge for the installed Microsoft Edge')
    args = parser.parse_args()
    run(args.output.resolve(), args.provider_env_file, args.channel)

"""Offline Chromium checks. Run with python -m unittest test.e2e.test_review_navigation."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from playwright.sync_api import expect, sync_playwright

from test.ci.web_smoke import web_server


def saved_analysis():
    prefix = 'Điều 1. ' + 'Đoạn đối chiếu. ' * 140
    pos = len(prefix)
    report = dict(
        comparison_id='comparison-1', status='PARTIAL', base_document=dict(filename='v1.docx'),
        amendment_document=dict(filename='s.docx'), results=[
            dict(amendment=dict(amendment_id='a1', operation='AMEND', target_locator='Điều 1',
                                before_text=prefix + '4', after_text=prefix + '5 ngày'),
                 scoring=[dict(change_id='c1', needs_review=True)],
                 text_diff=dict(changes=[
                     dict(old_start=pos, old_end=pos + 1, new_start=pos, new_end=pos + 1),
                     dict(old_start=pos + 1, old_end=pos + 1, new_start=pos + 1, new_end=pos + 6),
                 ])),
            dict(amendment=dict(amendment_id='a2', operation='AMEND', target_locator='Điều 2',
                                before_text='Giữ nguyên', after_text='Giữ nguyên'), text_diff=dict(changes=[])),
        ])
    return dict(
        analysis_id='1' * 32, status='PARTIAL', amendment_document=report['amendment_document'],
        unresolved_amendments=[], warnings=[], effect_info=[],
        coverage=dict(target_count=2, targets_with_diff=1, catalog_candidates=0),
        targets=[dict(target_id='t1', document_number='A', instructions=[], candidates=[], report=report),
                 dict(target_id='t2', document_number='B', instructions=[], candidates=[], status='NEEDS_V1')])


class ReviewNavigation(TestCase):
    @classmethod
    def setUpClass(cls):
        runtime = cls.enterClassContext(TemporaryDirectory())
        cls.base = cls.enterClassContext(web_server(None, Path(runtime)))
        playwright = cls.enterClassContext(sync_playwright())
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={'width': 390, 'height': 844})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.goto(self.base)
        self.wait_for_config()

    def wait_for_config(self):
        # The two ES modules read config independently. A reload on the
        # browser load event alone can cancel the second fetch on CI.
        expect(self.page.locator('#target-lookup')).to_be_attached()
        expect(self.page.locator('#results > .shared-context')).to_be_attached()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def restore(self, report=None):
        report = report or saved_analysis()
        self.page.route('**/analyses/' + report['analysis_id'], lambda route: route.fulfill(json=report))
        self.page.evaluate("""id => sessionStorage.setItem('pocs.analysis.resume.v1',
            JSON.stringify({analysisId: id, step: 'diff'}))""", report['analysis_id'])
        self.page.reload()
        self.wait_for_config()
        expect(self.page.locator('#results')).to_be_visible()

    def test_filter_and_keyboard_regions(self):
        self.restore()
        page = self.page
        expect(page.locator('#report-items > .reviewer-workbench:first-child')).to_be_visible()
        page.get_by_label('Chỉ hiện mục cần rà soát').check()
        expect(page.locator('.reviewer-workbench-status')).to_contain_text('1/2')
        card = page.locator('[data-amendment-id="a1"]')
        expect(card).to_be_visible()
        next_region = card.get_by_role('button', name='Vùng thay đổi tiếp theo')
        next_region.press('Enter')
        expect(next_region).to_be_focused()
        expect(card.locator('mark.active-region')).to_have_text(['4', '5'])
        self.assertTrue(card.locator('.text-content').evaluate_all('panes => panes.every(p => p.scrollTop > 0)'))
        next_region.press('Space')
        expect(card.locator('mark.active-region')).to_have_text(['ngày'])
        card.get_by_role('button', name='Vùng thay đổi trước').press('Enter')
        expect(card.locator('mark.active-region')).to_have_text(['4', '5'])
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_empty_target_and_close_restored_session(self):
        self.restore()
        page = self.page
        page.locator('.target-chip').last.click()
        expect(page.locator('.target-chip').last).to_be_focused()
        expect(page.locator('#download-json')).to_be_disabled()
        expect(page.locator('#report-items article')).to_have_count(0)
        page.locator('.target-chip').first.click()
        expect(page.locator('#download-json')).to_be_enabled()
        page.locator('[data-analysis-step="documents"]').click()
        page.get_by_role('button', name='Bỏ phiên phân tích đã khôi phục').press('Enter')
        expect(page.locator('#target-lookup')).to_be_empty()
        expect(page.locator('#diff-target-bar')).to_be_empty()
        expect(page.locator('#report-items')).to_be_empty()
        expect(page.locator('#s-file')).to_be_focused()
        page.reload()
        self.wait_for_config()
        expect(page.locator('#s-file')).to_be_enabled()
        expect(page.locator('[data-analysis-step="diff"]')).to_be_disabled()

    def test_evidence_link_requires_the_correct_amendment(self):
        report = saved_analysis()
        report['direct_conclusion'] = dict(
            statistics=dict(target_count=2, targets_with_diff=1, changed=1, compared=2,
                            semantic_partial=0, semantic_unexplained=0, rule_only=2),
            conclusion=dict(claim_count=2, statements=[
                dict(claim_id=key, target_id='t1', locator='Điều 1', amendment_id=key, text='Kiểm tra')
                for key in ('a1', 'missing')]))
        self.restore(report)
        page = self.page
        page.locator('[data-analysis-step="conclusion"]').click()
        links = page.locator('.jump-diff-btn')
        links.first.press('Enter')
        expect(page.locator('.jump-highlight[data-amendment-id="a1"]')).to_be_focused()
        page.locator('#diff-return-bar button').press('Enter')
        expect(links.first).to_be_focused()
        links.last.press('Enter')
        expect(page.locator('#diff-return-bar [role=alert]')).to_be_visible()
        expect(page.locator('.jump-highlight')).to_have_count(0)

    def test_graph_search_clears_previous_matches_on_edit(self):
        page = self.page
        page.route('**/document-graph?q=*', lambda route: route.fulfill(json=dict(
            total=1, limit=12, matches=[dict(id='1', number='01/2020')])))
        page.get_by_role('tab', name='Tra cứu đồ thị').click()
        field = page.locator('#graph-search')
        field.fill('01')
        field.press('Enter')
        expect(page.locator('.graph-results')).to_contain_text('01/2020')
        field.fill('02')
        expect(page.locator('.graph-results')).to_be_empty()
        pending = []
        page.route('**/document-graph?q=02*', lambda route: pending.append(route))
        with page.expect_request('**/document-graph?q=02*'):
            field.press('Enter')
        field.fill('03')
        with page.expect_response('**/document-graph?q=02*'):
            pending[0].fulfill(json=dict(total=1, limit=12, matches=[dict(id='2', number='02/2020')]))
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(page.locator('.graph-results')).to_be_empty()

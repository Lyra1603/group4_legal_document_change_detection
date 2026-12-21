"""Snapshot, historical replay and review-only inference regressions."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from backend.app.context.document_graph import CORPUS_DIR
from backend.app.context.version_history import reconstruct_provision, provision_history, check_versions
from backend.app.change_analysis.candidate_impact import assess_candidates
from backend.app.document_processing.parser.legal_structure_parser import parse_docx
from test.context_suite.test_version_history import document, graph, target, lookup
from test.demo_suite.test_web_demo import docx


class IntegratedTests(TestCase):
    def test_replay_and_real_call_budget(self):
        source = 'Thời hạn thông báo cho chủ sở hữu.'
        model = Mock(max_calls=1)
        model.request.return_value = json.dumps(dict(
            dependency='TIME', status='POTENTIALLY_AFFECTED', severity='HIGH',
            reason='Kiểm tra mốc cũ.', quote_change='20 ngày', quote_b=source))
        item = dict(amendment_id='a', instruction=dict(quote='Sửa thời hạn'), target_locator='Điều 1',
                    operation='AMEND', after_basis='QUOTED', before_text='30 ngày', after_text='15 ngày')
        row = dict(amendment=item, text_diff=dict(changes=[]))
        comparison = dict(report=dict(results=[row]))
        step = dict(document_id='prior', effective_date='2019-01-01')
        history = dict(as_of='2020-01-01', links=[dict(step, group='amendments_before')],
                       reconstruction='PROVISIONAL', text_before_s='20 ngày', steps=[dict(step, text='20 ngày')])
        expired = dict(quote=source, effective_to='01/01/2019')
        eligible, extra = dict(quote=source), dict(quote=source)
        search = dict(seed=dict(amendment_id='a'), history=history, candidates=[expired, eligible, extra])
        assess_candidates(search, comparison, model, monotonic() + 20)
        model.request.assert_called_once()
        self.assertEqual(model.request.call_args.args[1]['before'], '20 ngày')
        self.assertEqual(eligible['assessment']['before_basis'], 'PROVISIONAL')
        self.assertEqual(eligible['assessment']['quote_change'], '20 ngày')
        self.assertTrue(eligible['assessment']['needs_review'])
        self.assertEqual(expired['assessment']['issue'], 'B_EFFECT_REVIEW_REQUIRED')
        self.assertEqual(extra['assessment']['issue'], 'LLM_BUDGET_EXHAUSTED')
        self.assertEqual(item['before_text'], '30 ngày')
        self.assertEqual(row['text_diff']['changes'], [])
        model.request.reset_mock()
        item['after_basis'] = 'DERIVED'
        assess_candidates(search, comparison, model, monotonic() + 20)
        self.assertEqual(eligible['assessment']['issue'], 'V1_HISTORY_REVIEW_REQUIRED')
        item['after_basis'] = 'QUOTED'
        history['reconstruction'] = 'NEEDS_REVIEW'
        assess_candidates(search, comparison, model, monotonic() + 20)
        model.request.assert_not_called()

    def test_expired_document_requires_review(self):
        v1 = document('dataset:1', '91/2090/NĐ-CP')
        v1['version']['expiry_date_reported'] = '01/01/2019'
        check = check_versions(graph([v1], []), lookup([target(v1['number'])]), '2020-01-01')
        self.assertEqual(check['targets'][0]['status'], 'NEEDS_REVIEW')
        self.assertEqual(check['targets'][0]['expiry_date'], '2019-01-01')

    def test_two_dated_whole_clause_replacements(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / CORPUS_DIR).mkdir(parents=True)
            nodes = {}

            def add(key, *paragraphs):
                path = root / CORPUS_DIR / (key + '.docx')
                path.write_bytes(docx(*paragraphs))
                digest = sha256(path.read_bytes()).hexdigest()
                nodes[key] = dict(source=dict(path=path.relative_to(root).as_posix()),
                                  version=dict(snapshot_sha256=digest))
                return path

            number = '91/2090/NĐ-CP'
            add('base', 'Số: ' + number, 'Điều 2. Thử nghiệm', '1. Thời hạn là 30 ngày.')
            command = 'Sửa đổi khoản 1 Điều 2 như sau:'
            links = []
            for key, days in [('a', 20), ('b', 15)]:
                path = add(key, 'Điều 1. Sửa đổi một số điều của Nghị định số ' + number,
                           command, f'“1. Thời hạn là {days} ngày.”')
                block = next(b for b in parse_docx(path, document_id='s')['source_blocks']
                             if b['text'] == command)
                links.append(dict(document_id=key, document_number=key, effective_date=f'209{len(links)+1}-01-01',
                                  instructions=[dict(scope=['Điều 2', 'khoản 1'],
                                  evidence=dict(source_refs=[block['source_ref']], quote=command))]))
            selection = dict(corpus_copy=dict(status='MATCHES_CORPUS_COPY', document_id='base'))
            check = dict(targets=[dict(document_number=number, document_id='base', amendments_before=links,
                                       status='AMENDED_BEFORE_S', reason='review')])
            history = provision_history(check, number, selection, 'Điều 2 / khoản 1')
            comparison = dict(selection=selection, source_bindings={'v1':dict(
                content_sha256=nodes['base']['version']['snapshot_sha256'])})
            seed = dict(number=number, locator='Điều 2 / khoản 1')
            reconstruct_provision(history, SimpleNamespace(nodes=nodes), root, comparison, seed)
            self.assertEqual(history.get('text_before_s'), '1. Thời hạn là 15 ngày.')
            self.assertEqual(len(history['steps']), 2)
            history = provision_history(check, number, selection, 'Điều 2 / khoản 1')
            nodes['b']['version']['snapshot_sha256'] = 'changed'
            reconstruct_provision(history, SimpleNamespace(nodes=nodes), root, comparison, seed)
            self.assertNotIn('text_before_s', history)

    def test_retrieved_hypothesis_requires_both_quotes(self):
        model = Mock(max_calls=2)
        source = 'Hồ sơ phải nộp sau thời hạn thông báo.'
        finding = dict(dependency='TIME', status='POTENTIALLY_AFFECTED', severity='HIGH',
                       reason='Cần rà soát mốc bắt đầu.', quote_change='15 ngày', quote_b=source)
        model.request.side_effect = [json.dumps(finding), json.dumps(dict(finding, quote_b='Sai nguồn hoàn toàn'))]
        search = dict(seed=dict(amendment_id='a'), candidates=[dict(quote=source), dict(quote=source)])
        item = dict(amendment_id='a', instruction=dict(quote='Sửa thời hạn'), target_locator='Điều 1',
                    operation='AMEND', before_text='30 ngày', after_text='15 ngày')
        change = dict(old_start=0, old_end=2, new_start=0, new_end=2, old_text='30', new_text='15')
        comparison = dict(report=dict(results=[dict(amendment=item, text_diff=dict(changes=[change]))]))
        assess_candidates(search, comparison, model, monotonic() + 20)
        first, second = search['candidates']
        self.assertEqual(first['assessment']['status'], 'POTENTIALLY_AFFECTED')
        self.assertTrue(first['assessment']['needs_review'])
        self.assertEqual(second['assessment']['status'], 'INSUFFICIENT_EVIDENCE')

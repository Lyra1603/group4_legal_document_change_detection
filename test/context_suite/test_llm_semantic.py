"""Semantic model contract, fallback and actual report routing with synthetic DOCX."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from threading import Event, Lock
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from backend.app.change_analysis.semantic_provider import ModelError, SemanticModel
from backend.app.change_analysis.llm_semantic import DEFAULT_REGION_QUESTION, project_answer
from backend.app.demo_runner import run_demo_analysis
from backend.app.pipeline import DocumentInput, run_comparison
from backend.app.schemas.report_validation import validate_report
from backend.shared_demo import create_app
from test.demo_suite.test_web_demo import docx


NUMBERS = ('91/2090/NĐ-CP', '92/2090/NĐ-CP')
BEFORE = ('1. Cơ quan phải báo cáo trong thời hạn 30 ngày.',
          '1. Cơ quan phải lập biên bản khi nhận hồ sơ.')
AFTER = ('1. Cơ quan phải báo cáo trong thời hạn 15 ngày.',
         '1. Cơ quan chỉ lập biên bản khi hồ sơ đầy đủ.')
LIVE = {'POCS_SEMANTIC_MODE': 'live', 'POCS_SEMANTIC_PROVIDER': 'groq',
        'POCS_SEMANTIC_MODEL': 'test-model', 'POCS_SEMANTIC_API_KEY': 'synthetic-test-key'}


FEE_BEFORE = '1. Khách hàng thường xuyên phải nộp phí.'
FEE_AFTER = '1. Khách hàng thường xuyên và bên được ủy quyền phải nộp phí.'
FEE_REVIEW = ('Đối chiếu quy định thu phí của bản cũ để xác định bên được ủy quyền '
              'đã thuộc diện nộp phí hay mới được bổ sung.')


def fee_review_answer():
    return json.dumps(dict(kind='REVIEW', points=[], region_reviews=[dict(index=0, question=FEE_REVIEW)]))


def source_docx():
    bases = [docx(f'Số: {number}', 'Điều 2. Quy định thử nghiệm', text)
             for number, text in zip(NUMBERS, BEFORE)]
    amendment = docx(f'Điều 1. Sửa đổi một số điều của Nghị định số {NUMBERS[0]}',
                     'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”',
                     f'Điều 2. Sửa đổi một số điều của Nghị định số {NUMBERS[1]}',
                     'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[1]}”')
    return bases, amendment


def answer(group, old, new, kind='CONTENT', explanation='Đề xuất thay đổi yêu cầu đối với chủ thể trong đoạn.',
           context=(), **fields):
    return json.dumps({'kind': kind, 'points': [{'group': group, 'old': old, 'new': new,
                                               'explanation': explanation, 'context_indices': list(context), **fields}]})


class SemanticTests(unittest.TestCase):
    def compare(self, before, *commands, mode=None):
        with TemporaryDirectory() as directory:
            directory = Path(directory)
            sources = [DocumentInput('v1', 'BASE', 'v1.docx', directory / 'v1.docx'),
                       DocumentInput('s', 'AMENDMENT', 's.docx', directory / 's.docx')]
            sources[0].path.write_bytes(docx(f'Số: {NUMBERS[0]}', 'Điều 2. Quy định thử nghiệm', *before))
            sources[1].path.write_bytes(docx(f'Điều 1. Sửa đổi một số điều của Nghị định số {NUMBERS[0]}', *commands))

            def runner(parsed, key, deadline):
                return run_demo_analysis(parsed, key, deadline, expected_base_number=NUMBERS[0],
                                         semantic_model=mode)

            report = run_comparison(sources, str(uuid4()), analysis_runner=runner)
            validate_report(report)
            self.assertFalse(report['errors'], report)
            return report

    def test_batch_budget_prioritizes_distinct_amendments(self):
        # Simulate two structural batches per amendment, while allowing only two calls.
        from backend.app.change_analysis import llm_semantic
        original = llm_semantic.plan_batches
        calls = []
        def duplicate_batches(*args, **kwargs):
            parts = list(original(*args, **kwargs))
            yield from parts
            yield from parts
        def request(_prompt, payload, _deadline, **_kwargs):
            calls.append(payload['locator'])
            return json.dumps({'kind':'REVIEW', 'points':[]})
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_CALLS':'2', 'POCS_SEMANTIC_MAX_RETRIES':'0', 'POCS_SEMANTIC_WORKERS':'1'})
        with patch.object(llm_semantic, 'plan_batches', side_effect=duplicate_batches), patch.object(SemanticModel, 'request', side_effect=request):
            report = self.compare(['1. Cơ quan phải báo cáo trong thời hạn 30 ngày.', '2. Người nộp phải nộp hồ sơ.'],
                'Sửa đổi khoản 1 Điều 2 như sau:', '“1. Cơ quan phải báo cáo trong thời hạn 15 ngày.”',
                'Sửa đổi khoản 2 Điều 2 như sau:', '“2. Người nộp phải nộp hồ sơ trực tuyến.”', mode=model)
        self.assertEqual(calls, ['Điều 2 / khoản 1', 'Điều 2 / khoản 2'])
        self.assertTrue(all(row['text_diff'] is not None for row in report['results']))

    def test_batch_budget_runs_more_than_eight_and_preserves_partial_results(self):
        before = [f'{n}. Cơ quan phải báo cáo trong thời hạn 30 ngày.' for n in range(1, 13)]
        commands = [part for n in range(1, 13) for part in (
            f'Sửa đổi khoản {n} Điều 2 như sau:',
            f'“{n}. Cơ quan phải báo cáo trong thời hạn 15 ngày.”')]
        lock = Lock()
        active = peak = 0
        calls = []

        def request(_prompt, payload, _deadline, **_kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                calls.append(payload['locator'])
            try:
                sleep(0.02)
                if payload['locator'] == 'Điều 2 / khoản 3':
                    raise ModelError('LLM_TIMEOUT')
                return answer('TIME_QUANTITY', '30 ngày', '15 ngày')
            finally:
                with lock:
                    active -= 1

        for cap in (12, 10):
            with self.subTest(cap=cap):
                calls.clear()
                peak = 0
                model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_CALLS': str(cap),
                                                     'POCS_SEMANTIC_WORKERS': '3'})
                with patch.object(SemanticModel, 'request', side_effect=request):
                    report = self.compare(before, *commands, mode=model)
                self.assertEqual(len(calls), cap)
                self.assertGreaterEqual(peak, 2)
                self.assertLessEqual(peak, 3)
                self.assertEqual(len(report['results']), 12)
                self.assertTrue(all(row['text_diff'] is not None for row in report['results']))
                codes = [w['code'] for w in report['warnings']]
                self.assertEqual(codes.count('LLM_LIVE_RESULT'), cap - 1)
                self.assertEqual(codes.count('LLM_TIMEOUT'), 1)
                self.assertEqual(codes.count('LLM_BUDGET_EXHAUSTED'), 12 - cap)
                self.assertEqual([row['amendment']['target_locator'] for row in report['results']],
                                 [f'Điều 2 / khoản {n}' for n in range(1, 13)])

    def test_progress_is_scoped_to_active_comparison_and_removed_after_completion(self):
        bases, s = source_docx()
        started, release = Event(), Event()
        token = uuid4().hex
        app = create_app(settings=LIVE)

        def request(*_, **_kwargs):
            started.set()
            if not release.wait(10):
                raise ModelError('LLM_TIMEOUT')
            return answer('TIME_QUANTITY', '30 ngày', '15 ngày')

        with TestClient(app) as client, patch.object(SemanticModel, 'request', side_effect=request):
            with ThreadPoolExecutor(max_workers=1) as executor:
                pending = executor.submit(client.post, '/api/compare',
                                          files={'doc_v1': ('v1.docx', bases[0]), 'doc_s': ('s.docx', s)},
                                          headers={'X-POCS-Progress-ID': token})
                try:
                    self.assertTrue(started.wait(10))
                    progress = client.get(f'/api/demo/semantic-progress/{token}').json()
                    self.assertEqual(progress, {'phase': 'SEMANTIC', 'eligible': 1, 'scheduled': 1,
                                                'finished': 0, 'verified': 0})
                    self.assertEqual(client.get(f'/api/demo/semantic-progress/{uuid4().hex}').json(),
                                     {'phase': 'INACTIVE'})
                finally:
                    release.set()
                response = pending.result(timeout=10)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(client.get(f'/api/demo/semantic-progress/{token}').json(), {'phase': 'INACTIVE'})

    def test_long_added_unit_uses_union_of_source_regions_and_keeps_valid_points(self):
        text = 'Điều 2a. Bổ sung nghĩa vụ ' + ' '.join(f'Người nộp hồ sơ phải lưu tài liệu số {i}.' for i in range(60))
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '0'})

        def reply(_prompt, payload, _deadline, **_kwargs):
            self.assertGreater(len(payload['regions']), 6)
            self.assertTrue(all(len(r['new_text']) <= 280 for r in payload['regions']))
            ids = [r['region_id'] for r in payload['regions']]
            return json.dumps({'kind': 'CONTENT', 'points': [
                {'group': 'RIGHTS_DUTIES_ACTIONS', 'region_ids': ids[:3], 'explanation': 'Đề xuất thứ nhất.', 'context_indices': []},
                {'group': 'RIGHTS_DUTIES_ACTIONS', 'region_ids': ['invented'], 'explanation': 'Sai mã.', 'context_indices': []},
                {'group': 'RIGHTS_DUTIES_ACTIONS', 'region_ids': ids[3:], 'explanation': 'Đề xuất thứ hai.', 'context_indices': []}]})

        with patch.object(SemanticModel, 'request', side_effect=reply):
            report = self.compare([BEFORE[0]], 'Bổ sung Điều 2a vào sau Điều 2:', f'“{text}”', mode=model)
        row, = report['results']
        self.assertGreater(len(row['text_diff']['changes'][0]['new_text']), 320)
        coverage = row['semantic_diff']['coverage']
        self.assertEqual(coverage['unexplained_indices'], [])
        self.assertEqual(len(coverage['points']), 2)
        self.assertIn('UNKNOWN_OR_DUPLICATE_REGION_ID', coverage['rejected_points'][0])
        self.assertEqual(len(row['semantic_diff']['changes'][0]['aspects']), 2)
        self.assertTrue(row['semantic_diff']['needs_review'])
        tampered = deepcopy(report)
        tampered['results'][0]['semantic_diff']['coverage']['regions'][0]['new_start'] += 1
        with self.assertRaisesRegex(ValueError, 'Semantic regions'):
            validate_report(tampered)

    def test_partial_long_region_is_not_complete_and_retry_budget_is_bounded(self):
        text = 'Điều 2a. Bổ sung nghĩa vụ ' + ' '.join(f'Người nộp hồ sơ phải lưu tài liệu số {i}.' for i in range(40))
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_CALLS': '2', 'POCS_SEMANTIC_MAX_RETRIES': '1'})
        attempts = []

        def reply(_prompt, payload, _deadline, **kwargs):
            attempts.append(kwargs['retry_transient'])
            if len(attempts) == 1:
                raise ModelError('LLM_TIMEOUT', 'REQUEST_DEADLINE')
            return json.dumps({'kind': 'CONTENT', 'points': [{'group': 'RIGHTS_DUTIES_ACTIONS',
                'region_ids': [payload['regions'][0]['region_id']], 'explanation': 'Đề xuất một phần.', 'context_indices': []}]})

        with patch.object(SemanticModel, 'request', side_effect=reply):
            report = self.compare([BEFORE[0]], 'Bổ sung Điều 2a vào sau Điều 2:', f'“{text}”', mode=model)
        row, = report['results']
        coverage = row['semantic_diff']['coverage']
        self.assertEqual(attempts, [False, False])
        self.assertEqual(coverage['unexplained_indices'], [0])
        self.assertEqual(coverage['points'][0]['text_diff_indices'], [])
        self.assertEqual(len(coverage['points'][0]['region_ids']), 1)
        self.assertIn('REQUEST_DEADLINE', next(w['message'] for w in report['warnings'] if w['code'] == 'LLM_LIVE_RESULT'))

    def test_region_offsets_preserve_repeated_text_and_independent_long_replacement_parts(self):
        from backend.app.change_analysis.text_diff import semantic_regions
        old, new = 'abc ' * 200, 'new ' * 110
        diff = {'changes': [{'old_start': 11, 'old_end': 11 + len(old), 'old_text': old,
                             'new_start': 17, 'new_end': 17 + len(new), 'new_text': new}]}
        regions = semantic_regions(diff)
        self.assertEqual(''.join(r['old_text'] for r in regions), old)
        self.assertEqual(''.join(r['new_text'] for r in regions), new)
        self.assertEqual(len({r['region_id'] for r in regions}), len(regions))
        for r in regions:
            self.assertEqual(r['old_text'], old[r['old_start'] - 11:r['old_end'] - 11])
            self.assertEqual(r['new_text'], new[r['new_start'] - 17:r['new_end'] - 17])
            self.assertLessEqual(max(len(r['old_text']), len(r['new_text'])), 280)

    def test_compare_structural_batches_and_retry_only_uncovered_ids(self):
        before = ['1. Cơ quan phải báo cáo ngày 10 và ngày 90.',
                  '2. Người nộp gửi hồ sơ như sau:', 'a) Gửi hồ sơ trực tiếp.', 'b) Lưu hồ sơ 05 ngày.']
        after = ['Điều 2. Quy định thử nghiệm', '1. Cơ quan phải báo cáo ngày 20 và ngày 80.',
                 before[1], 'a) Gửi hồ sơ trực tuyến.', 'b) Lưu hồ sơ 15 ngày.']
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_CALLS': '8',
                                             'POCS_SEMANTIC_MAX_RETRIES': '2', 'POCS_SEMANTIC_WORKERS': '1'})
        seen = []

        def reply(_prompt, payload, _deadline, **_kwargs):
            ids = [r['region_id'] for r in payload['regions']]
            seen.append((payload, ids))
            return json.dumps(dict(kind='CONTENT', points=[dict(
                group='TIME_QUANTITY', region_ids=ids[:1] if len(seen) == 1 else ids,
                explanation='Đối chiếu quy định được sửa trong phạm vi nguồn.')]))

        with patch.object(SemanticModel, 'request', side_effect=reply):
            report = self.compare(before, 'Sửa đổi Điều 2 như sau:', f'“{after[0]}', *after[1:-1],
                                  f'{after[-1]}”', mode=model)
        row, = report['results']
        coverage = row['semantic_diff']['coverage']
        self.assertEqual(coverage['unexplained_indices'], [])
        self.assertEqual(len(seen), 4)
        self.assertEqual(seen[0][0]['scope'], ['Điều 2 / khoản 1'])
        self.assertEqual(seen[1][0]['scope'], ['Điều 2 / khoản 2', 'Điều 2 / khoản 2 / điểm a'])
        self.assertEqual(seen[2][0]['scope'], ['Điều 2 / khoản 2', 'Điều 2 / khoản 2 / điểm b'])
        self.assertEqual(seen[3][1], seen[0][1][1:])
        self.assertIn('Cơ quan phải báo cáo', seen[3][0]['before']['quote'])
        self.assertEqual({i for point in coverage['points'] for i in point['text_diff_indices']},
                         set(range(len(row['text_diff']['changes']))))
        self.assertTrue(all('old_start' not in r for payload, _ in seen for r in payload['regions']))

    def test_list_reformatting_keeps_coverage_without_hiding_changed_clause(self):
        before = ['1. Cơ quan phải báo cáo trong thời hạn 30 ngày.',
                  '2. Hồ sơ bao gồm: hợp đồng mua bán, hợp đồng thuê tài sản.']
        after = ['Điều 2. Quy định thử nghiệm', '1. Cơ quan phải báo cáo trong thời hạn 15 ngày.',
                 '2. Hồ sơ bao gồm:', 'a) Hợp đồng mua bán;', 'b) Hợp đồng thuê tài sản.']
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '0'})

        def reply(_prompt, payload, _deadline, **_kwargs):
            wording = any('khoản 2' in label for label in payload['scope'])
            return json.dumps(dict(kind='WORDING' if wording else 'CONTENT', points=[dict(
                group='TIME_QUANTITY', region_ids=[r['region_id'] for r in payload['regions']],
                explanation='Danh sách ở khoản 2 được tách thành các điểm.' if wording
                else 'Thời hạn báo cáo giảm từ 30 ngày xuống 15 ngày.')]))

        with patch.object(SemanticModel, 'request', side_effect=reply):
            report = self.compare(before, 'Sửa đổi Điều 2 như sau:', f'“{after[0]}', *after[1:-1], f'{after[-1]}”',
                                  mode=model)
        row, = report['results']
        semantic = row['semantic_diff']
        self.assertEqual(semantic['coverage']['unexplained_indices'], [])
        self.assertTrue(semantic['changes'][0]['is_meaningful_change'])
        self.assertEqual(len(semantic['changes'][0]['aspects']), 1)
        self.assertEqual(sum('wording_details' in point for point in semantic['coverage']['points']), 1)

        with patch.object(SemanticModel, 'request', side_effect=reply):
            changed = self.compare(before, 'Sửa đổi Điều 2 như sau:', f'“{after[0]}', *after[1:-1],
                                   'b) Hợp đồng vay.”', mode=model)
        coverage = changed['results'][0]['semantic_diff']['coverage']
        self.assertTrue(coverage['unexplained_indices'])
        self.assertFalse(any('wording_details' in point for point in coverage['points']))

    def test_grounded_condition_change_is_distinct_from_wording(self):
        before = '1. Cơ quan phải lập biên bản khi nhận hồ sơ.'
        after = '1. Cơ quan phải lập biên bản khi hồ sơ đầy đủ.'
        reply = answer('CONDITIONS_EXCEPTIONS', 'khi nhận hồ sơ', 'khi hồ sơ đầy đủ')
        with patch.object(SemanticModel, 'request', return_value=reply):
            report = self.compare([before], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{after}”',
                                  mode=SemanticModel.from_settings(LIVE))
        result, = report['results']
        change, = result['semantic_diff']['changes']
        aspect, = change['aspects']
        self.assertTrue(change['is_meaningful_change'])
        self.assertEqual(aspect['field_group'], 'CONDITIONS_EXCEPTIONS')
        self.assertEqual([(e['document_id'], e['quote']) for e in aspect['evidence'][1:]],
                         [('v1', 'khi nhận hồ sơ'), ('s', 'khi hồ sơ đầy đủ')])
        self.assertIsNone(result['scoring'][0]['significance'])

    def test_one_unexplained_fee_region_has_review_question_and_no_score(self):
        with patch.object(SemanticModel, 'request', return_value=fee_review_answer()) as request:
            report = self.compare([FEE_BEFORE], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{FEE_AFTER}”',
                                  mode=SemanticModel.from_settings(LIVE))
        _, payload, _ = request.call_args.args
        self.assertEqual((payload['before']['quote'], payload['after']['quote']), (FEE_BEFORE, FEE_AFTER))
        row, = report['results']
        self.assertEqual(len(row['text_diff']['changes']), 1)
        semantic = row['semantic_diff']
        self.assertEqual(semantic['coverage']['points'], [])
        self.assertEqual(semantic['coverage']['unexplained_indices'], [0])
        self.assertEqual(semantic['coverage']['region_reviews'], [dict(index=0, question=FEE_REVIEW)])
        self.assertEqual(semantic['changes'], [])
        self.assertEqual(row['scoring'], [])
        self.assertIn('LLM_REVIEW_REQUIRED', [w['code'] for w in report['warnings']])

    def test_impact_proposals_do_not_set_rubric_score(self):
        procedure_before = '1. Người nộp phải gửi hồ sơ qua cổng A.'
        procedure_after = '1. Người nộp phải gửi hồ sơ qua cổng B.'
        cases = [
            (FEE_BEFORE, FEE_AFTER, 'RIGHTS_DUTIES_ACTIONS', 'bên được ủy quyền',
             'SUBSTANTIAL_CHANGE', 'SUBSTANTIAL_CHANGE'),
            (BEFORE[0], AFTER[0], 'TIME_QUANTITY', 'Cơ quan',
             'SUBSTANTIAL_CHANGE', 'SUBSTANTIAL_CHANGE'),
            (procedure_before, procedure_after, 'PROCEDURE_AUTHORITY', 'Người nộp',
             'LIMITED_PROCEDURE', 'LIMITED_PROCEDURE'),
            (FEE_BEFORE, FEE_AFTER, 'RIGHTS_DUTIES_ACTIONS', 'Đơn vị tư vấn',
             'SUBSTANTIAL_CHANGE', None),
            (FEE_BEFORE, FEE_AFTER, 'RIGHTS_DUTIES_ACTIONS', 'bên được ủy quyền',
             'CORE_REVERSAL', 'CORE_REVERSAL'),
        ]
        for before, after, group, party, rule, expected_proposal in cases:
            with self.subTest(group=group, party=party, rule=rule):
                reply = answer(group, before, after, affected_party=party, impact_rule=rule,
                               impact_reason=f'Đối chiếu “{before}” với “{after}”.')
                with patch.object(SemanticModel, 'request', return_value=reply):
                    report = self.compare([before], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{after}”',
                                          mode=SemanticModel.from_settings(LIVE))
                row, = report['results']
                aspect, = row['semantic_diff']['changes'][0]['aspects']
                self.assertEqual(aspect['affected_party'], None if party == 'Đơn vị tư vấn' else party)
                self.assertEqual(aspect.get('impact_rule'), expected_proposal)
                self.assertIsNone(row['scoring'][0]['significance'])
                score = row['scoring'][0]
                levels = {'LIMITED_PROCEDURE': 'MEDIUM', 'SUBSTANTIAL_CHANGE': 'HIGH', 'CORE_REVERSAL': 'CRITICAL'}
                self.assertEqual(score.get('proposed_significance'), levels.get(expected_proposal))
                if expected_proposal:
                    self.assertEqual(score['proposal_aspect_ids'], [aspect['aspect_id']])
                self.assertTrue(row['scoring'][0]['needs_review'])

    def test_invented_monetary_penalty_does_not_enter_findings_or_score(self):
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '0'})
        reply = answer('CONSEQUENCES_SANCTIONS', BEFORE[0], AFTER[0],
                       explanation='Cơ quan phát sinh khoản phạt 100 triệu đồng.',
                       affected_party='Cơ quan', impact_rule='SUBSTANTIAL_CHANGE',
                       impact_reason='Bổ sung chế tài 100 triệu đồng.')
        with patch.object(SemanticModel, 'request', return_value=reply):
            report = self.compare([BEFORE[0]], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”', mode=model)
        row, = report['results']
        self.assertFalse(any(score['significance'] for score in row['scoring']))
        self.assertNotIn('100 triệu', json.dumps(row['semantic_diff'], ensure_ascii=False))
        self.assertTrue(any(w['code'] == 'LLM_SOURCE_REJECTED' and
                            'MONETARY_AMOUNT_OUTSIDE_SELECTED_EVIDENCE' in w['message'] for w in report['warnings']))

        reply = answer('TIME_QUANTITY', BEFORE[0], AFTER[0], explanation='Giảm thời hạn báo cáo.',
                       affected_party='Cơ quan', impact_rule='SUBSTANTIAL_CHANGE',
                       impact_reason='Cơ quan phát sinh khoản phạt 100 triệu đồng.')
        with patch.object(SemanticModel, 'request', return_value=reply):
            report = self.compare([BEFORE[0]], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”', mode=model)
        row, = report['results']
        aspect, = row['semantic_diff']['changes'][0]['aspects']
        self.assertIn('Giảm thời hạn báo cáo', aspect['interpretation'])
        self.assertNotIn('impact_rule', aspect)
        self.assertIsNone(row['scoring'][0]['significance'])

    def test_review_keeps_local_deadline_and_question_after_failed_retry(self):
        before, after = BEFORE[0], AFTER[0]
        command = 'Sửa đổi khoản 1 Điều 2 như sau:'
        local = self.compare([before], command, f'“{after}”')['results'][0]['semantic_diff']
        self.assertTrue(local['changes'][0]['is_meaningful_change'])
        question = 'Đối chiếu mốc bắt đầu thời hạn báo cáo.'
        reply = json.dumps(dict(kind='REVIEW', points=[], region_reviews=[dict(index=0, question=question)]))
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '1'})
        with patch.object(SemanticModel, 'request', side_effect=[reply, '{bad json']):
            report = self.compare([before], command, f'“{after}”', mode=model)
        row, = report['results']
        semantic = row['semantic_diff']
        self.assertEqual(semantic['changes'], local['changes'])
        self.assertEqual(semantic['coverage']['points'], [])
        self.assertEqual(semantic['coverage']['region_reviews'], [dict(index=0, question=question)])
        self.assertIn('LLM_REVIEW_REQUIRED', [w['code'] for w in report['warnings']])

    def test_invalid_review_question_does_not_discard_valid_finding(self):
        before = '1. Nộp đúng thởi hạn trong thời hạn 30 ngày.'
        after = '1. Nộp đúng thời hạn trong thời hạn 15 ngày.'
        finding = json.loads(answer('TIME_QUANTITY', '30 ngày', '15 ngày', review_question='x' * 321))
        finding['region_reviews'] = [dict(index=0, question='x' * 321),
                                     dict(index=0, question='Rà soát thay đổi chính tả trong cụm thời hạn.')]
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '0'})
        with patch.object(SemanticModel, 'request', return_value=json.dumps(finding)):
            report = self.compare([before], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{after}”', mode=model)
        row, = report['results']
        semantic = row['semantic_diff']
        self.assertEqual(semantic['coverage']['points'][0]['text_diff_indices'], [1])
        self.assertEqual(semantic['coverage']['region_reviews'], [
            dict(index=0, question='Rà soát thay đổi chính tả trong cụm thời hạn.')])
        self.assertIn('LLM_LIVE_RESULT', [w['code'] for w in report['warnings']])

    def test_review_questions_require_source_citations_and_amounts(self):
        before = '1. Cơ quan phải nộp 100 triệu đồng trong thời hạn 30 ngày.'
        after = '1. Cơ quan phải nộp 100 triệu đồng trong thời hạn 15 ngày.'
        model = SemanticModel.from_settings({**LIVE, 'POCS_SEMANTIC_MAX_RETRIES': '0'})
        cases = [
            ('Kiểm tra Điều 999 về thời hạn nộp.', DEFAULT_REGION_QUESTION),
            ('Đối chiếu mức phí 200 triệu đồng.', DEFAULT_REGION_QUESTION),
            ('Kiểm tra thời hạn nộp 100 triệu đồng tại khoản 1 Điều 2.',
             'Kiểm tra thời hạn nộp 100 triệu đồng tại khoản 1 Điều 2.'),
        ]
        for question, expected in cases:
            with self.subTest(question=question):
                reply = json.dumps(dict(kind='REVIEW', points=[], region_reviews=[dict(index=0, question=question)]))
                with patch.object(SemanticModel, 'request', return_value=reply):
                    report = self.compare([before], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{after}”', mode=model)
                semantic = report['results'][0]['semantic_diff']
                self.assertEqual(semantic['coverage']['region_reviews'], [dict(index=0, question=expected)])

                reply = answer('TIME_QUANTITY', before, after, review_question=question)
                with patch.object(SemanticModel, 'request', return_value=reply):
                    report = self.compare([before], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{after}”', mode=model)
                semantic = report['results'][0]['semantic_diff']
                self.assertEqual(semantic['coverage']['unexplained_indices'], [])
                aspect, = semantic['changes'][0]['aspects']
                self.assertEqual(aspect['review_reason'], expected)

    def test_mock_add_repeal_wording_and_insufficient_source(self):
        mock = SemanticModel.from_settings({'POCS_SEMANTIC_MODE': 'mock'})
        cases = [
            ([BEFORE[0]], ['Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”'], 'AMEND', True, 'LLM_MOCK_RESULT'),
            (['1. Nộp đúng thởi hạn.'], ['Sửa đổi khoản 1 Điều 2 như sau:', '“1. Nộp đúng thời hạn.”'], 'AMEND', False, 'LLM_MOCK_RESULT'),
            ([BEFORE[0]], ['Bổ sung Điều 2a vào sau Điều 2:', '“Điều 2a. Bổ sung nghĩa vụ',
                            '1. Người nộp phải lưu hồ sơ.”'], 'ADD', True, 'LLM_MOCK_RESULT'),
            ([BEFORE[0]], ['Bãi bỏ khoản 1 Điều 2.'], 'REPEAL', True, 'LLM_MOCK_RESULT'),
            ([BEFORE[0]], ['Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.'], 'AMEND', None, 'LLM_DERIVED_UNSUPPORTED'),
        ]
        for before, commands, operation, meaning, code in cases:
            with self.subTest(operation=operation, code=code, meaning=meaning):
                report = self.compare(before, *commands, mode=mock)
                result, = report['results']
                change, = result['semantic_diff']['changes']
                self.assertEqual(result['amendment']['operation'], operation)
                self.assertIs(change['is_meaningful_change'], meaning)
                self.assertIn(code, {w['code'] for w in report['warnings']})
                self.assertTrue(result['scoring'][0]['needs_review'])
                self.assertEqual(result['scoring'][0]['significance'], 'LOW' if meaning is False else None)

    def test_long_explanation_and_optional_score_keep_source_bound_finding(self):
        report_text = 'Đề xuất thay đổi yêu cầu đối với chủ thể trong đoạn. '
        explanation = report_text * 12
        reply = answer('TIME_QUANTITY', '30 ngày', '15 ngày', explanation=explanation,
                       affected_party='Cơ quan', impact_rule='SUBSTANTIAL_CHANGE', impact_reason=report_text * 9)
        with patch.object(SemanticModel, 'request', return_value=reply):
            report = self.compare([BEFORE[0]], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”',
                                  mode=SemanticModel.from_settings(LIVE))
        row, = report['results']
        self.assertEqual(row['semantic_diff']['coverage']['unexplained_indices'], [])
        aspect, = row['semantic_diff']['changes'][0]['aspects']
        self.assertIn(explanation.strip(), aspect['interpretation'])
        self.assertNotIn('impact_rule', aspect)
        self.assertTrue(aspect['needs_review'])

    def test_listed_repeal_accepts_linked_locator_but_rejects_foreign_citation(self):
        for citation, expected in [('khoản 2 Điều 2', 'LLM_LIVE_RESULT'),
                                   ('khoản 99 Điều 2', 'LLM_SOURCE_REJECTED')]:
            with self.subTest(citation=citation):
                def reply(_prompt, payload, _deadline, **_kwargs):
                    return json.dumps({'kind':'CONTENT', 'points':[{'group':'PROCEDURE_AUTHORITY',
                        'region_ids':[region['region_id'] for region in payload['regions']],
                        'explanation':f'Bãi bỏ quy định tại {citation}.'}]})
                with patch.object(SemanticModel, 'request', side_effect=reply):
                    report = self.compare([BEFORE[0], '2. Cơ quan tiếp nhận hồ sơ.'],
                                          'Bãi bỏ khoản 1, 2 Điều 2.', mode=SemanticModel.from_settings(LIVE))
                row = next(row for row in report['results'] if row['amendment']['target_locator'] == 'Điều 2 / khoản 2')
                codes = [w['code'] for w in report['warnings'] if w.get('amendment_id') == row['amendment']['amendment_id']]
                self.assertIn(expected, codes)

    def test_foreign_excerpt_invalid_json_timeout_and_missing_configuration_keep_diff(self):
        cases = [
            (answer('TIME_QUANTITY', '99 ngày', '15 ngày'), 'LLM_SOURCE_REJECTED'),
            (answer('TIME_QUANTITY', 'Cơ quan', 'phải báo cáo'), 'LLM_SOURCE_REJECTED'),
            ('{malformed', 'LLM_INVALID_RESPONSE'),
            (answer('TIME_QUANTITY', '30 ngày', '15 ngày', context=[99]), 'LLM_SOURCE_REJECTED'),
            (answer('TIME_QUANTITY', '30 ngày', '15 ngày', explanation='Áp dụng Điều 999.'), 'LLM_SOURCE_REJECTED'),
            (ModelError('LLM_TIMEOUT'), 'LLM_TIMEOUT'),
        ]
        for reply, expected in cases:
            with self.subTest(expected=expected), patch.object(SemanticModel, 'request',
                    return_value=reply, side_effect=reply if isinstance(reply, Exception) else None):
                report = self.compare([BEFORE[0]], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”',
                                      mode=SemanticModel.from_settings(LIVE))
                self.assertIn(expected, [w['code'] for w in report['warnings']])
                self.assertIsNotNone(report['results'][0]['text_diff'])
                self.assertTrue(report['results'][0]['semantic_diff']['needs_review'])
        missing = self.compare([BEFORE[0]], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”',
                               mode=SemanticModel.from_settings({'POCS_SEMANTIC_MODE': 'live'}))
        self.assertIn('LLM_CONFIG_MISSING', [w['code'] for w in missing['warnings']])
        self.assertIsNotNone(missing['results'][0]['text_diff'])

    def test_missing_old_clause_does_not_call_model(self):
        with patch.object(SemanticModel, 'request') as request:
            report = self.compare([FEE_BEFORE], 'Sửa đổi khoản 2 Điều 2 như sau:',
                                  f'“{FEE_AFTER.replace("1.", "2.", 1)}”',
                                  mode=SemanticModel.from_settings(LIVE))
        request.assert_not_called()
        row, = report['results']
        self.assertIsNone(row['amendment']['before_text'])
        self.assertIsNone(row['text_diff'])
        self.assertIsNone(row['scoring'])
        self.assertIn('LLM_NEEDS_SOURCE', [w['code'] for w in report['warnings']])

    def test_partial_content_mapping_and_mixed_wording_never_scores_low(self):
        before = '1. Nộp đúng thởi hạn trong thời hạn 30 ngày.'
        after = '1. Nộp đúng thời hạn trong thời hạn 15 ngày.'
        cases = [(False, answer('TIME_QUANTITY', '30 ngày', '15 ngày')),
                 (True, answer('TIME_QUANTITY', 'thởi hạn', 'thời hạn trong', 'WORDING')),
                 (True, answer('TIME_QUANTITY', before, after, 'WORDING'))]
        for wording, response in cases:
            with self.subTest(response=response), patch.object(SemanticModel, 'request', return_value=response):
                report = self.compare([before], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{after}”',
                                      mode=SemanticModel.from_settings(LIVE))
                row, = report['results']
                semantic = row['semantic_diff']
                self.assertTrue(semantic['coverage']['unexplained_indices'])
                self.assertEqual(bool(semantic['coverage']['points']), not wording)
                self.assertIs(semantic['changes'][0]['is_meaningful_change'], None if wording else True)
                self.assertIsNone(row['scoring'][0]['significance'])

    def test_verified_deadline_overrides_wrong_wording_classification(self):
        response = answer('TIME_QUANTITY', BEFORE[0], AFTER[0], 'WORDING')
        with patch.object(SemanticModel, 'request', return_value=response):
            report = self.compare([BEFORE[0]], 'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”',
                                  mode=SemanticModel.from_settings(LIVE))
        row, = report['results']
        change, = row['semantic_diff']['changes']
        self.assertTrue(change['is_meaningful_change'])
        self.assertIn('rút ngắn', change['diff_details'])
        self.assertEqual(row['semantic_diff']['coverage']['unexplained_indices'], [])
        self.assertIsNone(row['scoring'][0]['significance'])

    def test_explanation_preserves_verified_context_reference(self):
        from backend.app.change_analysis.text_diff import compute_text_diff

        def evidence(doc, text):
            return dict(document_id=doc, source_refs=['block:1'], quote=text)

        old, new = evidence('v1', BEFORE[0]), evidence('s', AFTER[0])
        context = evidence('ref_1', 'Hồ sơ định kỳ được gửi đến cơ quan tiếp nhận.')
        documents = {ref['document_id']: {'blocks': [dict(source_ref='block:1', text=ref['quote'])]}
                     for ref in (old, new, context)}
        item = dict(amendment_id='amend:test', operation='AMEND', before_text=BEFORE[0], after_text=AFTER[0],
                    instruction=new, target_locator='Điều 2 / khoản 1', review_reason='', context={'references': []})
        text = 'Chủ thể có ít thời gian hơn để gửi hồ sơ định kỳ đã nêu.'
        result = project_answer(answer('TIME_QUANTITY', '30 ngày', '15 ngày', explanation=text, context=[0]),
                                item, compute_text_diff(item), (old, new), documents, [context])
        aspect, = result['changes'][0]['aspects']
        self.assertIn(text, aspect['interpretation'])
        self.assertIn(context, aspect['evidence'])
        self.assertEqual(result['coverage']['unexplained_indices'], [])

    def test_two_targets_get_separate_prompts_and_keep_first_report_after_provider_error(self):
        bases, s = source_docx()
        seen = []

        def fake_request(_model, _instruction, payload, _deadline, **_kwargs):
            if 'claims' in payload:
                return json.dumps({'claim_ids': [claim['claim_id'] for claim in payload['claims'][:payload['limit']]]})
            seen.append(payload)
            current = NUMBERS[0] in payload['instruction']['quote'] or BEFORE[0] == payload['before']['quote']
            if current:
                return answer('TIME_QUANTITY', '30 ngày', '15 ngày')
            raise ModelError('LLM_RATE_LIMITED')

        with TemporaryDirectory() as runtime, patch('backend.shared_demo.load_catalog', return_value=[]), patch.object(
                SemanticModel, 'request', autospec=True, side_effect=fake_request), TestClient(
                create_app(settings=LIVE, runtime=Path(runtime))) as client:
            data = client.post('/api/demo/analyses', files={'doc_s': ('s.docx', s)}).json()
            url = '/api/demo/analyses/' + data['analysis_id'] + '/targets/'
            for index, number in enumerate(NUMBERS):
                reply = client.post(url + quote(number, safe=''), files={'doc_s': ('s.docx', s),
                                    'doc_v1': (f'v1-{index}.docx', bases[index])})
                self.assertEqual(reply.status_code, 200, reply.text)
            direct = reply.json()['direct_conclusion']
            claim = direct['conclusion']['statements'][0]
            comparison = next(t['report']['comparison_id'] for t in reply.json()['targets'] if t['target_id'] == claim['target_id'])
            review_url = '/api/demo/analyses/' + data['analysis_id'] + '/review-decisions'
            decision = dict(claim_id=claim['claim_id'], comparison_id=comparison, status='AGREE')
            agreed = client.patch(review_url, json=decision)
            self.assertEqual(agreed.status_code, 200)
            self.assertEqual(agreed.json()['review_decisions'][claim['claim_id']], 'AGREE')
            self.assertEqual(client.patch(review_url, json={**decision, 'comparison_id': 'stale'}).status_code, 409)
            report_url = '/api/demo/analyses/' + data['analysis_id']
            self.assertEqual(client.get(report_url).json()['review_decisions'][claim['claim_id']], 'AGREE')
            exported = client.get(report_url + '/report.docx')
            self.assertEqual(exported.status_code, 200)
            self.assertTrue(exported.content.startswith(b'PK'))
            rejected = client.patch(review_url, json={**decision, 'status': 'REJECT'})
            self.assertEqual(rejected.json()['review_decisions'][claim['claim_id']], 'REJECT')
            cleared = client.patch(review_url, json={**decision, 'status': 'PENDING'})
            self.assertNotIn(claim['claim_id'], cleared.json()['review_decisions'])
            first, second = (row['report'] for row in reply.json()['targets'])
        self.assertEqual([p['before']['quote'] for p in seen], list(BEFORE))
        self.assertNotIn(AFTER[1], json.dumps(seen[0], ensure_ascii=False))
        self.assertNotIn(AFTER[0], json.dumps(seen[1], ensure_ascii=False))
        self.assertIn('LLM_LIVE_RESULT', [w['code'] for w in first['warnings']])
        self.assertIn('LLM_RATE_LIMITED', [w['code'] for w in second['warnings']])
        self.assertIsNotNone(second['results'][-1]['text_diff'])
        direct = reply.json()['direct_conclusion']
        self.assertEqual(direct['statistics']['targets_with_diff'], 2)
        self.assertEqual(direct['statistics']['semantic_full'], 1)
        self.assertEqual(direct['conclusion']['state'], 'SUMMARIZED')
        self.assertEqual({claim['target_id'] for claim in direct['conclusion']['statements']}, {NUMBERS[0]})
        self.assertNotIn(LIVE['POCS_SEMANTIC_API_KEY'], reply.text)

    def test_post_comparison_summaries_share_deadline_and_keep_saved_results(self):
        bases, source = source_docx()
        clock = [monotonic()]
        deadlines = []

        def fake_request(_model, _instruction, payload, deadline, **_kwargs):
            if 'claims' in payload:
                deadlines.append(deadline)
                # The per-target selection consumes the entire shared summary budget.
                clock[0] = deadline
                return json.dumps({'claim_ids': [payload['claims'][0]['claim_id']]})
            if NUMBERS[0] in payload['instruction']['quote'] or BEFORE[0] == payload['before']['quote']:
                return answer('TIME_QUANTITY', '30 ngày', '15 ngày')
            return answer('CONDITIONS_EXCEPTIONS', BEFORE[1], AFTER[1])

        with TemporaryDirectory() as runtime, patch('backend.shared_demo.load_catalog', return_value=[]), patch(
                'backend.s_analysis_api.monotonic', side_effect=lambda: clock[0]), patch(
                'backend.app.change_analysis.direct_conclusion.monotonic', side_effect=lambda: clock[0]), patch.object(
                SemanticModel, 'request', autospec=True, side_effect=fake_request), TestClient(
                create_app(settings=LIVE, runtime=Path(runtime))) as client:
            data = client.post('/api/demo/analyses', files={'doc_s': ('s.docx', source)}).json()
            url = '/api/demo/analyses/' + data['analysis_id']
            for index, number in enumerate(NUMBERS):
                started = clock[0]
                reply = client.post(url + '/targets/' + quote(number, safe=''), files={
                    'doc_s': ('s.docx', source), 'doc_v1': (f'v1-{index}.docx', bases[index])})
                self.assertEqual(reply.status_code, 200, reply.text)
                self.assertLessEqual(deadlines[-1], started + 20)
            final = reply.json()
            self.assertEqual(client.get(url).json(), final)
        self.assertEqual(len(deadlines), 2)
        self.assertEqual(final['coverage']['targets_with_diff'], 2)
        direct = final['direct_conclusion']
        self.assertEqual(direct['conclusion']['state'], 'FALLBACK')
        self.assertEqual(direct['conclusion']['issue'], 'LLM_BUDGET_EXHAUSTED')
        self.assertEqual(direct['conclusion']['claim_count'], 2)
        self.assertEqual({claim['target_id'] for claim in direct['conclusion']['statements']}, set(NUMBERS))

    def test_transport_caps_and_errors_retry_only_once_and_emit_no_provider_body(self):
        model = SemanticModel.from_settings(LIVE)
        self.assertNotIn(LIVE['POCS_SEMANTIC_API_KEY'], repr(model))
        # A provider that reports itself unavailable gets one more try; a refusal gets none.
        for status, code, attempts in [(429, 'LLM_RATE_LIMITED', 1), (503, 'LLM_PROVIDER_ERROR', 2),
                                       (500, 'LLM_PROVIDER_ERROR', 2), (401, 'LLM_ACCESS_DENIED', 1)]:
            requests = []

            def handler(request):
                requests.append(request)
                self.assertEqual(json.loads(request.content)['max_completion_tokens'], model.output_tokens)
                return httpx.Response(status, text='provider-secret-body')

            with self.assertRaisesRegex(ModelError, '^' + code + '$'):
                model.request('test', {}, monotonic() + 2, transport=httpx.MockTransport(handler))
            self.assertEqual(len(requests), attempts)
        answers = [httpx.Response(503, text='provider-secret-body'),
                   httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
                                                          'message': {'content': '{"ok":true}'}}]})]
        self.assertEqual(model.request('test', {}, monotonic() + 2, transport=httpx.MockTransport(
            lambda _: answers.pop(0))), '{"ok":true}')
        self.assertEqual(answers, [])
        with self.assertRaisesRegex(ModelError, 'LLM_INPUT_LIMIT'):
            model.request('test', {'text': 'đ' * 10000}, monotonic() + 1)
        with self.assertRaisesRegex(ModelError, 'LLM_OUTPUT_LIMIT'):
            model.request('test', {}, monotonic() + 1, transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={'choices': [{'finish_reason': 'length'}]})))

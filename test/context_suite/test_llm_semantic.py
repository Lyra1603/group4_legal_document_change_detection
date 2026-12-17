"""Semantic model contract, fallback and actual report routing with synthetic DOCX."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from backend.app.change_analysis.semantic_provider import ModelError, SemanticModel
from backend.app.change_analysis.llm_semantic import project_answer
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
LIVE = {'HCI_SEMANTIC_MODE': 'live', 'HCI_SEMANTIC_PROVIDER': 'groq',
        'HCI_SEMANTIC_MODEL': 'test-model', 'HCI_SEMANTIC_API_KEY': 'synthetic-test-key'}


def source_docx():
    bases = [docx(f'Số: {number}', 'Điều 2. Quy định thử nghiệm', text)
             for number, text in zip(NUMBERS, BEFORE)]
    amendment = docx(f'Điều 1. Sửa đổi một số điều của Nghị định số {NUMBERS[0]}',
                     'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[0]}”',
                     f'Điều 2. Sửa đổi một số điều của Nghị định số {NUMBERS[1]}',
                     'Sửa đổi khoản 1 Điều 2 như sau:', f'“{AFTER[1]}”')
    return bases, amendment


def answer(group, old, new, kind='CONTENT', explanation='Đề xuất thay đổi yêu cầu đối với chủ thể trong đoạn.', context=()):
    return json.dumps({'kind': kind, 'points': [{'group': group, 'old': old, 'new': new,
                                               'explanation': explanation, 'context_indices': list(context)}]})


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

    def test_mock_add_repeal_wording_and_insufficient_source(self):
        mock = SemanticModel.from_settings({'HCI_SEMANTIC_MODE': 'mock'})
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
                               mode=SemanticModel.from_settings({'HCI_SEMANTIC_MODE': 'live'}))
        self.assertIn('LLM_CONFIG_MISSING', [w['code'] for w in missing['warnings']])
        self.assertIsNotNone(missing['results'][0]['text_diff'])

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
                    instruction=new, review_reason='', context={'references': []})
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

        def fake_request(_model, _instruction, payload, _deadline):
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
            first, second = (row['report'] for row in reply.json()['targets'])
        self.assertEqual([p['before']['quote'] for p in seen], list(BEFORE))
        self.assertNotIn(AFTER[1], json.dumps(seen[0], ensure_ascii=False))
        self.assertNotIn(AFTER[0], json.dumps(seen[1], ensure_ascii=False))
        self.assertIn('LLM_LIVE_RESULT', [w['code'] for w in first['warnings']])
        self.assertIn('LLM_RATE_LIMITED', [w['code'] for w in second['warnings']])
        self.assertIsNotNone(second['results'][-1]['text_diff'])
        self.assertNotIn(LIVE['HCI_SEMANTIC_API_KEY'], reply.text)

    def test_transport_caps_and_errors_do_not_retry_or_emit_provider_body(self):
        model = SemanticModel.from_settings(LIVE)
        self.assertNotIn(LIVE['HCI_SEMANTIC_API_KEY'], repr(model))
        for status, code in [(429, 'LLM_RATE_LIMITED'), (503, 'LLM_PROVIDER_ERROR'), (401, 'LLM_ACCESS_DENIED')]:
            requests = []

            def handler(request):
                requests.append(request)
                self.assertEqual(json.loads(request.content)['max_completion_tokens'], model.output_tokens)
                return httpx.Response(status, text='provider-secret-body')

            with self.assertRaisesRegex(ModelError, '^' + code + '$'):
                model.request('test', {}, monotonic() + 1, transport=httpx.MockTransport(handler))
            self.assertEqual(len(requests), 1)
        with self.assertRaisesRegex(ModelError, 'LLM_INPUT_LIMIT'):
            model.request('test', {'text': 'đ' * 10000}, monotonic() + 1)
        with self.assertRaisesRegex(ModelError, 'LLM_OUTPUT_LIMIT'):
            model.request('test', {}, monotonic() + 1, transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={'choices': [{'finish_reason': 'length'}]})))

"""Regression checks for bounded, source-linked direct conclusion selection."""
import json
import unittest
from time import monotonic
from unittest.mock import patch

from backend.app.change_analysis.direct_conclusion import _select, conclude_s
from backend.app.change_analysis.semantic_provider import SemanticModel


def claim(target, index, text='A supported change.'):
    return dict(claim_id=f'{target}:{index}', target_id=target, locator=f'Điều {index}',
                group='TIME_QUANTITY', text=text, significance=None, needs_review=True)


class DirectConclusionTests(unittest.TestCase):
    def test_batch_limits_and_final_selection(self):
        claims = [claim('V1', index, 'x' * 200) for index in range(15)]
        model = SemanticModel(mode='LLM_LIVE', input_bytes=2500)
        calls = []

        def request(prompt, payload, deadline, **kwargs):
            size = len((prompt + json.dumps(payload, ensure_ascii=False, separators=(',', ':'))).encode())
            self.assertLessEqual(size, model.input_bytes)
            calls.append(payload)
            return json.dumps({'claim_ids': [item['claim_id'] for item in payload['claims'][:2]]})

        with patch.object(SemanticModel, 'request', side_effect=request):
            result = _select(claims, model, 4, monotonic() + 10, None)
        self.assertEqual(result['state'], 'SUMMARIZED')
        self.assertGreater(len(calls), 1)
        self.assertEqual(result['claim_count'], 15)
        self.assertTrue(all(item in claims for item in result['statements']))

    def test_unknown_id_or_missing_target_falls_back(self):
        claims = [claim('V1', 1), claim('V2', 1)]
        model = SemanticModel(mode='LLM_LIVE')
        for ids in (['999'], ['1'], ['1', '1']):
            with self.subTest(ids=ids), patch.object(SemanticModel, 'request', return_value=json.dumps({'claim_ids': ids})):
                result = _select(claims, model, 4, monotonic() + 10, None)
            self.assertEqual(result['state'], 'FALLBACK')
            self.assertEqual(result['statements'], claims)

    def test_expired_budget_uses_local_selection_without_request(self):
        claims = [claim('V1', 1), claim('V2', 1)]
        model = SemanticModel(mode='LLM_LIVE')
        with patch.object(SemanticModel, 'request') as request:
            result = _select(claims, model, 4, monotonic() - 1, None)
        request.assert_not_called()
        self.assertEqual(result['state'], 'FALLBACK')
        self.assertEqual(result['issue'], 'LLM_BUDGET_EXHAUSTED')
        self.assertEqual(result['statements'], claims)

    def test_s_count_includes_all_eligible_claims_not_only_shortlist(self):
        first = _select([claim('V1', index) for index in range(16)], None, 4, monotonic() + 10, None)
        second = _select([claim('V2', index) for index in range(12)], None, 4, monotonic() + 10, None)
        one = conclude_s([first], deadline=monotonic() + 10)
        both = conclude_s([first, second], deadline=monotonic() + 10)
        self.assertEqual((one['claim_count'], one['candidate_count']), (16, 16))
        self.assertEqual((both['claim_count'], both['candidate_count']), (28, 8))
        self.assertEqual(len(both['statements']), 8)
        self.assertEqual({item['target_id'] for item in both['statements']}, {'V1', 'V2'})
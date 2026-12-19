"""Bounded V1/B retrieval is independent of legal-impact inference."""
from copy import deepcopy
from types import SimpleNamespace as NS
import unittest

from backend.app.context.lightrag_client import RetrievalError
from backend.app.context.semantic_neighbors import find_semantic_neighbors


class SemanticBTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.base = '99/2022/NĐ-CP'
        self.comparison = dict(
            source_bindings={'v1': {'content_sha256': 'v1'}, 's': {'content_sha256': 's'}},
            report={'comparison_id': 'current', 'results': [
                {'text_diff': {'status': 'SUCCESS'}, 'amendment': {
                    'amendment_id': 'one', 'target_locator': 'Điều 6 / khoản 1',
                    'before_text': 'Thời điểm ghi vào Sổ địa chính.',
                    'after_text': 'Chỉ có trong S', 'evidence': [
                        {'document_id': 'v1', 'quote': 'Thời điểm ghi vào Sổ địa chính.',
                         'source_refs': ['block:1']}],
                }},
            ]},
        )
        self.rows = [self.row('V1', self.base, 'v1'), self.row('S', '18/2026/NĐ-CP', 's'),
                     self.row('V1-variant', self.base, 'new'),
                     self.row('B', '21/2021/NĐ-CP', 'b'), self.row('B', '21/2021/NĐ-CP', 'b')]
        self.reader = NS(binding={'snapshot_id': 'bound'},
                         nodes={'V1': {'number': self.base}},
                         registry=NS(chunks={'one': NS(document_id='V1', version='v1')}),
                         search=self.search)
        self.graph = NS(incident={'V1': [{'relation': 'SEMANTIC', 'source_id': 'B', 'target_id': 'V1'}]})

    @staticmethod
    def row(identifier, number, version):
        return dict(document_id=identifier, number=number, version=version, evidence_id=identifier,
                    source_refs=['block:1'], quote='Đoạn nguồn kiểm tra.')

    def search(self, query, *, node_id, deadline):
        self.calls.append((query, node_id, deadline))
        return {'evidence': self.rows}

    def test_b_does_not_replace_report_evidence_or_trigger_legal_conclusion(self):
        original = deepcopy(self.comparison)
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph)
        self.assertEqual(result['state'], 'CANDIDATES')
        self.assertFalse(result['legal_impact_confirmed'])
        self.assertEqual(result['relevance_status'], 'NOT_ASSESSED')
        self.assertEqual(self.comparison, original)
        self.assertEqual([x['document_id'] for x in result['candidates']], ['B'])
        self.assertTrue(result['candidates'][0]['curated_semantic_edge'])
        query, node, _ = self.calls[0]
        self.assertEqual(node, 'V1')
        self.assertIn('Sổ địa chính', query)
        self.assertNotIn('Chỉ có trong S', query)

    def test_unbound_v1_or_no_v1_source_does_not_make_provider_request(self):
        self.reader.registry.chunks = {}
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph)
        self.assertEqual(result['issue'], 'V1_OUTSIDE_INDEX_SCOPE')
        self.reader.registry.chunks = {'one': NS(document_id='V1', version='v1')}
        self.comparison['report']['results'][0]['amendment']['evidence'] = []
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph)
        self.assertEqual(result['issue'], 'V1_CHANGED_SOURCE_REQUIRED')
        self.assertEqual(self.calls, [])

    def test_empty_scope_is_not_no_impact_and_unavailability_is_retryable(self):
        self.rows = self.rows[:3]
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph)
        self.assertEqual(result['state'], 'NO_CANDIDATE')
        self.assertFalse(result['legal_impact_confirmed'])

        def unavailable(*args, **kwargs):
            raise RetrievalError('CORPUS_SNAPSHOT_MISMATCH')
        self.reader.search = unavailable
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph)
        self.assertEqual(result['state'], 'UNAVAILABLE')
        self.assertEqual(result['candidates'], [])

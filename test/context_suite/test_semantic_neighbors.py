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
        self.graph = NS(
            nodes={'V1': {'number': self.base, 'version': {'snapshot_sha256': 'v1'}},
                   'B': {'number': '21/2021/ND-CP'}},
            incident={'V1': [{'id':'graph-edge', 'relation':'SEMANTIC', 'source_id':'B', 'target_id':'V1',
                              'evidence':[{'document_id':'B', 'quote':'Nguồn B', 'source_refs':['block:3']},
                                          {'document_id':'V1', 'version_sha256':'v1',
                                           'quote':'Thời điểm ghi vào Sổ địa chính.', 'source_refs':['block:1']}]}]},
        )

    @staticmethod
    def row(identifier, number, version):
        return dict(document_id=identifier, number=number, version=version, evidence_id=identifier,
                    source_refs=['block:1'], quote='Đoạn nguồn kiểm tra.')

    def search(self, query, *, node_id, deadline):
        self.calls.append((query, node_id, deadline))
        return {'evidence': self.rows}

    def test_manifest_query_requires_matching_snapshot_and_document_hash(self):
        self.graph.corpus_binding = {'snapshot_id': 'bound'}
        self.graph.nodes['B']['version'] = {'snapshot_sha256': 'b'}
        evidence = {k: v for k, v in self.rows[3].items() if k not in ('number', 'evidence_id')}
        response = dict(corpus_snapshot_id='bound', snapshot_id='index', evidence=[evidence])

        def search():
            return find_semantic_neighbors(None, self.base, self.comparison, self.graph,
                                           corpus_query=lambda query, deadline: response)

        result = search()
        self.assertEqual(result['state'], 'CANDIDATES')
        self.assertEqual(result['candidates'][0]['number'], self.graph.nodes['B']['number'])
        self.assertFalse(result['legal_impact_confirmed'])
        evidence['version'] = 'stale'
        self.assertEqual(search()['state'], 'NO_CANDIDATE')
        response['corpus_snapshot_id'] = 'stale'
        self.assertEqual(search()['issue'], 'CORPUS_SNAPSHOT_MISMATCH')

    def test_b_does_not_replace_report_evidence_or_trigger_legal_conclusion(self):
        original = deepcopy(self.comparison)
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph)
        self.assertEqual(result['state'], 'CANDIDATES')
        self.assertFalse(result['legal_impact_confirmed'])
        self.assertEqual(result['relevance_status'], 'NOT_ASSESSED')
        self.assertEqual(self.comparison, original)
        self.assertEqual([x['document_id'] for x in result['candidates']], ['B'])
        self.assertEqual([e['id'] for e in result['verified_graph_edges']], ['graph-edge'])
        self.assertNotIn('curated_semantic_edge', result['candidates'][0])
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


    def test_requested_amendment_must_match_and_graph_only_is_a_distinct_result(self):
        found = find_semantic_neighbors(None, self.base, self.comparison, self.graph, 'one')
        self.assertEqual(found['issue'], 'SEMANTIC_B_INDEX_REQUIRED')
        self.assertEqual([x['id'] for x in found['verified_graph_edges']], ['graph-edge'])
        self.graph.incident['V1'][0]['evidence'][1]['source_refs'] = ['block:999']
        found = find_semantic_neighbors(None, self.base, self.comparison, self.graph, 'one')
        self.assertEqual(found['verified_graph_edges'], [])
        absent = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph, 'other')
        self.assertEqual(absent['issue'], 'V1_CHANGED_SOURCE_REQUIRED')
        self.assertFalse(self.calls)

    def test_add_and_late_change_query(self):
        row = self.comparison['report']['results'][0]
        a = row['amendment']
        a.update(operation='ADD', before_text='', after_text='Quy định mới về lưu trữ hồ sơ.')
        result = find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph, 'one')
        self.assertEqual(result['state'], 'CANDIDATES')
        self.assertIn('lưu trữ hồ sơ', self.calls[-1][0])
        self.assertEqual(result['search_scope'], 'SELECTED_AMENDMENT')
        a.update(operation='AMEND', before_text='x ' * 300 + 'Thời điểm đăng ký', after_text='x ' * 300 + 'Thời điểm tiếp nhận')
        row['text_diff']['changes'] = [dict(old_start=610, old_end=len(a['before_text']), old_text='đăng ký')]
        find_semantic_neighbors(self.reader, self.base, self.comparison, self.graph, 'one')
        self.assertIn('đăng ký', self.calls[-1][0])

    def test_explicit_dependency_direction(self):
        edge = self.graph.incident['V1'][0]
        edge.update(directed=True, semantic_basis='EXPLICIT_OPERATIVE_DEPENDENCY')
        result = find_semantic_neighbors(None, self.base, self.comparison, self.graph, 'one')
        self.assertEqual(result['verified_graph_edges'][0]['dependency_role'], 'B_DEPENDS_ON_V1')

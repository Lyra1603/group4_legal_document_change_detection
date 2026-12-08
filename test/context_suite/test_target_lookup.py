"""S-only handoff, source boundaries and bounded retrieval regressions."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.change_analysis.text_diff import compute_text_diff
from backend.app.context.chunk_builder import SourceChunk
from backend.app.context.context_builder import build_retrieval_query
from backend.app.context.lightrag_client import MAX_QUERY_CHARS
from backend.app.context.shared_service import graph_view
from backend.app.context.source_registry import SourceRegistry
from backend.app.document_processing import target_lookup
from backend.app.document_processing.parser.legal_structure_parser import parse_docx
from backend.app.document_processing.target_lookup import discover_targets, load_catalog
from backend.app.pipeline import DocumentInput, ParsedDocument
from backend.demo import SAMPLES
from backend.shared_demo import ROOT, create_app


def sample(case, prefix):
    return next((ROOT / 'data/raw' / case).glob(prefix + '*.docx'))


class SharedTargetLookupTests(unittest.TestCase):
    def test_s_only_selects_known_snapshot_and_runs_existing_compare(self):
        amendment = ROOT / 'data/raw/case_02' / SAMPLES['case_02']['s']
        with TestClient(create_app(settings={})) as client:
            lookup = client.post('/api/demo/targets', files={'doc_s': (amendment.name, amendment.read_bytes())})
            self.assertEqual(lookup.status_code, 200, lookup.text)
            target, = lookup.json()['targets']
            self.assertEqual((target['document_number'], target['status']), ('22/2019/TT-NHNN', 'AUTO_MATCH'))
            candidate, = target['candidates']
            response = client.get('/api/demo/targets/candidates/' + candidate['id'])
            self.assertEqual(response.status_code, 200)
            v1 = (candidate['filename'], response.content)
            verified = client.post('/api/demo/targets/verify-v1', files={'doc_v1': v1},
                                   data={'document_number': target['document_number']})
            self.assertEqual(verified.status_code, 200, verified.text)
            report = client.post('/api/compare', files={'doc_v1': v1, 'doc_s': (amendment.name, amendment.read_bytes())})
            self.assertEqual(report.status_code, 200, report.text)
            self.assertTrue(any(item['text_diff'] for item in report.json()['results']))

    def test_one_s_has_candidate_for_one_target_and_requests_other_base(self):
        amendment = sample('case_10', '08')
        candidate_v1 = sample('case_10', '05')
        fixture_catalog = load_catalog(ROOT, include_civil_corpus=False)
        with patch('backend.shared_demo.load_catalog', return_value=fixture_catalog):
            with TestClient(create_app(settings={})) as client:
                lookup = client.post('/api/demo/targets', files={'doc_s': (amendment.name, amendment.read_bytes())})
                self.assertEqual(lookup.status_code, 200, lookup.text)
                targets = {item['document_number']: item for item in lookup.json()['targets']}
                self.assertEqual(set(targets), {'05/2011/TT-BTP', '22/2010/TT-BTP'})
                self.assertEqual(targets['05/2011/TT-BTP']['status'], 'NEEDS_CONFIRMATION')
                self.assertTrue(targets['05/2011/TT-BTP']['candidates'])
                self.assertEqual(targets['22/2010/TT-BTP']['status'], 'NEEDS_V1')
                self.assertTrue(targets['22/2010/TT-BTP']['instructions'])
                mismatched = client.post('/api/demo/targets/verify-v1',
                    files={'doc_v1': (candidate_v1.name, candidate_v1.read_bytes())},
                    data={'document_number': '22/2010/TT-BTP'})
                self.assertEqual(mismatched.status_code, 422)
                self.assertEqual(mismatched.json()['detail']['code'], 'V1_IDENTITY_MISMATCH')
                self.assertEqual(client.get('/api/demo/targets/candidates/unknown').status_code, 404)

    def test_candidate_download_reuses_catalog_and_rechecks_snapshot(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / 'data'
            data.mkdir()
            source = data / 'v1.docx'
            source.write_bytes(b'original')
            v1 = target_lookup.Candidate('22/2019/TT-NHNN', source, target_lookup.file_digest(source),
                                         '', '', '', '')
            with patch('backend.shared_demo.ROOT', root), patch(
                    'backend.shared_demo.load_catalog', return_value=[v1]) as load:
                with TestClient(create_app(settings={})) as client:
                    url = '/api/demo/targets/candidates/' + v1.id
                    self.assertEqual(client.get(url).content, b'original')
                    self.assertEqual(client.get(url).content, b'original')
                    self.assertEqual(load.call_count, 1)
                    (data / 'manifest.csv').write_text('changed', encoding='utf-8')
                    self.assertEqual(client.get(url).content, b'original')
                    self.assertEqual(load.call_count, 2)
                    source.write_bytes(b'changed version')
                    response = client.get(url)
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json()['detail']['code'], 'V1_CANDIDATE_UNAVAILABLE')
                    source.unlink()
                    self.assertEqual(client.get(url).status_code, 404)
                    self.assertEqual(load.call_count, 3)

    def test_two_candidate_versions_never_auto_match(self):
        amendment = ROOT / 'data/raw/case_02' / SAMPLES['case_02']['s']
        parsed = ParsedDocument(DocumentInput('s', 'AMENDMENT', amendment.name, amendment),
                                parse_docx(amendment, document_id='s'), 'DOCX')
        original, = [candidate for candidate in load_catalog(ROOT) if candidate.number == '22/2019/TT-NHNN']
        target, = discover_targets(parsed, [original, replace(original, digest='alternate-snapshot')])['targets']
        self.assertEqual(target['status'], 'NEEDS_CONFIRMATION')
        self.assertEqual(len(target['candidates']), 2)

    def test_extract_document_date_ignores_cited_dates_and_skips_filter_when_missing(self):
        from backend.app.document_processing.target_lookup import extract_document_date
        blocks_with_citation = [
            {'source_ref': 'block:1', 'text': 'CH\u00cdNH PH\u1ee6'},
            {'source_ref': 'block:2', 'text': 'S\u1ed1: 85/2011/N\u0110-CP\tH\u00e0 N\u1ed9i, ng\u00e0y 20 th\u00e1ng 9 n\u0103m 2011'},
            {'source_ref': 'block:3', 'text': 'NGH\u1eca \u0110\u1ecaNH'},
            {'source_ref': 'block:4', 'text': 'S\u1eeda \u0111\u1ed5i, b\u1ed5 sung Ngh\u1ecb \u0111\u1ecbnh s\u1ed1 100/2006/N\u0110-CP ng\u00e0y 21 th\u00e1ng 9 n\u0103m 2006'},
        ]
        self.assertEqual(extract_document_date(blocks_with_citation), '2011-09-20')

        blocks_missing_header_date = [
            {'source_ref': 'block:1', 'text': 'CH\u00cdNH PH\u1ee6'},
            {'source_ref': 'block:2', 'text': 'S\u1ed1: 85/2011/N\u0110-CP'},
            {'source_ref': 'block:3', 'text': 'NGH\u1eca \u0110\u1ecaNH'},
            {'source_ref': 'block:4', 'text': 'S\u1eeda \u0111\u1ed5i, b\u1ed5 sung Ngh\u1ecb \u0111\u1ecbnh s\u1ed1 100/2006/N\u0110-CP ng\u00e0y 21 th\u00e1ng 9 n\u0103m 2006'},
            {'source_ref': 'block:5', 'text': '\u0110i\u1ec1u 1. S\u1eeda \u0111\u1ed5i \u0110i\u1ec1u 1 Ngh\u1ecb \u0111\u1ecbnh s\u1ed1 100/2006/N\u0110-CP.'},
        ]
        self.assertEqual(extract_document_date(blocks_missing_header_date), '')
        parsed = ParsedDocument(
            DocumentInput('s', 'AMENDMENT', '85_2011_ND-CP.docx', ROOT / 'data/raw/case_02' / SAMPLES['case_02']['s']),
            {'source_blocks': blocks_missing_header_date},
            'DOCX',
        )
        original, = [c for c in load_catalog(ROOT) if c.number == '22/2019/TT-NHNN']
        candidate = replace(original, number='100/2006/N\u0110-CP', date='2006-09-21')
        res = discover_targets(parsed, [candidate])
        self.assertEqual(res['amendment_document']['document_date'], '')
        self.assertEqual(res['targets'][0]['status'], 'NEEDS_CONFIRMATION')
        self.assertEqual(len(res['targets'][0]['candidates']), 1)

    def test_single_unverified_candidate_requires_confirmation(self):
        amendment = ROOT / 'data/raw/case_02' / SAMPLES['case_02']['s']
        parsed = ParsedDocument(DocumentInput('s', 'AMENDMENT', amendment.name, amendment),
                                parse_docx(amendment, document_id='s'), 'DOCX')
        original, = [candidate for candidate in load_catalog(ROOT) if candidate.number == '22/2019/TT-NHNN']
        unverified_manifest = replace(
            original,
            digest='unverified-manifest-digest',
            date='2019-11-15',  # Same issuance date cited in S, different unverified bytes.
            origin='MANIFEST',
            version_note='Ban hanh truoc S nhung chua xac minh phien ban.',
        )
        target, = discover_targets(parsed, [unverified_manifest])['targets']
        self.assertEqual(target['status'], 'NEEDS_CONFIRMATION')
        self.assertEqual(len(target['candidates']), 1)

        wrong_date = replace(unverified_manifest, date='2019-01-01')
        target, = discover_targets(parsed, [wrong_date])['targets']
        self.assertEqual(target['status'], 'NEEDS_V1')
        self.assertEqual(target['candidates'], [])


class CivilCorpusTargetLookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lightrag = ROOT / 'data/legal-dataset-study/data/lightrag'
        cls.catalog = load_catalog(ROOT)

    def test_civil_corpus_loads_into_catalog(self):
        self.assertGreater(len(self.catalog), 2600)

    def test_prior_amended_target_requires_confirmation_and_links_18_directives(self):
        amendment = self.lightrag / '152_2024_N\u0110-CP-171896.docx'
        if not amendment.is_file():
            self.skipTest('Civil corpus DOCX not present')
        with TestClient(create_app(settings={})) as client:
            lookup = client.post('/api/demo/targets', files={'doc_s': (amendment.name, amendment.read_bytes())})
            self.assertEqual(lookup.status_code, 200, lookup.text)
            payload = lookup.json()
            targets = {item['document_number']: item for item in payload['targets']}
            self.assertIn('62/2015/N\u0110-CP', targets)
            target = targets['62/2015/N\u0110-CP']
            self.assertEqual(target['status'], 'NEEDS_CONFIRMATION')
            self.assertIn('33/2020/N\u0110-CP', target['selection_reason'])
            self.assertEqual(len(target['instructions']), 18)
            self.assertTrue(any(ins.get('scope_ref') == 'block:13' for ins in target['instructions']))
            self.assertEqual(len(payload['unresolved']), 1)
            self.assertEqual(payload['unresolved'][0]['reason'], 'AMBIGUOUS_TARGET')
            self.assertEqual(payload['unresolved'][0]['mentioned_numbers'], ['17/2013/N\u0110-CP', '204/2004/N\u0110-CP'])
            candidate, = target['candidates']
            file_resp = client.get('/api/demo/targets/candidates/' + candidate['id'])
            self.assertEqual(file_resp.status_code, 200)

    def test_multiple_candidates_require_confirmation(self):
        amendment = self.lightrag / '85_2011_NĐ-CP-26735.docx'
        if not amendment.is_file():
            self.skipTest('Civil corpus DOCX not present')
        with TestClient(create_app(settings={})) as client:
            lookup = client.post('/api/demo/targets', files={'doc_s': (amendment.name, amendment.read_bytes())})
            self.assertEqual(lookup.status_code, 200, lookup.text)
            targets = {item['document_number']: item for item in lookup.json()['targets']}
            self.assertEqual(targets['100/2006/NĐ-CP']['status'], 'NEEDS_CONFIRMATION')
            self.assertGreaterEqual(len(targets['100/2006/NĐ-CP']['candidates']), 2)

    def test_multi_target_s_preserves_found_target_when_others_missing(self):
        amendment = self.lightrag / '01_2017_NĐ-CP-119683.docx'
        if not amendment.is_file():
            self.skipTest('Civil corpus DOCX not present')
        with TestClient(create_app(settings={})) as client:
            lookup = client.post('/api/demo/targets', files={'doc_s': (amendment.name, amendment.read_bytes())})
            self.assertEqual(lookup.status_code, 200, lookup.text)
            targets = {item['document_number']: item for item in lookup.json()['targets']}
            self.assertIn('43/2014/NĐ-CP', targets)
            self.assertTrue(targets['43/2014/NĐ-CP']['candidates'])
            self.assertNotEqual(targets['43/2014/NĐ-CP']['status'], 'NEEDS_V1')
            self.assertEqual(targets['44/2014/NĐ-CP']['status'], 'NEEDS_V1')
            self.assertEqual(targets['47/2014/NĐ-CP']['status'], 'NEEDS_V1')


class ContextReviewRegressionTests(unittest.TestCase):
    def test_long_unit_compacts_query_and_keeps_original_diff(self):
        prefix = 'Nội dung khoản trước khi sửa. ' * 155
        item = {'amendment_id':'review-unit', 'instruction':{'quote':'Thay 30 ngày bằng 15 ngày'},
                'target_document':'v1', 'target_locator':'Điều 5',
                'before_text':prefix + 'Thời hạn là 30 ngày.',
                'after_text':prefix + 'Thời hạn là 15 ngày.'}
        diff = compute_text_diff(item)
        query = build_retrieval_query(item, diff)
        self.assertLessEqual(len(query), MAX_QUERY_CHARS)
        parsed = json.loads(query)
        self.assertEqual(parsed['omitted_change_count'], 0)
        self.assertIn('30 ngày', parsed['changes'][0]['before_excerpt'])
        self.assertIn('15 ngày', parsed['changes'][0]['after_excerpt'])
        self.assertEqual(parsed['changes'][0]['old_start'], diff['changes'][0]['old_start'])
        self.assertEqual(diff, compute_text_diff(item))

    def test_graph_omits_nodes_and_edges_without_valid_sources(self):
        registry = SourceRegistry(
            [SourceChunk('session','native','s','AMENDMENT','upload','block:1','Đoạn gốc','Đoạn gốc')],
            [{'document_id':'s','role':'AMENDMENT','blocks':[{'source_ref':'block:1','text':'Đoạn gốc'}]}])
        graph = {'nodes': [{'id':'grounded','properties':{'file_path':'native'}},
                           {'id':'unknown','properties':{'file_path':'foreign'}}],
                 'edges': [
                    {'source':'grounded','target':'grounded','properties':{'file_path':'native'}},
                    {'source':'grounded','target':'grounded','properties':{'file_path':'native<SEP>foreign'}},
                    {'source':'grounded','target':'unknown','properties':{'file_path':'native'}},
                 ]}
        result = graph_view(graph, registry)
        self.assertEqual([node['id'] for node in result['nodes']], ['grounded'])
        self.assertEqual(len(result['edges']), 1)
        self.assertEqual(result['audit']['omitted_nodes_without_source'], 1)
        self.assertEqual([edge['reason'] for edge in result['audit']['omitted_edges']],
                         ['MISSING_SOURCE','ENDPOINT_WITHOUT_SOURCE'])

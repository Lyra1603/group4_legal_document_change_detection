"""Shared HTTP/runner integration using an explicitly labelled HTTP double.

No provider calls. Real-service evidence is recorded separately.
"""
import json
from pathlib import Path
import tempfile
import time
import unittest

import httpx
from fastapi.testclient import TestClient

from backend.shared_demo import create_app, ROOT
from backend.app.config import LightRAGConfig
from backend.app.context.lightrag_client import LightRAGClient, RetrievalError
from backend.app.context.shared_service import SharedContextService, graph_view
from backend.app.context.metadata_corpus import load_metadata
from backend.app.schemas.report_validation import validate_report
from test.context_suite.support import ContractServer
from test.demo_suite.test_web_demo import base_docx, amendment_docx, docx

SETTINGS = dict(LEGAL_AI_PROVIDER='gemini', GEMINI_API_KEY='provider-secret-not-for-browser',
                GEMINI_MODEL='contract-model', GEMINI_EMBEDDING_MODEL='contract-embedding', GEMINI_EMBEDDING_DIM='3072')


class DoubleOwnedServer:
    """No Docker/LLM: fresh HTTP double per owned service."""
    instances = []
    behavior = 'normal'
    startup_failure = None
    def __init__(self, runtime, session_id, settings, *, budget):
        self.session_id = self.comparison_id = session_id
        self.directory = Path(runtime) / session_id
        self.deadline = time.monotonic() + budget
        self.finished = False
        self.client = None
        self.backend = ContractServer(behavior=self.behavior)
        self.instances.append(self)

    def start(self):
        if self.startup_failure:
            raise RetrievalError(self.startup_failure)
        self.client = LightRAGClient(LightRAGConfig('http://double:9621','demo',api_key='server-secret-not-for-browser',poll_interval=.001),
            self.comparison_id, self.directory, deadline=self.deadline, transport=httpx.MockTransport(self.backend))
        return self.client

    def finish(self):
        self.finished = True
        if self.client:
            code=self.client.cleanup();self.client.close()
            return [code] if code else []
        return []


class SharedDemoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        DoubleOwnedServer.instances=[];DoubleOwnedServer.behavior='normal';DoubleOwnedServer.startup_failure=None
        self.service=SharedContextService(ROOT,self.temp.name,SETTINGS,server_factory=DoubleOwnedServer)
        self.client=TestClient(create_app(service=self.service))
        self.addCleanup(self.client.close)
        self.addCleanup(self.service.close)

    def index(self):
        response=self.client.post('/api/demo/corpus/index')
        self.assertEqual(response.status_code,202,response.text)
        # The real metadata CSV can take over five seconds on a synced drive.
        self.service.executor.submit(lambda:None).result(timeout=30)
        return self.client.get('/api/demo/corpus').json()

    def compare(self):
        response=self.client.post('/api/compare',files={
            'doc_v1':('v1.docx',base_docx('Điều 2. Thời hạn','Phải báo cáo trong 30 ngày.')),
            'doc_s':('s.docx',amendment_docx('Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.'))})
        self.assertEqual(response.status_code,200,response.text)
        validate_report(response.json())
        return response.json()

    def test_early_diff_is_private_and_ready_before_server_start(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from unittest.mock import patch
        from uuid import uuid4

        started, release = Event(), Event()
        original = DoubleOwnedServer.start
        def blocked(server):
            started.set()
            release.wait(10)
            return original(server)

        token, tab = uuid4().hex, uuid4().hex
        path = '/api/demo/semantic-progress/' + token
        headers = {'X-POCS-Session': tab, 'X-POCS-Progress-ID': token}
        with patch.object(DoubleOwnedServer, 'start', blocked), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.client.post, '/api/compare', headers=headers, files={
                'doc_v1': ('v1.docx', base_docx('Điều 2. Thời hạn', 'Phải báo cáo trong 30 ngày.')),
                'doc_s': ('s.docx', amendment_docx('Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.'))})
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(self.client.get(path).json(), {'phase': 'INACTIVE'})
                status = self.client.get(path, headers=headers).json()
                self.assertEqual(status['phase'], 'STARTING')
                row = status['preview'][0]
                self.assertIn('30 ngày', row['before'])
                self.assertIn('15 ngày', row['after'])
                self.assertTrue(row['changes'])
                self.assertNotIn('preview', self.client.get(path, headers={
                    **headers, 'X-POCS-Preview': 'received'}).json())
            finally:
                release.set()
            validate_report(pending.result().json())
            self.assertEqual(self.client.get(path, headers=headers).json(), {'phase': 'INACTIVE'})

    def test_warm_index_rechecks_sources_and_isolates_tabs(self):
        from uuid import uuid4
        def submit(tab, days='30'):
            response = self.client.post('/api/compare', headers={
                'X-POCS-Session': tab, 'X-POCS-Progress-ID': uuid4().hex}, files={
                'doc_v1': ('v1.docx', original if days == '30' else changed),
                'doc_s': ('s.docx', amendment)})
            self.assertEqual(response.status_code, 200)
            validate_report(response.json())
            return response.json()['comparison_id']

        original = base_docx('Điều 2. Thời hạn', 'Phải báo cáo trong 30 ngày.')
        changed = base_docx('Điều 2. Thời hạn', 'Phải báo cáo trong 30 ngày. Câu mới.')
        amendment = amendment_docx('Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.')
        tab = uuid4().hex
        first = submit(tab)
        server = DoubleOwnedServer.instances[0]
        second = submit(tab)
        self.assertNotEqual(first, second)
        self.assertEqual(len(DoubleOwnedServer.instances), 1)
        self.assertEqual(server.backend.track_counter, 1)
        self.assertEqual(server.backend.calls.count(('POST', '/query/data')), 2)
        self.assertTrue(self.service.context(second)['index_reused'])
        self.assertEqual(self.service.context(first)['items'], self.service.context(second)['items'])
        submit(uuid4().hex)
        self.assertTrue(server.finished)
        self.assertEqual(len(DoubleOwnedServer.instances), 2)
        submit(tab)
        submit(tab, '31')
        self.assertEqual(len(DoubleOwnedServer.instances), 4)
        expiry = self.service._warm[2]
        self.service._expire(DoubleOwnedServer.instances[-1], expiry - 1)
        self.assertFalse(DoubleOwnedServer.instances[-1].finished)
        self.service._expire(DoubleOwnedServer.instances[-1], expiry)
        self.assertTrue(DoubleOwnedServer.instances[-1].finished)

    def test_custom_progress_reuses_same_unpacked_evidence_as_legacy_request(self):
        from uuid import uuid4

        self.service.settings.update(
            LEGAL_AI_PROVIDER='custom', AI_LLM_BASE_URL='https://contract.invalid/v1',
            AI_LLM_API_KEY='test-only', AI_LLM_MODEL='contract-model',
            AI_EMBEDDING_MODEL='contract-embedding', AI_EMBEDDING_DIM='2048',
        )
        files = [
            ('doc_v1', ('v1.docx', base_docx('Điều 2. Thời hạn', 'Phải báo cáo trong 30 ngày.'))),
            ('doc_s', ('s.docx', amendment_docx('Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2.'))),
            ('reference_files', ('ref.docx', docx('Điều 1. Phạm vi',
                                                 'Mốc nộp báo cáo.', 'Mốc xử lý báo cáo.'))),
        ]

        def compare(headers):
            response = self.client.post('/api/compare', headers=headers, files=files)
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()
            validate_report(report)
            return report, self.service.context(report['comparison_id'])

        tab = uuid4().hex
        legacy, legacy_context = compare({})
        cold, cold_context = compare({'X-POCS-Session': tab, 'X-POCS-Progress-ID': uuid4().hex})
        warm, warm_context = compare({'X-POCS-Session': tab, 'X-POCS-Progress-ID': uuid4().hex})
        for report, context in ((cold, cold_context), (warm, warm_context)):
            self.assertEqual(report['status'], legacy['status'])
            self.assertEqual([row['text_diff'] for row in report['results']],
                             [row['text_diff'] for row in legacy['results']])
            self.assertEqual(context['state'], legacy_context['state'])
            self.assertEqual(context['items'], legacy_context['items'])
        self.assertEqual(cold_context['graph'], legacy_context['graph'])
        self.assertEqual(warm_context['graph'], cold_context['graph'])
        self.assertEqual(len(DoubleOwnedServer.instances), 2)
        cached = DoubleOwnedServer.instances[-1].backend
        self.assertEqual(cached.calls.count(('POST', '/documents/texts')), 1)
        self.assertEqual(cached.calls.count(('POST', '/query/data')), 2)
        self.assertTrue(warm_context['index_reused'])

    def test_browsers_need_no_server_key_and_receive_no_secrets(self):
        for path in ('/','/health','/api/demo/config','/api/demo/corpus'):
            response=self.client.get(path)
            self.assertEqual(response.status_code,200)
            self.assertNotIn(SETTINGS['GEMINI_API_KEY'],response.text)
            self.assertNotIn('server-secret-not-for-browser',response.text)
        self.assertFalse(self.client.get('/api/demo/config').json()['server_key_required_in_browser'])
        self.assertIn('shared.js',self.client.get('/').text)

    def test_real_metadata_ids_and_provenance_survive_query(self):
        state=self.index();self.assertEqual(state['state'],'READY')
        self.assertEqual({v['dataset_id'] for v in state['sources'].values()},{'18128','95942'})
        self.assertFalse(state['full_text_indexed'])
        response=self.client.post('/api/demo/corpus/query',json={'query':'Bộ luật Dân sự 2015'})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(len(response.json()['evidence']),2)
        self.assertFalse(response.json()['legal_impact_confirmed'])
        self.assertEqual(len(DoubleOwnedServer.instances),1)
        self.index();self.assertEqual(len(DoubleOwnedServer.instances),1)

    def test_query_requires_ready_index(self):
        response=self.client.post('/api/demo/corpus/query',json={'query':'test'})
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.json()['detail']['code'],'INDEX_NOT_READY')
        self.assertEqual(DoubleOwnedServer.instances,[])

    def test_missing_provider_is_reported_without_prompting_browser_for_key(self):
        self.service.settings={}
        state=self.index()
        self.assertEqual(state['state'],'FAILED')
        self.assertEqual(state['issues'],['REAL_SERVICE_CONFIGURATION_REQUIRED'])
        self.assertEqual(self.client.post('/api/demo/corpus/index').status_code,409)

    def test_foreign_source_is_rejected(self):
        DoubleOwnedServer.behavior='foreign';self.index()
        response=self.client.post('/api/demo/corpus/query',json={'query':'test'})
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.json()['detail']['code'],'RETRIEVAL_SOURCE_MISMATCH')

    def test_empty_retrieval_is_not_a_negative_legal_verdict(self):
        DoubleOwnedServer.behavior='empty';self.index()
        response=self.client.post('/api/demo/corpus/query',json={'query':'test'})
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.json()['detail']['code'],'RETRIEVAL_EMPTY')

    def test_busy_serializes_provider_work(self):
        self.service.gate.acquire()
        try:
            response=self.client.post('/api/demo/corpus/index')
            self.assertEqual(response.status_code,409)
            self.assertEqual(DoubleOwnedServer.instances,[])
        finally:self.service.gate.release()

    def test_real_docx_http_runner_uses_context_and_preserves_corpus(self):
        self.index();corpus=DoubleOwnedServer.instances[0]
        report=self.compare()
        self.assertNotIn('LIGHTRAG_DISABLED',{v['code'] for v in report['warnings']})
        self.assertIn('RETRIEVAL_SCOPE_LIMITED',{v['code'] for v in report['warnings']})
        sidecar=self.client.get('/api/demo/contexts/'+report['comparison_id']).json()
        self.assertEqual(sidecar['state'],'READY',sidecar)
        self.assertTrue(sidecar['items'][0]['verified'])
        self.assertFalse(corpus.finished)
        self.assertTrue(DoubleOwnedServer.instances[-1].finished)
        self.assertEqual(DoubleOwnedServer.instances[-1].client.state['comparison_id'],report['comparison_id'])
        self.assertEqual(self.client.post('/api/demo/corpus/query',json={'query':'test'}).status_code,200)

    def test_no_eligible_change_skips_retrieval_without_claiming_disabled(self):
        for operation, paragraphs in [
            ('REPEAL', ('Bãi bỏ Điều 2.',)),
            ('ADD', ('Bổ sung Điều 2a vào sau Điều 2:', '“Điều 2a. Mới', '1. Quy định mới.”')),
        ]:
            with self.subTest(operation=operation):
                response = self.client.post('/api/compare', files={
                    'doc_v1': ('v1.docx', base_docx('Điều 2. Thời hạn', 'Phải báo cáo trong 30 ngày.')),
                    'doc_s': ('s.docx', amendment_docx(*paragraphs))})
                self.assertEqual(response.status_code, 200, response.text)
                report = response.json()
                validate_report(report)
                self.assertEqual(report['results'][0]['amendment']['operation'], operation)
                codes = {w['code'] for w in report['warnings']}
                self.assertIn('RETRIEVAL_NO_ELIGIBLE_AMENDMENT', codes)
                self.assertNotIn('LIGHTRAG_DISABLED', codes)
                context = self.service.context(report['comparison_id'])
                self.assertFalse(context['retrieval_attempted'])
                self.assertEqual(context['state'], 'NOT_RUN')
                self.assertIn('RETRIEVAL_NO_ELIGIBLE_AMENDMENT', context['issues'])
                self.assertEqual(DoubleOwnedServer.instances, [])

    def test_configuration_and_busy_are_not_disabled(self):
        for code in ('REAL_SERVICE_CONFIGURATION_REQUIRED', 'DEMO_BUSY'):
            with self.subTest(code=code):
                if code == 'DEMO_BUSY':
                    self.service.gate.acquire()
                else:
                    self.service.settings = {}
                try:
                    report = self.compare()
                finally:
                    if code == 'DEMO_BUSY':
                        self.service.gate.release()
                codes = {w['code'] for w in report['warnings']}
                self.assertIn(code, codes)
                self.assertNotIn('LIGHTRAG_DISABLED', codes)
                self.assertIsNotNone(report['results'][0]['text_diff'])

    def test_provider_failure_keeps_text_diff_and_reports_issue(self):
        DoubleOwnedServer.startup_failure='DOCKER_UNAVAILABLE'
        report=self.compare()
        self.assertEqual(report['status'],'PARTIAL')
        self.assertIsNotNone(report['results'][0]['text_diff'])
        self.assertIn('DOCKER_UNAVAILABLE',{v['code'] for v in report['warnings']})
        self.assertNotIn('LIGHTRAG_DISABLED',{v['code'] for v in report['warnings']})
        state=self.client.get('/api/demo/contexts/'+report['comparison_id']).json()
        self.assertFalse(state['items'][0]['verified'])
        self.assertEqual(state['state'],'PARTIAL')

    def test_graph_keeps_source_evidence_and_does_not_claim_legal_truth(self):
        registry,_=load_metadata(ROOT,'source-test')
        source=next(iter(registry.chunks))
        graph={'nodes':[{'id':'Bộ luật','properties':{'file_path':source,'description':'test'}}],
               'edges':[{'source':'Bộ luật','target':'Bộ luật','properties':{'file_path':source,'description':'test'}}]}
        view=graph_view(graph,registry)
        self.assertEqual(view['nodes'][0]['sources'][0]['document_id'],'ref_1')
        self.assertFalse(view['edges'][0]['legal_relation_verified'])
        graph['edges'][0]['target']='missing'
        with self.assertRaises(ValueError):graph_view(graph,registry)

    def test_failed_query_keeps_previous_evidence_and_public_error(self):
        self.index()
        first=self.client.post('/api/demo/corpus/query',json={'query':'test'}).json()
        DoubleOwnedServer.instances[0].backend.behavior='timeout'
        failed=self.client.post('/api/demo/corpus/query',json={'query':'test'})
        self.assertEqual(failed.status_code,503)
        state=self.client.get('/api/demo/corpus').json()
        self.assertEqual(state['evidence'],first['evidence'])
        self.assertEqual(state['issues'],['RETRIEVAL_TIMEOUT'])
        self.assertEqual(state['state'],'READY')  # index exists, query failed

    def test_malformed_graph_does_not_become_source_mismatch(self):
        self.index()
        self.service.corpus_client.graph=lambda: {'nodes':None}
        response=self.client.post('/api/demo/corpus/query',json={'query':'test'})
        self.assertEqual(response.json()['detail']['code'],'GRAPH_PROTOCOL_ERROR')

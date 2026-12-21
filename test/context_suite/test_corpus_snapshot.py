"""Snapshot drift, portability and checks before any upstream request."""
import csv
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from functools import partial

import httpx
from docx import Document
from fastapi.testclient import TestClient

from backend.app.config import LightRAGConfig
from backend.app.context.corpus_snapshot import (
    BindingVerifier, capture_binding, file_hash, require_binding, verify_manifest_binding,
)
from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from backend.app.context.corpus_ingest import run_corpus_ingest, query_indexed_corpus
from backend.app.context.lightrag_client import LightRAGClient, RetrievalError
from backend.shared_demo import create_app
from backend.app.s_analysis import snapshot_id
from test.context_suite.support import ContractServer


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'repo'
        self.corpus = self.root / CORPUS_DIR
        self.corpus.mkdir(parents=True)
        self.docx = self.corpus / 'one.docx'
        doc = Document()
        doc.add_paragraph('Điều 1. Phạm vi')
        doc.add_paragraph('Quy định về nghĩa vụ dân sự.')
        doc.save(self.docx)
        self.catalog = self.root / CATALOG_PATH
        self.catalog.write_text('id,so_ky_hieu,title,nguon_thu_thap,ngay_ban_hanh,ngay_co_hieu_luc,download_status,download_path\n'
                                + '1,01/2020/NĐ-CP,Thử nghiệm,fixture,2020-01-01,,success,'
                                + self.docx.relative_to(self.root).as_posix() + '\n', encoding='utf-8')

    def graph(self):
        graph, _ = build_corpus_graph(self.root)
        path = self.root / 'graph.json'
        path.write_text(json.dumps(graph), encoding='utf-8')
        return path, graph

    def test_portable_and_detects_csv_edit_add_delete_rename_and_content(self):
        original = capture_binding(self.corpus, self.catalog)
        copy = self.root.parent / 'moved'
        shutil.copytree(self.root, copy)
        self.assertEqual(original, capture_binding(copy / CORPUS_DIR, copy / CATALOG_PATH))
        raw = self.catalog.read_bytes()
        self.catalog.write_bytes(raw + b'\n')
        self.assertNotEqual(original, capture_binding(self.corpus, self.catalog))
        self.catalog.write_bytes(raw)
        extra = self.corpus / 'extra.docx'
        shutil.copyfile(self.docx, extra)
        self.assertNotEqual(original, capture_binding(self.corpus, self.catalog))
        extra.unlink()
        data = self.docx.read_bytes()
        self.docx.write_bytes(data + b'changed')
        self.assertNotEqual(original, capture_binding(self.corpus, self.catalog))
        self.docx.write_bytes(data)
        renamed = self.docx.with_name('renamed.docx')
        self.docx.rename(renamed)
        self.assertNotEqual(original, capture_binding(self.corpus, self.catalog))
        renamed.unlink()
        self.assertNotEqual(original, capture_binding(self.corpus, self.catalog))

    def test_graph_api_rechecks_even_after_graph_was_cached(self):
        path, graph = self.graph()
        with TestClient(create_app(settings={}, document_graph_path=path, snapshot_root=self.root)) as client:
            self.assertEqual(client.get('/api/demo/integration').json()['integration_status'], 'GRAPH_ONLY')
            self.assertEqual(client.get('/api/demo/document-graph/overview').json()['snapshot_status'], 'MATCHED')
            self.catalog.write_bytes(self.catalog.read_bytes() + b'\n')
            response = client.get('/api/demo/document-graph/overview')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()['detail']['code'], 'CORPUS_SNAPSHOT_MISMATCH')

    def test_s_lookup_uses_direct_history_and_rechecks_files_on_every_request(self):
        path, graph = self.graph()
        app_args = dict(settings={}, runtime=self.root / 'runtime', snapshot_root=self.root,
                        document_graph_path=path, knowledge_results=self.root / 'not-needed')
        with patch('backend.shared_demo.ROOT', self.root), \
                patch('backend.shared_demo.DocumentGraphView', side_effect=AssertionError('semantic graph')), \
                patch('backend.s_analysis_api.snapshot_id', wraps=snapshot_id) as digest:
            app = create_app(**app_args)
            with TestClient(app) as client:
                def submit():
                    response = client.post('/api/demo/analyses',
                        files={'doc_s': ('s.docx', self.docx.read_bytes())})
                    self.assertEqual(response.status_code, 200, response.text[:300])
                    for stage in ('parse', 'catalog', 'lookup', 'versions', 'store'):
                        self.assertIn(stage + ';dur=', response.headers['Server-Timing'])
                    return response.json()

                first = submit()
                self.assertIsNotNone(first['version_check'])
                again = submit()
                self.assertNotEqual(again['analysis_id'], first['analysis_id'])
                self.assertEqual(first['version_check'], again['version_check'])
                self.assertEqual(digest.call_count, 1)
                original = self.docx.read_bytes()
                self.docx.write_bytes(original + b'changed')
                self.assertIsNone(app.state.version_history())
                self.docx.write_bytes(original)
                self.assertIsNotNone(app.state.version_history())
                self.catalog.write_text(self.catalog.read_text(encoding='utf-8').replace(
                    'Thử nghiệm', 'Tên văn bản thay đổi'), encoding='utf-8')
                changed = submit()
                self.assertIsNone(changed['version_check'])
                self.assertNotEqual(first['corpus_snapshot_id'], changed['corpus_snapshot_id'])
                self.assertEqual(digest.call_count, 2)
                path, _ = self.graph()
                self.assertIsNotNone(app.state.version_history())

    def test_digest_restart_reuses_only_unchanged_local_docx(self):
        cache = self.root / 'runtime' / 'v1.cache'
        first = BindingVerifier()
        original = first.current(self.corpus, self.catalog)
        first.save(self.corpus, cache)
        second = BindingVerifier()
        second.restore(self.corpus, cache)
        with patch('backend.app.context.corpus_snapshot.file_hash', wraps=file_hash) as read:
            self.assertEqual(second.current(self.corpus, self.catalog), original)
            read.assert_called_once_with(self.catalog.resolve())
            self.docx.write_bytes(self.docx.read_bytes() + b'changed')
            self.assertNotEqual(second.current(self.corpus, self.catalog), original)
            read.assert_called_with(self.docx.resolve())
        copy = self.root.parent / 'elsewhere'
        shutil.copytree(self.corpus, copy)
        moved = BindingVerifier()
        moved.restore(copy, cache)
        self.assertEqual(moved.current(copy, self.catalog), capture_binding(copy, self.catalog))
        cache.write_bytes(b'broken cache')
        third = BindingVerifier()
        third.restore(self.corpus, cache)
        self.assertEqual(third.digest(self.docx), file_hash(self.docx))

    def test_background_warmup_and_first_upload_share_one_index(self):
        from backend.app.document_processing.target_lookup import index_candidates
        cache = self.root / 'runtime' / 'lookup.cache'
        path, _ = self.graph()
        args = dict(settings={}, runtime=self.root / 'runtime', document_graph_path=path,
                    snapshot_root=self.root, lookup_cache_path=cache)
        with patch('backend.shared_demo.ROOT', self.root), patch(
                'backend.s_analysis_api.index_candidates', wraps=index_candidates) as build:
            with TestClient(create_app(**args)) as client:
                response = client.post('/api/demo/analyses', files={'doc_s': ('s.docx', self.docx.read_bytes())})
                self.assertEqual(response.status_code, 200)
                self.assertIsNotNone(response.json()['version_check'])
            self.assertEqual(build.call_count, 1)
            self.assertTrue(cache.is_file())
            self.assertNotIn(b's.docx', cache.read_bytes())
            with TestClient(create_app(**args)):
                pass
            self.assertEqual(build.call_count, 2)

    def test_legacy_graph_is_browsable_but_not_claimed_matched(self):
        path, graph = self.graph()
        del graph['corpus_binding']
        path.write_text(json.dumps(graph), encoding='utf-8')
        with TestClient(create_app(settings={}, document_graph_path=path, snapshot_root=self.root)) as client:
            self.assertEqual(client.get('/api/demo/integration').json()['integration_status'], 'UNVERIFIED')

    def test_bound_index_validates_before_network_and_rejects_manifest_scope_tampering(self):
        # Use corpus-relative download path, supported by the ingest catalogue resolver.
        self.catalog.write_text(self.catalog.read_text(encoding='utf-8').replace(
            self.docx.relative_to(self.root).as_posix(), 'one.docx'), encoding='utf-8')
        config = LightRAGConfig('http://contract-double:9621', 'snapshot_test', poll_interval=.001)
        manifest_path = self.root / 'manifest.json'
        server = ContractServer(workspace="snapshot_test")
        transport = httpx.MockTransport(server)
        report = run_corpus_ingest(self.corpus, manifest_path, self.root / 'run.json', config,
                                  catalog=self.catalog, transport=transport)
        self.assertEqual(report['state'], 'READY')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        self.assertEqual(manifest['corpus_binding'], capture_binding(self.corpus, self.catalog))
        from collections import OrderedDict
        cache = OrderedDict()
        from backend.app.context import corpus_ingest
        with patch.object(corpus_ingest, 'LightRAGClient', partial(LightRAGClient, transport=transport)):
            result = query_indexed_corpus(self.corpus, manifest_path, config, 'thử nghiệm',
                                          catalog=self.catalog, expected_binding=manifest['corpus_binding'],
                                          query_cache=cache)
            self.assertTrue(result['evidence'])
            previous = len(server.queries)
            again = query_indexed_corpus(self.corpus, manifest_path, config, 'thử nghiệm',
                                         catalog=self.catalog, expected_binding=manifest['corpus_binding'],
                                         query_cache=cache)
            self.assertEqual(again, result)
            self.assertEqual(len(server.queries), previous)
            query_indexed_corpus(self.corpus, manifest_path, config, 'khác',
                                 catalog=self.catalog, query_cache=cache, expected_binding=manifest['corpus_binding'])
            self.assertEqual(len(server.queries), previous + 1)
        for mode, code in [('changed', 'CORPUS_SNAPSHOT_MISMATCH'), ('id', 'CORPUS_INDEX_SCOPE_MISMATCH'),
                           ('legacy', 'CORPUS_BINDING_REQUIRED')]:
            with self.subTest(mode=mode), patch.object(corpus_ingest, 'LightRAGClient') as upstream:
                saved = json.loads(json.dumps(manifest))
                if mode == 'changed':
                    saved['corpus_binding']['snapshot_id'] = '0' * 64
                elif mode == 'id':
                    saved['files']['one.docx']['document_id'] = 'dataset:other'
                else:
                    del saved['corpus_binding']
                manifest_path.write_text(json.dumps(saved), encoding='utf-8')
                with self.assertRaisesRegex(RetrievalError, code):
                    query_indexed_corpus(self.corpus, manifest_path, config, 'thử nghiệm', catalog=self.catalog,
                                         query_cache=cache, expected_binding=manifest['corpus_binding'])
                upstream.assert_not_called()


    def test_source_changed_during_index_is_not_ready(self):
        self.catalog.write_text(self.catalog.read_text(encoding='utf-8').replace(
            self.docx.relative_to(self.root).as_posix(), 'one.docx'), encoding='utf-8')
        server = ContractServer()
        def send(request):
            response = server(request)
            if request.url.path == '/documents/texts':
                self.catalog.write_bytes(self.catalog.read_bytes() + b'\n')
            return response
        report = run_corpus_ingest(self.corpus, self.root / 'manifest.json', self.root / 'run.json',
                                  LightRAGConfig('http://contract-double:9621', 'demo', poll_interval=.001),
                                  catalog=self.catalog, transport=httpx.MockTransport(send))
        self.assertEqual(report['state'], 'INTERRUPTED')
        self.assertEqual(report['fatal_error'], 'CORPUS_SNAPSHOT_MISMATCH')

    def test_api_rejects_added_docx_after_cache_and_offline_graph_reloads(self):
        path, graph = self.graph()
        with TestClient(create_app(settings={}, document_graph_path=path, snapshot_root=self.root)) as client:
            self.assertEqual(client.get('/api/demo/integration').status_code, 200)
            shutil.copyfile(self.docx, self.corpus / 'new.docx')
            response = client.get('/api/demo/integration')
            self.assertEqual(response.json()['detail']['code'], 'CORPUS_SNAPSHOT_MISMATCH')

    def test_index_binding_status_and_scope_with_repo_relative_paths(self):
        path, graph = self.graph()
        binding = graph['corpus_binding']
        relative = self.docx.relative_to(self.corpus).as_posix()
        manifest = dict(corpus_binding=binding, state='READY',
                        files={relative: dict(document_id='dataset:1', version=binding['files'][0]['sha256'])})
        mp = self.root / 'manifest.json'
        mp.write_text(json.dumps(manifest), encoding='utf-8')
        with TestClient(create_app(settings={}, document_graph_path=path, snapshot_root=self.root,
                                   indexed_corpus=(self.corpus, mp, None))) as client:
            self.assertEqual(client.get('/api/demo/integration').json()['integration_status'], 'MATCHED')
            manifest['files'][relative]['document_id'] = 'dataset:wrong'
            mp.write_text(json.dumps(manifest), encoding='utf-8')
            data = client.get('/api/demo/integration').json()
            self.assertEqual(data['integration_status'], 'MISMATCH')
            self.assertEqual(data['issue'], 'CORPUS_INDEX_SCOPE_MISMATCH')

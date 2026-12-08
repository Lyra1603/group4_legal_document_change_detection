"""The small live-test preparation uses real DOCX and one catalogue snapshot."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import httpx

from backend.app.context.corpus_ingest import catalog_document_ids, discover_docx
from backend.app.context.corpus_snapshot import capture_binding
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from test.ci.snapshot_pilot import IDS, prepare, run_live
from test.context_suite.support import ContractServer
from backend.app.config import LightRAGConfig
from backend.app.context import corpus_ingest
from backend.app.context.lightrag_client import LightRAGClient


class PilotPreparationTests(unittest.TestCase):
    def test_four_real_sources_keep_ids_snapshot_and_semantic_evidence(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / 'pilot'
            result = prepare(out)
            self.assertEqual(result['status'], 'PREPARED_NOT_INDEXED')
            sample = out / 'sample-repo'
            corpus, catalog = sample / CORPUS_DIR, sample / CATALOG_PATH
            ids = catalog_document_ids(corpus, catalog, repo_root=sample)
            self.assertEqual(set(ids.values()), {'dataset:' + item for item in IDS})
            self.assertEqual(len(discover_docx(corpus)), 4)
            binding = capture_binding(corpus, catalog)
            graph = json.loads((out / 'document-graph.json').read_text(encoding='utf-8'))
            self.assertEqual(graph['corpus_binding'], binding)
            self.assertEqual(result['corpus_snapshot_id'], binding['snapshot_id'])
            self.assertEqual(result['graph_summary']['semantic_edge_count'], 1)
            self.assertEqual(result['graph_summary']['semantic_review'], [])


    def test_index_query_and_drift_orchestration_with_explicit_http_double(self):
        # This test is not a real provider run; all HTTP goes to ContractServer.
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'pilot'
            prepare(output)
            server = ContractServer()
            transport = httpx.MockTransport(server)
            class OwnedDouble:
                def __init__(self, *args, **kwargs):
                    self.started = False
                    self.client = None
                def start(self):
                    self.started = True
                    return SimpleNamespace(config=LightRAGConfig('http://contract-double:9621', 'demo',
                                                                 poll_interval=.001, top_k=1000, max_response_bytes=10_000_000), close=lambda: None)
                def finish(self):
                    self.started = False
                    return []
            def client_double(*args, **kwargs):
                kwargs['transport'] = transport
                return LightRAGClient(*args, **kwargs)
            with patch('test.ci.snapshot_pilot.OwnedLightRAG', OwnedDouble), \
                 patch('test.ci.snapshot_pilot.settings_from_file', return_value={}), \
                 patch.object(corpus_ingest, 'LightRAGClient', client_double):
                result = run_live(output, Path('unused.env'), 600)
            self.assertEqual(result['status'], 'MATCHED_VERIFIED', result)
            self.assertEqual(len(result['retrieval']), 3)
            self.assertTrue(result['drift_rejected'])
            self.assertEqual(result['drift_code'], 'CORPUS_SNAPSHOT_MISMATCH')
            self.assertEqual(len(server.queries), 3)  # drift must fail before HTTP query
            self.assertTrue(result['server_stopped_after_test'])

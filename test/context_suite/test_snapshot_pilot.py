"""The small live-test preparation uses real DOCX and one catalogue snapshot."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
import httpx

from backend.app.context.corpus_ingest import catalog_document_ids, discover_docx
from backend.app.context.corpus_snapshot import capture_binding
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from test.ci import snapshot_pilot
from test.ci.snapshot_pilot import IDS, prepare, run_live
from test.context_suite.support import ContractServer
from backend.app.config import LightRAGConfig
from backend.app.context import corpus_ingest
from backend.app.context.lightrag_client import LightRAGClient, RetrievalError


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
            deadline = monotonic() + 60
            client_deadlines = []
            class OwnedDouble:
                def __init__(self, *args, **kwargs):
                    self.started = False
                    self.client = None
                    self.deadline = deadline
                def start(self):
                    self.started = True
                    return SimpleNamespace(config=LightRAGConfig('http://contract-double:9621', 'demo',
                                                                 poll_interval=.001, top_k=1000, max_response_bytes=10_000_000), close=lambda: None)
                def finish(self):
                    self.started = False
                    return []
            def client_double(*args, **kwargs):
                kwargs['transport'] = transport
                client_deadlines.append(kwargs['deadline'])
                return LightRAGClient(*args, **kwargs)
            with patch.object(snapshot_pilot, 'OwnedLightRAG', side_effect=OwnedDouble) as owned, \
                 patch.object(snapshot_pilot, 'settings_from_file', return_value={'LEGAL_AI_PROVIDER': 'gemini'}), \
                 patch.object(snapshot_pilot, 'GroqRelay') as relay, \
                 patch.object(corpus_ingest, 'LightRAGClient', client_double):
                result = run_live(output, Path('unused.env'), 600)
            relay.assert_not_called()
            self.assertIsNone(owned.call_args.kwargs['groq_relay'])
            self.assertEqual(client_deadlines, [deadline] * 4)
            self.assertEqual(result['status'], 'MATCHED_VERIFIED', result)
            self.assertEqual(len(result['retrieval']), 3)
            self.assertTrue(result['drift_rejected'])
            self.assertEqual(result['drift_code'], 'CORPUS_SNAPSHOT_MISMATCH')
            self.assertEqual(len(server.queries), 3)  # drift must fail before HTTP query
            self.assertTrue(result['server_stopped_after_test'])


    def test_groq_relay_stays_open_through_pilot_failure_and_container_cleanup(self):
        # Explicit doubles cover the lifecycle, not a real provider run.
        for phase in ('start', 'index', 'query'):
            with self.subTest(phase=phase), TemporaryDirectory() as tmp:
                output = Path(tmp) / 'pilot'
                prepare(output)
                owned, relay, budget = Mock(), Mock(), Mock()
                owned.deadline = monotonic() + 60
                owned.start.return_value.config = LightRAGConfig('http://contract-double:9621', 'demo')
                owned.started = False
                failure = RetrievalError('TEST_' + phase.upper())

                def start():
                    relay.close.assert_not_called()
                    if phase == 'start':
                        raise failure
                    owned.started = True
                    return owned.start.return_value

                def index(root, manifest, report, config, *, deadline, **kwargs):
                    relay.close.assert_not_called()
                    self.assertEqual(deadline, owned.deadline)
                    if phase == 'index':
                        raise failure
                    manifest.parent.mkdir()
                    manifest.write_text('{}', encoding='utf-8')
                    return {'state': 'READY'}

                def query(*args, deadline, **kwargs):
                    relay.close.assert_not_called()
                    self.assertEqual(deadline, owned.deadline)
                    raise failure

                def finish():
                    relay.close.assert_not_called()
                    owned.started = False
                    return []

                owned.start.side_effect = start
                owned.finish.side_effect = finish
                with patch.object(snapshot_pilot, 'settings_from_file', return_value={'LEGAL_AI_PROVIDER': 'groq-jina'}), \
                     patch.object(snapshot_pilot, 'GroqBudget', return_value=budget), \
                     patch.object(snapshot_pilot, 'GroqRelay', return_value=relay) as make_relay, \
                     patch.object(snapshot_pilot, 'OwnedLightRAG', return_value=owned) as make_owned, \
                     patch.object(snapshot_pilot, 'run_corpus_ingest', side_effect=index), \
                     patch.object(snapshot_pilot, 'verify_manifest_binding'), \
                     patch.object(snapshot_pilot, 'query_indexed_corpus', side_effect=query):
                    result = run_live(output, Path('unused.env'), 600)
                make_relay.assert_called_once_with(budget)
                self.assertIs(make_owned.call_args.kwargs['groq_relay'], relay)
                owned.finish.assert_called_once()
                relay.close.assert_called_once()
                self.assertEqual(result['status'], 'FAILED')
                self.assertEqual(result['failure'], failure.code)
                self.assertTrue(result['server_stopped_after_test'])

    def test_failed_relay_setup_does_not_start_a_direct_groq_container(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'pilot'
            prepare(output)
            budget = Mock()
            with patch.object(snapshot_pilot, 'settings_from_file', return_value={'LEGAL_AI_PROVIDER': 'groq-jina'}), \
                 patch.object(snapshot_pilot, 'GroqBudget', return_value=budget), \
                 patch.object(snapshot_pilot, 'GroqRelay', side_effect=OSError('test binding failure')), \
                 patch.object(snapshot_pilot, 'OwnedLightRAG') as owned:
                result = run_live(output, Path('unused.env'), 600)
            owned.assert_not_called()
            budget.client.close.assert_called_once()
            self.assertEqual(result['status'], 'FAILED')
            self.assertEqual(result['failure'], 'PILOT_GROQ_RELAY_UNAVAILABLE')

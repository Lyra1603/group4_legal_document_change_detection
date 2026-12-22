"""One team-facing backend, private per-comparison services and one demo corpus.

The upstream key never crosses the browser API. A single process serializes
provider work; corpus cleanup is separate from comparison cleanup.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Lock, Timer
import logging
import time
import uuid

from ..analysis_progress import notify, session

from ..demo_runner import run_demo_analysis
from ..change_analysis.semantic_provider import SemanticModel
from ..document_processing.target_lookup import load_catalog
from ..pipeline import issue
from .groq_relay import GroqBudget, GroqRelay
from .owned_server import OwnedLightRAG
from .provider_settings import provider_environment
from .lightrag_client import RetrievalError
from .case_runner import audit_extracted_graph
from .corpus_snapshot import file_hash
from .metadata_corpus import load_metadata


def graph_view(graph, registry):
    audit = audit_extracted_graph(graph, registry)

    def sources(properties):
        paths = properties.get('file_path')
        if not isinstance(paths, str):
            return []
        paths = paths.split('<SEP>')
        if any(path not in registry.chunks for path in paths):
            return []
        return [dict(document_id=registry.chunks[path].document_id,
                     source_refs=list(registry.chunks[path].source_refs),
                     quote=registry.chunks[path].text) for path in dict.fromkeys(paths)]

    nodes = []
    for node in graph['nodes']:
        refs = sources(node['properties'])
        if refs:
            nodes.append(dict(id=node['id'], description=str(node['properties'].get('description', '')), sources=refs))
    ids = {node['id'] for node in nodes}
    graph_ids = {node['id'] for node in graph['nodes']}
    if not isinstance(graph.get('edges'), list):
        raise ValueError('Malformed graph edges')
    edges, omitted_edges = [], []
    for edge in graph['edges']:
        if not isinstance(edge, dict) or not isinstance(edge.get('properties'), dict):
            raise ValueError('Malformed graph edge')
        endpoints = (edge.get('source'), edge.get('target'))
        if any(not isinstance(endpoint, str) or endpoint not in graph_ids for endpoint in endpoints):
            raise ValueError('Graph edge endpoint missing')
        refs = sources(edge['properties'])
        if not refs or any(endpoint not in ids for endpoint in endpoints):
            omitted_edges.append(dict(source=endpoints[0], target=endpoints[1],
                                      reason='MISSING_SOURCE' if not refs else 'ENDPOINT_WITHOUT_SOURCE'))
            continue
        edges.append(dict(source=endpoints[0], target=endpoints[1],
                          description=str(edge['properties'].get('description', '')),
                          sources=refs, legal_relation_verified=False))
    audit['omitted_nodes_without_source'] = len(graph['nodes']) - len(nodes)
    audit['omitted_edges'] = omitted_edges
    return dict(kind='OBSERVED_LIGHTRAG_KG_NOT_LEGAL_VERDICT', nodes=nodes, edges=edges, audit=audit)


def pack_context_blocks(settings):
    """Join adjacent cited blocks before indexing: fewer provider calls, same quotes.

    Groq/Jina always packs. Other profiles pack when POCS_CONTEXT_PACK_BLOCKS=true.
    """
    if settings.get('LEGAL_AI_PROVIDER') == 'groq-jina':
        return True
    return str(settings.get('POCS_CONTEXT_PACK_BLOCKS', '')).strip().lower() in ('1', 'true', 'yes')


INDEX_IDLE_SECONDS = 600
CONTEXT_MESSAGES = {
    'REAL_SERVICE_CONFIGURATION_REQUIRED': 'Chưa cấu hình đủ thông tin kết nối LightRAG.',
    'DEMO_BUSY': 'Dịch vụ đang xử lý lượt khác. Hãy thử lại sau.',
    'DOCKER_UNAVAILABLE': 'Không thể khởi động LightRAG vì Docker chưa sẵn sàng.',
}


class SharedContextService:
    def __init__(self, root, runtime, settings, *, server_factory=OwnedLightRAG):
        self.root, self.runtime = Path(root), Path(runtime)
        self.article_priority = None
        self.settings = dict(settings)
        self.semantic_model = SemanticModel.from_settings(self.settings)
        self.server_factory = server_factory
        self.gate, self.state_lock = Lock(), Lock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='pocs-corpus')
        self.corpus_server = self.corpus_client = self.corpus_registry = None
        self.corpus = dict(state='IDLE', issues=[], source_kind='REAL_DATASET_METADATA',
                           full_text_indexed=False, sources={}, graph=None, evidence=[])
        self.comparisons = OrderedDict()
        self.groq_relay = None
        self._warm = None

    def _expire(self, server, expiry):
        with self.gate:
            # An old timer may already be waiting on the gate during a hit.
            if self._warm and self._warm[1] is server and self._warm[2] == expiry:
                issues = self._discard()
                if issues:
                    logging.getLogger(__name__).warning("Index cleanup pending: %s", issues)

    def _discard(self):
        if not self._warm:
            return []
        _, server, _, timer = self._warm
        self._warm = None
        timer.cancel()
        return server.finish()

    def _retain(self, key, server):
        expiry = time.monotonic() + INDEX_IDLE_SECONDS
        timer = Timer(INDEX_IDLE_SECONDS, self._expire, (server, expiry))
        timer.daemon = True
        self._warm = key, server, expiry, timer
        timer.start()

    def _take(self, key, deadline):
        if not self._warm or self._warm[0] != key or time.monotonic() >= self._warm[2]:
            return None
        _, server, _, timer = self._warm
        server.client.deadline = deadline
        try:
            server.client.verify_identity()
        except RetrievalError:
            return None
        self._warm = None
        timer.cancel()
        return server

    @property
    def configured(self):
        try:
            provider_environment(self.settings)
        except RetrievalError:
            return False
        return True

    def _server(self, session, budget):
        if not self.configured:
            raise RetrievalError('REAL_SERVICE_CONFIGURATION_REQUIRED')
        options = {'budget': budget}
        if self.server_factory is OwnedLightRAG and self.settings.get('LEGAL_AI_PROVIDER') == 'groq-jina':
            if self.groq_relay is None:
                try:
                    self.runtime.mkdir(parents=True, exist_ok=True)
                    self.groq_relay = GroqRelay(GroqBudget(self.settings, self.runtime / 'groq-requests.jsonl'))
                except (ValueError, OSError):
                    raise RetrievalError('GROQ_RELAY_CONFIGURATION_FAILED') from None
            options['groq_relay'] = self.groq_relay
        return self.server_factory(self.runtime, session, self.settings, **options)

    def status(self):
        with self.state_lock:
            return deepcopy(self.corpus)

    def _update(self, **values):
        with self.state_lock:
            self.corpus.update(values)

    def start_corpus(self):
        if self.status()['state'] == 'READY':
            return self.status()  # no duplicate ingestion/provider call
        if not self.gate.acquire(blocking=False):
            raise RetrievalError('DEMO_BUSY')
        if self.status()['state'] in ('FAILED', 'INDEXING'):
            self.gate.release()
            # Failed ingress may have partially indexed sources. Do not replay
            # automatically or replace a shared corpus under another browser.
            raise RetrievalError('CORPUS_RESTART_REQUIRED')
        self._update(state='INDEXING', issues=[])
        self.executor.submit(self._index_corpus)
        return self.status()

    def _index_corpus(self):
        try:
            session = uuid.uuid4().hex
            registry, bindings = load_metadata(self.root, session)
            self._update(sources=bindings)
            self.corpus_registry = registry
            self.corpus_server = self._server(session, 600)
            self.corpus_client = self.corpus_server.start()
            self.corpus_client.index(list(registry.chunks.values()))
            graph = graph_view(self.corpus_client.graph(), registry)
            self._update(state='READY', graph=graph)
        except RetrievalError as exc:
            self._update(state='FAILED', issues=[exc.code])
        except Exception:
            self._update(state='FAILED', issues=['CORPUS_PREPARATION_FAILED'])
        finally:
            self.gate.release()

    def query(self, text):
        if self.status()['state'] != 'READY':
            raise RetrievalError('INDEX_NOT_READY')
        if not self.gate.acquire(blocking=False):
            raise RetrievalError('DEMO_BUSY')
        try:
            client = self.corpus_client
            client.deadline = time.monotonic() + 180
            raw = client.query(text)
            evidence = [self.corpus_registry.evidence(c) for c in raw['chunks']]
            # Empty retrieval is explicit; it is not a legal conclusion.
            if not evidence:
                raise RetrievalError('RETRIEVAL_EMPTY')
            try:
                graph = graph_view(client.graph(), self.corpus_registry)
            except ValueError:
                raise RetrievalError('GRAPH_PROTOCOL_ERROR') from None
            self._update(evidence=evidence, graph=graph, issues=[])
            return dict(evidence=evidence, sources=self.status()['sources'], graph=graph,
                        legal_impact_confirmed=False)
        except ValueError:
            self._update(issues=['RETRIEVAL_SOURCE_MISMATCH'])
            raise RetrievalError('RETRIEVAL_SOURCE_MISMATCH') from None
        except RetrievalError as exc:
            self._update(issues=[exc.code])
            raise
        finally:
            self.gate.release()

    def context(self, comparison_id):
        with self.state_lock:
            return deepcopy(self.comparisons.get(comparison_id))

    def compare(self, parsed, comparison_id, deadline, *, catalog=None, expected_base_number=None):
        priority = ()
        if (self.article_priority is not None and expected_base_number
                and getattr(getattr(self, 'semantic_model', None), 'mode', None) == 'LLM_LIVE'):
            try:
                base = next(doc.document for doc in parsed if doc.document.role == 'BASE')
                priority = self.article_priority(expected_base_number, file_hash(base.path))
            except (OSError, KeyError, TypeError, ValueError):
                pass
        server = client = None
        artifact = dict(state='FAILED', issues=[], items=[], graph=None,
                        index_scope='CITED_AMENDMENT_BLOCKS_AND_UPLOADED_REFERENCES', retrieval_attempted=False)
        acquired = self.gate.acquire(blocking=False)
        key = None
        # One short-lived index per service. Never share across tabs, document
        # versions, target numbers or changed reference files. The client checks
        # acknowledged track IDs and exact source IDs again before querying.
        tab = session.get()
        # Progress and index reuse must not change the input segmentation.
        packing = pack_context_blocks(self.settings)

        def open_index():
            nonlocal server, client, key
            try:
                if not acquired:
                    raise RetrievalError('DEMO_BUSY')
                notify('STARTING')
                if tab:
                    sources = tuple((p.document.document_id, p.document.role, file_hash(p.document.path))
                                    for p in parsed)
                    key = (tab, expected_base_number, sources, packing, tuple(sorted(priority)))
                    server = self._take(key, deadline - 42)
                if server:
                    client = server.client
                    artifact['index_reused'] = True
                    notify('REUSE', reused=True)
                else:
                    artifact['issues'].extend(self._discard())
                    server = self._server(uuid.uuid4().hex, max(30, min(600, int(deadline - time.monotonic()))))
                    server.deadline = min(server.deadline, deadline - 42)
                    server.comparison_id = comparison_id
                    client = server.start()
                artifact["retrieval_attempted"] = True
            except RetrievalError as exc:
                artifact['issues'].append(exc.code)
            except (ValueError, OSError):
                artifact['issues'].append('REAL_SERVICE_CONFIGURATION_REQUIRED')
            return client

        outcome = None
        try:
            def capture(context, text, registry):
                artifact['items'].append(dict(amendment_id=context.amendment['amendment_id'],
                    evidence=list(context.verified_evidence),
                    general_context=context.amendment['context']['general_context'],
                    verified=bool(context.verified_evidence and not context.issues), issues=context.issues))
            def finish_graph(registry):
                if client is not None and client.ready and any(item['evidence'] for item in artifact['items']):
                    try:
                        artifact['graph'] = graph_view(client.graph(), registry)
                    except (RetrievalError, ValueError):
                        artifact['issues'].append('GRAPH_UNAVAILABLE_OR_UNVERIFIED')
            catalog = catalog if catalog is not None else lambda: load_catalog(self.root)
            outcome = run_demo_analysis(parsed, comparison_id, deadline,
                priority_articles=priority,
                open_index=open_index, context_sink=capture, graph_sink=finish_graph,
                pack_context_blocks=packing,
                base_catalog=catalog, expected_base_number=expected_base_number, semantic_model=self.semantic_model)
            attempted_ids = {item['amendment_id'] for item in artifact['items']}
            if client is not None:
                for result in outcome.results:
                    item = result['amendment']
                    aid = item['amendment_id']
                    if item['applicability'] != 'APPLIES' or aid in attempted_ids:
                        continue
                    artifact['items'].append(dict(amendment_id=aid, evidence=[], general_context='', verified=False,
                        issues=[{**issue('context', 'RETRIEVAL_SCOPE_NOT_PROCESSED',
                                         'Chỉ truy xuất từng mục sửa đổi có đủ nội dung trước và sau.'),
                                 'amendment_id': aid}]))
            artifact['state'] = 'READY' if artifact['items'] and all(x['verified'] for x in artifact['items']) and not artifact['issues'] else 'PARTIAL'
            for code in artifact['issues']:
                message = CONTEXT_MESSAGES.get(code, 'LightRAG chưa xác minh được; xem trạng thái Context.')
                outcome.warnings.append(issue('context', code, message))
            if any(w['code'] == 'RETRIEVAL_NO_ELIGIBLE_AMENDMENT' for w in outcome.warnings):
                artifact['state'] = 'NOT_RUN'
                artifact['issues'].append('RETRIEVAL_NO_ELIGIBLE_AMENDMENT')
            return outcome
        finally:
            if (server and key and outcome is not None and client and client.ready
                    and client.tracks and all(t['phase'] == 'READY' for t in client.tracks)
                    and not artifact['issues'] and any(x['evidence'] for x in artifact['items'])
                    and not any(issue['code'].startswith(('INDEX_', 'RETRIEVAL_SOURCE_REJECTED'))
                                for x in artifact['items'] for issue in x['issues'])):
                self._retain(key, server)
            elif server:
                notify('CLEANUP')
                cleanup_issues = server.finish()
                artifact['issues'].extend(cleanup_issues)
                if outcome is not None:
                    for code in cleanup_issues:
                        outcome.warnings.append(issue('context', code, 'Chưa xác nhận dọn xong tài nguyên riêng của lượt chạy.'))
                    if cleanup_issues and outcome.status == 'SUCCESS':
                        outcome.status = 'PARTIAL'
            if artifact['issues'] and artifact['state'] == 'READY':
                artifact['state'] = 'PARTIAL'
            with self.state_lock:
                self.comparisons[comparison_id] = artifact
                while len(self.comparisons) > 10:
                    self.comparisons.popitem(last=False)
            if acquired:
                self.gate.release()

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=True)
        try:
            with self.gate:
                issues = self._discard()
            return issues + (self.corpus_server.finish() if self.corpus_server else [])
        finally:
            if self.groq_relay:
                self.groq_relay.close()

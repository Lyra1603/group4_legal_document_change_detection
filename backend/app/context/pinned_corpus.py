"""Read-only pinned index with fresh snapshot checks and report source rebinding.

This adapter does not submit documents, change schemas or claim full-corpus coverage.
"""
from collections import OrderedDict
from copy import deepcopy
from hashlib import sha256
import json
from threading import Lock
from time import monotonic

from .corpus_snapshot import capture_binding, require_binding
from .document_graph import CATALOG_PATH, CORPUS_DIR
from .lightrag_client import RetrievalError
from .context_builder import ContextBuild, _failure
from ..schemas.report_validation import validate_sources


class PinnedCorpusReader:
    def __init__(self, root, binding, client, registry, graph):
        self.root, self.binding, self.client, self.registry = root, binding, client, registry
        self.nodes = {n['id']: n for n in graph['nodes']}
        self.lock = Lock()
        self.evidence_records = OrderedDict()

    def verify(self):
        try:
            require_binding(self.binding, capture_binding(self.root / CORPUS_DIR, self.root / CATALOG_PATH))
        except (OSError, ValueError):
            raise RetrievalError('CORPUS_SNAPSHOT_MISMATCH') from None
        if not self.client.ready:
            raise RetrievalError('INDEX_NOT_READY')

    def coverage(self, document_id):
        return dict(indexed=document_id in self.registry.documents,
                    scope='SELECTED_DOCX_BLOCKS_ONLY', full_document_indexed=False)

    def status(self):
        self.verify()
        return dict(state='READY', source_kind='INDEXED_DOCX', index_scope='SELECTED_DOCX_BLOCKS_ONLY',
                    corpus_snapshot_id=self.binding['snapshot_id'], full_corpus_indexed=False,
                    source_documents=len(self.registry.documents), indexed_blocks=len(self.registry.chunks),
                    sources={}, issues=[])

    def search(self, query, node_id=None, *, deadline=None):
        self.verify()
        if node_id is not None and node_id not in self.registry.documents:
            raise RetrievalError('DOCUMENT_NOT_IN_INDEX_SCOPE')
        if not self.lock.acquire(blocking=False):
            raise RetrievalError('DEMO_BUSY')
        try:
            # Keep search terms bounded for the local 512-token embedding model.
            text = query.strip()[:420]
            if not text:
                raise RetrievalError('QUERY_INVALID')
            # A persistent demo needs a fresh bounded deadline for each query.
            self.client.deadline = min(monotonic() + 90, deadline) if deadline is not None else monotonic() + 90
            raw = self.client.query(text)
            checked = []
            for candidate in raw['chunks']:
                evidence = self.registry.evidence(candidate)
                chunk = self.registry.chunks[candidate['file_path']]
                node = self.nodes[evidence['document_id']]
                payload = dict(**evidence, version=chunk.version,
                               relative_path=node['source']['path'], number=node.get('number'),
                               selected_document=evidence['document_id'] == node_id)
                identity = sha256(json.dumps([self.binding['snapshot_id'],payload],sort_keys=True,
                                             ensure_ascii=False).encode()).hexdigest()
                payload['evidence_id'] = identity
                checked.append(payload)
            if not checked:
                raise RetrievalError('RETRIEVAL_EMPTY_UNCONFIRMED')
            self.verify()  # never release evidence if files changed during query
            for evidence in checked:
                self.evidence_records[evidence['evidence_id']] = deepcopy(evidence)
            while len(self.evidence_records) > 256:
                self.evidence_records.popitem(last=False)
            checked.sort(key=lambda e: not e['selected_document'])
            return dict(state='VERIFIED_FOR_SCOPE', evidence=checked, selected_node_id=node_id,
                        query=text, query_shortened=len(query.strip()) > len(text),
                        source_kind='INDEXED_DOCX', index_scope='SELECTED_DOCX_BLOCKS_ONLY',
                        corpus_snapshot_id=self.binding['snapshot_id'], full_corpus_indexed=False,
                        legal_impact_confirmed=False, relevance_status='NOT_ASSESSED', graph=None)
        except ValueError:
            raise RetrievalError('RETRIEVAL_SOURCE_REJECTED') from None
        finally:
            self.lock.release()

    def evidence(self, evidence_id):
        self.verify()
        value = self.evidence_records.get(evidence_id)
        if value is None:
            raise RetrievalError('EVIDENCE_NOT_RETAINED')
        return deepcopy(value)

    def report_context(self, parsed, deadline=None):
        return PinnedReportContext(self, parsed, deadline)


class PinnedReportContext:
    def __init__(self, reader, parsed, deadline=None):
        self.reader = reader
        self.deadline = deadline
        self.mapping = {}
        self.ambiguous = False
        self.base_bound = False
        self.last_bindings = []
        versions = {c.document_id: c.version for c in reader.registry.chunks.values()}
        for item in parsed:
            digest = sha256(item.document.path.read_bytes()).hexdigest()
            matches = [identity for identity, version in versions.items() if version == digest]
            if len(matches) == 1:
                if matches[0] in self.mapping:
                    self.ambiguous = True
                self.mapping[matches[0]] = item.document.document_id
                if item.document.role == 'BASE': self.base_bound = True
        self.details = {}
        self.attempted = False

    def prepare(self, item, registry):
        try:
            self.reader.verify()
        except RetrievalError as exc:
            return _failure(item, exc.code)
        if self.ambiguous:
            return _failure(item, 'REPORT_SOURCE_MAPPING_AMBIGUOUS')
        if not self.base_bound:
            return _failure(item, 'REPORT_BASE_OUTSIDE_PINNED_SCOPE')
        return ContextBuild(deepcopy(item), [], None)

    def retrieve(self, item, diff, registry):
        query = ' '.join(str(item.get(key) or '') for key in ('target_document','target_locator'))
        query += ' ' + item['instruction']['quote'][:240]
        query += ' ' + str(item.get('before_text') or '')[:80]
        query += ' ' + str(item.get('after_text') or '')[:80]
        try:
            self.attempted = True
            result = self.reader.search(query, deadline=self.deadline)
            value = deepcopy(item)
            evidence, bindings, omitted = [], [], []
            for ref in result['evidence']:
                mapped = self.mapping.get(ref['document_id'])
                if mapped is None:
                    omitted.append(ref['document_id'])
                    continue
                target = dict(document_id=mapped, source_refs=ref['source_refs'], quote=ref['quote'])
                validate_sources(target, registry.documents)
                evidence.append(target)
                bindings.append(dict(corpus_document_id=ref['document_id'], report_document_id=mapped,
                                     version=ref['version'], evidence_id=ref['evidence_id'],
                                     source_refs=ref['source_refs'],quote_sha256=sha256(ref['quote'].encode()).hexdigest()))
            if not evidence:
                return _failure(item, 'RETRIEVAL_HAS_NO_BOUND_REPORT_SOURCE')
            for ref in evidence:
                if ref not in value['context']['evidence']:
                    value['context']['evidence'].append(ref)
            extra = '\n'.join(f"[{r['document_id']} / {', '.join(r['source_refs'])}] {r['quote']}" for r in evidence)
            value['context']['general_context'] = '\n'.join(filter(None,[value['context']['general_context'],extra]))
            validate_sources(value['context'],registry.documents)
            value['needs_review'] = True
            reason = 'Ngữ cảnh chỉ từ các đoạn đã index; chưa xác nhận đủ toàn văn hoặc tác động gián tiếp.'
            value['review_reason'] = ' '.join(filter(None,[value['review_reason'],reason]))
            self.details[item['amendment_id']] = dict(source_bindings=bindings,
                omitted_documents=sorted(set(omitted)), corpus_snapshot_id=self.reader.binding['snapshot_id'])
            return ContextBuild(value,[],result,tuple(evidence))
        except (RetrievalError,ValueError) as exc:
            return _failure(item,exc.code if isinstance(exc,RetrievalError) else 'REPORT_SOURCE_REBINDING_FAILED')

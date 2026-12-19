"""Separate, source-bound V1 → B candidate retrieval for a pinned LightRAG index."""
from time import monotonic

from .lightrag_client import RetrievalError

INDEX_SCOPE = 'SELECTED_DOCX_BLOCKS_ONLY'
MAX_CANDIDATES = 5


def status(state, *, issue=None, **fields):
    return dict(state=state, issue=issue, candidates=[], legal_impact_confirmed=False,
                relevance_status='NOT_ASSESSED', **fields)


def seed_from(comparison):
    rows = comparison['report']['results']
    for row in rows:
        amendment = row['amendment']
        before = str(amendment.get('before_text') or '').strip()
        if (not row.get('text_diff') or not before or
                amendment.get('applicability') == 'OTHER_DOCUMENT'):
            continue
        if not any(e.get('document_id') == 'v1' and e.get('quote') and e.get('source_refs')
                   for e in amendment.get('evidence', ())):
            continue
        return dict(amendment_id=amendment['amendment_id'],
                    locator=amendment.get('target_locator') or '', before=before)
    return None


def find_semantic_neighbors(reader, number, comparison, graph):
    """Query only with the changed V1 text, and keep B out of the comparison evidence."""
    bound = comparison['source_bindings']
    v1_hash, s_hash = bound['v1']['content_sha256'], bound['s']['content_sha256']
    v1_ids = {chunk.document_id for chunk in reader.registry.chunks.values()
              if chunk.version == v1_hash and reader.nodes[chunk.document_id].get('number') == number}
    meta = dict(comparison_id=comparison['report']['comparison_id'],
                index_scope=INDEX_SCOPE, corpus_snapshot_id=reader.binding['snapshot_id'],
                full_corpus_indexed=False)
    if len(v1_ids) != 1:
        return status('NOT_RUN', issue='V1_OUTSIDE_INDEX_SCOPE', **meta)
    v1_id, = v1_ids
    seed = seed_from(comparison)
    if seed is None:
        return status('NOT_RUN', issue='V1_CHANGED_SOURCE_REQUIRED', **meta)
    seed_data = dict(amendment_id=seed['amendment_id'], locator=seed['locator'],
                     document_id=v1_id, number=number)
    query = ' '.join(f"{number} {seed['locator']} {seed['before']}".split())[:420]
    try:
        result = reader.search(query, node_id=v1_id, deadline=monotonic() + 40)
    except RetrievalError as exc:
        if exc.code == 'RETRIEVAL_EMPTY_UNCONFIRMED':
            return status('NO_CANDIDATE', issue=exc.code, seed=seed_data, retrieval_attempted=True, **meta)
        return status('UNAVAILABLE', issue=exc.code, seed=seed_data, **meta)
    candidates = {}
    for row in result['evidence']:
        b_id = row['document_id']
        if (b_id == v1_id or row.get('number') == number or
                row.get('version') in {v1_hash, s_hash} or not row.get('number') or
                not row.get('evidence_id') or not row.get('source_refs') or not row.get('quote')):
            continue
        if b_id in candidates:
            continue
        curated_edge = any(e['relation'] == 'SEMANTIC' and
                           {e['source_id'], e['target_id']} == {v1_id, b_id}
                           for e in graph.incident.get(v1_id, ()))
        candidates[b_id] = {**row, 'source_verified': True, 'curated_semantic_edge': curated_edge}
        if len(candidates) >= MAX_CANDIDATES:
            break
    value = status('CANDIDATES' if candidates else 'NO_CANDIDATE', seed=seed_data,
                   retrieval_attempted=True, **meta)
    value['candidates'] = list(candidates.values())
    return value

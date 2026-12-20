"""Separate, source-bound V1 → B candidate retrieval for a pinned LightRAG index."""
from time import monotonic

from .lightrag_client import RetrievalError

INDEX_SCOPE = 'SELECTED_DOCX_BLOCKS_ONLY'
MAX_CANDIDATES = 5


def status(state, *, issue=None, **fields):
    return dict(state=state, issue=issue, candidates=[], legal_impact_confirmed=False,
                relevance_status='NOT_ASSESSED', **fields)


def seed_from(comparison, amendment_id=None):
    rows = comparison['report']['results']
    for row in rows:
        amendment = row['amendment']
        if amendment_id is not None and amendment['amendment_id'] != amendment_id:
            continue
        before = str(amendment.get('before_text') or '').strip()
        added = amendment.get('operation') == 'ADD'
        search_text = str(amendment.get('after_text') or '').strip() if added else before
        if (not row.get('text_diff') or not search_text or
                amendment.get('applicability') == 'OTHER_DOCUMENT'):
            continue
        refs = {ref for e in amendment.get('evidence', ()) if e.get('document_id') == 'v1' and e.get('quote')
                for ref in e.get('source_refs', ())}
        if not refs:
            continue
        changes = row['text_diff'].get('changes') or []
        fragments = []
        for change in changes:
            side = 'new' if added or not change.get('old_text') else 'old'
            content = str(amendment.get('after_text' if side == 'new' else 'before_text') or '')
            start, end = change.get(side + '_start'), change.get(side + '_end')
            if isinstance(start, int) and isinstance(end, int):
                fragment = content[max(0, start - 80):min(len(content), end + 80)]
            else:
                fragment = change.get(side + '_text') or ''
            if fragment.strip():
                fragments.append(fragment.strip())
        return dict(amendment_id=amendment['amendment_id'], refs=refs,
                    operation=amendment.get('operation'),
                    query_text=' '.join(fragments) or search_text, search_text=search_text,
                    locator=amendment.get('target_locator') or '', before=before)
    return None


def verified_edges(graph, v1_id, v1_hash, seed):
    old = ' '.join(seed['before'].split())
    if len(old) < 14:
        return []
    rows = []
    for edge in graph.incident.get(v1_id, ()):
        if edge['relation'] != 'SEMANTIC':
            continue
        proof = next((entry for entry in edge.get('evidence', ())
                      if entry['document_id'] == v1_id and entry.get('version_sha256') == v1_hash
                      and seed['refs'].intersection(entry['source_refs'])), None)
        quote = ' '.join(proof['quote'].split()) if proof else ''
        if len(quote) < 14 or (quote not in old and old not in quote):
            continue
        b_id = edge['target_id'] if edge['source_id'] == v1_id else edge['source_id']
        other = graph.nodes.get(b_id, {})
        rows.append(dict(id=edge['id'], number=other.get('number') or other.get('number_raw') or b_id,
                         rule_id=edge.get('rule_id'), evidence=edge['evidence'][:2],
                         impact_status='NOT_ASSESSED', directed=edge.get('directed', False),
                         semantic_basis=edge.get('semantic_basis', 'ATTRIBUTE_RULE'),
                         dependency_role=('B_DEPENDS_ON_V1' if edge['target_id'] == v1_id else 'V1_DEPENDS_ON_B')
                         if edge.get('directed') else 'DIRECTION_NOT_ESTABLISHED'))
        if len(rows) >= MAX_CANDIDATES:
            break
    return rows


def find_semantic_neighbors(reader, number, comparison, graph, amendment_id=None):
    """Keep graph proof and provider candidates separate from comparison evidence."""
    bound = comparison['source_bindings']
    v1_hash, s_hash = bound['v1']['content_sha256'], bound['s']['content_sha256']
    graph_ids = {node_id for node_id, node in getattr(graph, 'nodes', {}).items()
                 if (node.get('version') or {}).get('snapshot_sha256') == v1_hash and node.get('number') == number}
    indexed_ids = {chunk.document_id for chunk in reader.registry.chunks.values()
                   if chunk.version == v1_hash and reader.nodes[chunk.document_id].get('number') == number} if reader else set()
    binding = reader.binding if reader else getattr(graph, 'corpus_binding', None) or {}
    meta = dict(comparison_id=comparison['report']['comparison_id'],
                index_scope=INDEX_SCOPE if reader else None, corpus_snapshot_id=binding.get('snapshot_id'),
                full_corpus_indexed=False, amendment_id=amendment_id,
                search_scope='SELECTED_AMENDMENT' if amendment_id else 'FIRST_ELIGIBLE_AMENDMENT')
    seed = seed_from(comparison, amendment_id)
    if seed is None:
        return status('NOT_RUN', issue='V1_CHANGED_SOURCE_REQUIRED', **meta)
    meta['seed'] = dict(amendment_id=seed['amendment_id'], locator=seed['locator'], number=number)
    if len(graph_ids) == 1:
        graph_id, = graph_ids
        meta['verified_graph_edges'] = verified_edges(graph, graph_id, v1_hash, seed)
    if len(indexed_ids) != 1:
        issue = 'V1_OUTSIDE_INDEX_SCOPE' if reader else 'SEMANTIC_B_INDEX_REQUIRED'
        return status('NOT_RUN', issue=issue, **meta)
    v1_id, = indexed_ids
    meta['seed']['document_id'] = v1_id
    query = ' '.join(f"{number} {seed['locator']} {seed['query_text']}".split())[:420]
    try:
        result = reader.search(query, node_id=v1_id, deadline=monotonic() + 40)
    except RetrievalError as exc:
        if exc.code == 'RETRIEVAL_EMPTY_UNCONFIRMED':
            return status('NO_CANDIDATE', issue=exc.code, retrieval_attempted=True, **meta)
        return status('UNAVAILABLE', issue=exc.code, **meta)
    candidates = {}
    for row in result['evidence']:
        b_id = row['document_id']
        if (b_id == v1_id or row.get('number') == number or
                row.get('version') in {v1_hash, s_hash} or not row.get('number') or
                not row.get('evidence_id') or not row.get('source_refs') or not row.get('quote')):
            continue
        if b_id in candidates:
            continue
        candidates[b_id] = {**row, 'source_verified': True}
        if len(candidates) >= MAX_CANDIDATES:
            break
    value = status('CANDIDATES' if candidates else 'NO_CANDIDATE',
                   retrieval_attempted=True, **meta)
    value['candidates'] = list(candidates.values())
    return value

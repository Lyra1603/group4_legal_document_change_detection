"""Find source-bound neighbors through graph edges and pinned or catalogued indexes."""
from time import monotonic

from .lightrag_client import RetrievalError
from .civil_semantic_graph import extract_block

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
        if not refs and not (added and any(
                e.get('document_id') == 's' and e.get('source_refs') and search_text in e.get('quote', '')
                for e in amendment.get('evidence', ()))):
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
        rows.append(dict(id=edge['id'], document_id=b_id, number=other.get('number') or other.get('number_raw') or b_id,
                         rule_id=edge.get('rule_id'), evidence=edge['evidence'][:2],
                         impact_status='NOT_ASSESSED', directed=edge.get('directed', False),
                         semantic_basis=edge.get('semantic_basis', 'ATTRIBUTE_RULE'),
                         dependency_role=('B_DEPENDS_ON_V1' if edge['target_id'] == v1_id else 'V1_DEPENDS_ON_B')
                         if edge.get('directed') else 'DIRECTION_NOT_ESTABLISHED'))
        if len(rows) >= MAX_CANDIDATES:
            break
    return rows


def second_hop_reviews(graph, base_id, edges):
    """Surface paths for review only when the same B source is used at both hops."""
    paths = []
    for first in edges:
        if first['dependency_role'] != 'B_DEPENDS_ON_V1':
            continue
        middle = first['document_id']
        source = next((e for e in first['evidence'] if e['document_id'] == middle), None)
        if not source or not source.get('version_sha256'):
            continue
        for edge in graph.incident.get(middle, ()):
            last = edge['source_id']
            if (edge.get('dependency_direction') != 'SOURCE_DEPENDS_ON_TARGET'
                    or edge['relation'] != 'SEMANTIC' or edge['target_id'] != middle
                    or last in (base_id, middle)):
                continue
            if not any(e['document_id'] == middle and e.get('version_sha256') == source['version_sha256']
                       and set(e['source_refs']).intersection(source['source_refs'])
                       and (e['quote'] in source['quote'] or source['quote'] in e['quote'])
                       for e in edge['evidence']):
                continue
            paths.append(dict(via=middle, document_id=last, number=graph.nodes[last].get('number'),
                              edge_ids=[first['id'], edge['id']], evidence=edge['evidence'],
                              status='NEEDS_REVIEW'))
            if len(paths) >= MAX_CANDIDATES:
                return paths
    return paths


def find_semantic_neighbors(reader, number, comparison, graph, amendment_id=None, *, corpus_query=None):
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
    item = next(row['amendment'] for row in comparison['report']['results']
                if row['amendment']['amendment_id'] == seed['amendment_id'])
    old = extract_block(item.get('before_text') or '')
    new = extract_block(item.get('after_text') or '')
    meta['changed_attributes'] = {key: dict(before=old[key], after=new[key]) for key in old
                                  if old[key].get('value') != new[key].get('value')}
    if len(graph_ids) == 1:
        graph_id, = graph_ids
        meta['verified_graph_edges'] = verified_edges(graph, graph_id, v1_hash, seed)
        for edge in meta['verified_graph_edges']:
            if edge['dependency_role'] != 'B_DEPENDS_ON_V1':
                continue
            b_id = edge['document_id']
            version = graph.nodes[b_id].get('version') or {}
            proof = next((e for e in edge['evidence'] if e['document_id'] == b_id
                          and e.get('version_sha256') and e['version_sha256'] == version.get('snapshot_sha256')), None)
            if proof and proof['version_sha256'] not in (v1_hash, s_hash) and edge['number'] != number:
                edge['dependent_source'] = dict(document_id=b_id, number=edge['number'],
                    quote=proof['quote'], source_refs=proof['source_refs'], version=proof['version_sha256'],
                    effective_from=version.get('effective_date_reported'),
                    effective_to=version.get('expiry_date_reported'), source_verified=True)
        meta['second_hop_reviews'] = second_hop_reviews(graph, graph_id, meta['verified_graph_edges'])
        meta['incoming_references'] = [
            dict(document_id=edge['source_id'], number=graph.nodes[edge['source_id']].get('number'),
                 relation=edge['relation'], evidence=edge.get('evidence', []), needs_review=True)
            for edge in graph.incident.get(graph_id, ())
            if edge['target_id'] == graph_id and edge['relation'] in ('CITES', 'BASIS')
            and edge.get('evidence') and edge['source_id'] in graph.nodes
            and (graph.nodes[edge['source_id']].get('version') or {}).get('snapshot_sha256') != s_hash
        ]
    if corpus_query and not reader:
        indexed_ids = graph_ids
        meta['index_scope'] = 'INDEXED_DOCX'
    if len(indexed_ids) != 1:
        issue = 'V1_OUTSIDE_INDEX_SCOPE' if reader or corpus_query else 'SEMANTIC_B_INDEX_REQUIRED'
        return status('NOT_RUN', issue=issue, **meta)
    v1_id, = indexed_ids
    meta['seed']['document_id'] = v1_id
    query = ' '.join(f"{number} {seed['locator']} {seed['query_text']}".split())[:420]
    try:
        if reader:
            result = reader.search(query, node_id=v1_id, deadline=monotonic() + 40)
        else:
            result = corpus_query(query, deadline=monotonic() + 40)
            if not meta['corpus_snapshot_id'] or result.get('corpus_snapshot_id') != meta['corpus_snapshot_id']:
                raise RetrievalError('CORPUS_SNAPSHOT_MISMATCH')
            meta['index_snapshot_id'] = result['snapshot_id']
    except RetrievalError as exc:
        if exc.code in ('RETRIEVAL_EMPTY_UNCONFIRMED', 'RETRIEVAL_EMPTY'):
            return status('NO_CANDIDATE', issue=exc.code, retrieval_attempted=True, **meta)
        return status('UNAVAILABLE', issue=exc.code, **meta)
    except (ValueError, OSError, KeyError):
        return status('UNAVAILABLE', issue='RETRIEVAL_SOURCE_REJECTED', **meta)
    candidates = {}
    for row in result['evidence']:
        b_id = row['document_id']
        if not reader:
            node = graph.nodes.get(b_id)
            if (not node or not row.get('version')
                    or (node.get('version') or {}).get('snapshot_sha256') != row['version']):
                continue
            row = {**row, 'number': node.get('number')}
        if (b_id == v1_id or row.get('number') == number or
                row.get('version') in {v1_hash, s_hash} or not row.get('number') or
                (reader and not row.get('evidence_id')) or not row.get('source_refs') or not row.get('quote')):
            continue
        if b_id in candidates:
            continue
        version = (graph.nodes.get(b_id) or {}).get('version') or {}
        candidates[b_id] = {**row, 'source_verified': True,
                            'effective_from': version.get('effective_date_reported'),
                            'effective_to': version.get('expiry_date_reported')}
        if len(candidates) >= MAX_CANDIDATES:
            break
    value = status('CANDIDATES' if candidates else 'NO_CANDIDATE',
                   retrieval_attempted=True, **meta)
    value['candidates'] = list(candidates.values())
    return value

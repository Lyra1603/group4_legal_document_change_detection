"""Compare offline direct graph exports. A graph delta does not establish legal effect."""
from collections import defaultdict
from hashlib import sha256
import json
import re
from pathlib import PurePosixPath

from .corpus_document_graph import RELATIONS
from .corpus_snapshot import FORMAT
from .document_graph import CORPUS_DIR


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _source_evidence(record, source_id):
    refs = record['source_refs']
    return (record['document_id'] == source_id and bool(record['quote'].strip())
            and isinstance(refs, list) and len(refs) == 1
            and re.fullmatch(r'block:[1-9][0-9]*', refs[0]))


def _index(graph):
    binding = graph['corpus_binding']
    payload = {field: binding[field] for field in ('format', 'catalog_sha256', 'files')}
    if (payload['format'] != FORMAT or payload['catalog_sha256'] != graph['catalog_sha256']
            or sha256(_canonical(payload).encode()).hexdigest() != binding['snapshot_id']):
        raise ValueError('Invalid corpus binding')
    files = {entry['path']: entry['sha256'] for entry in payload['files']}
    nodes = {node['id']: node for node in graph['nodes']}
    if len(nodes) != len(graph['nodes']) or len(files) != len(payload['files']):
        raise ValueError('Duplicate document ID or snapshot path')
    for node in nodes.values():
        if node['full_text_status'] == 'AVAILABLE':
            path = PurePosixPath(node['source']['path']).relative_to(CORPUS_DIR).as_posix()
            if not files.get(path) or files[path] != node['version']['snapshot_sha256']:
                raise ValueError('Document version differs from snapshot')

    # Group occurrences by directed relation and locator. Sequential export IDs
    # and ordering can change simply because an unrelated file was added.
    edges = defaultdict(list)
    for edge in graph['edges']:
        source, target = edge['source_id'], edge['target_id']
        relation = edge['relation']
        evidence = edge['evidence']
        required = {'SCOPED_BY_HEADING': 2, 'EXPLICIT_TEXT': 1}.get(edge['basis'])
        if (nodes[source]['full_text_status'] != 'AVAILABLE' or target not in nodes
                or source == target or relation not in RELATIONS or len(evidence) != required
                or any(not _source_evidence(item, source) for item in evidence)):
            raise ValueError('Invalid direct edge or source evidence')
        expected = 'OUTSIDE_CATALOG' if target.startswith('number:') else 'MATCHED_CATALOG_NUMBER'
        if edge['target_resolution'] != expected:
            raise ValueError('Resolution disagrees with target identity')
        if required == 2:
            instruction, heading = (int(e['source_refs'][0].split(':')[1]) for e in evidence)
            if heading >= instruction:
                raise ValueError('Heading must precede its scoped instruction')
        scope = edge['scope']
        if scope is not None and (not isinstance(scope, list) or not all(isinstance(x, str) for x in scope)):
            raise ValueError('Invalid direct edge scope')
        key = source, target, relation, tuple(scope or ())
        edges[key].append(dict(basis=edge['basis'], evidence=evidence,
                               target_resolution=edge['target_resolution']))
    for occurrences in edges.values():
        occurrences.sort(key=_canonical)
    provenance = dict(dataset=graph['dataset'], revision=graph['revision'],
                      snapshot_id=binding['snapshot_id'], catalog_sha256=graph['catalog_sha256'],
                      extraction_version=graph.get('extraction_version'))
    return nodes, edges, provenance


def _versions(nodes, source, target):
    return {key: (nodes[key].get('version') or {}).get('snapshot_sha256')
            for key in (source, target) if key in nodes}


def compare_corpus_graphs(before, after):
    """Compare by dataset/external node ID, never by title or a guessed alias."""
    try:
        old_nodes, old_edges, old = _index(before)
        new_nodes, new_edges, new = _index(after)
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError('Expected two complete corpus graph exports') from exc
    if old['dataset'] != new['dataset']:
        raise ValueError('Different datasets cannot be compared by document ID')
    nodes = {'added': [], 'removed': [], 'changed': []}
    for key in sorted(old_nodes.keys() | new_nodes.keys()):
        left, right = old_nodes.get(key), new_nodes.get(key)
        if left is None:
            nodes['added'].append(right)
        elif right is None:
            nodes['removed'].append(left)
        elif left != right:
            fields = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
            if fields:
                nodes['changed'].append(dict(id=key, fields=fields, before=left, after=right))
    links = {'added': [], 'removed': [], 'evidence_changed': []}
    for key in sorted(old_edges.keys() | new_edges.keys()):
        left, right = old_edges.get(key, []), new_edges.get(key, [])
        if left == right:
            continue
        kind = 'evidence_changed' if left and right else 'added' if right else 'removed'
        source, target, relation, scope = key
        links[kind].append(dict(source_id=source, target_id=target, relation=relation,
                                scope=list(scope) or None, before=left, after=right,
                                before_sha256=_versions(old_nodes, source, target),
                                after_sha256=_versions(new_nodes, source, target)))
    return dict(before=old, after=new, legal_effect_verified=False, source_files_reopened=False,
                summary=dict(nodes={k: len(v) for k, v in nodes.items()},
                             relations={k: len(v) for k, v in links.items()},
                             same_snapshot=old['snapshot_id'] == new['snapshot_id'],
                             same_extractor=(old['extraction_version'] == new['extraction_version']
                                             if old['extraction_version'] and new['extraction_version'] else None)),
                nodes=nodes, relations=links)

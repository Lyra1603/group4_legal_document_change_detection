"""Build a download queue without changing the candidate catalogue."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import hashlib

from download_relationships import DATA, ROOT, rows


def available(catalog, corpus, root):
    """Require a unique successful catalogue mapping and matching file digest."""
    audit = corpus.parent / 'corpus_quality_audit.csv'
    hashes = {}
    if audit.is_file():
        for item in rows(audit):
            if item['download_status'] == 'success':
                key = item['id'], item['docx_filename']
                hashes.setdefault(key, set()).add(item['docx_sha256'])
    corpus = corpus.resolve()
    paths = {}
    for identity, row in catalog.items():
        if row.get('download_status') != 'success' or not row.get('download_path'):
            continue
        path = (root / row['download_path']).resolve()
        if path.is_relative_to(corpus) and path.suffix.lower() == '.docx':
            paths[identity] = path
    owners = Counter(paths.values())
    for identity, path in paths.items():
        if owners[path] != 1 or not path.is_file():
            continue
        expected = set(hashes.get((identity, path.name), ()))
        if catalog[identity].get('docx_sha256'):
            expected.add(catalog[identity]['docx_sha256'])
        if len(expected) != 1:
            continue
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest in expected:
            yield identity


def priorities(edges, candidates, present):
    selected = {}

    def add(identity, priority, reason):
        if identity not in present and (identity not in selected or priority < selected[identity][0]):
            selected[identity] = priority, reason

    for edge in edges:
        a, b, kind = edge['source_id'], edge['target_id'], edge['relation']
        if not a or not b or a == b or b not in candidates:
            continue
        reason = f'{a} {kind} {b}'
        if kind in ('AMENDS', 'SUPPLEMENTS'):
            if a in candidates:
                add(a, 1, reason)
                add(b, 1, reason)
            else:
                add(a, 2, reason)
        elif kind == 'CONSOLIDATES':
            add(a, 3, reason)
    return selected


def build(folder, data=DATA, root=ROOT):
    catalog = {r['id']:r for r in rows(data/'ung_vien_dan_su.csv')}
    present = set(available(catalog, data/'lightrag', root))
    selected = priorities(rows(folder/'relationships.csv'), catalog, present)
    meta = {r['id']:r for r in rows(data/'metadata.csv') if r['id'] in selected}
    if selected.keys() - meta.keys():
        raise ValueError('Queue contains IDs missing from metadata')
    with (data/'metadata.csv').open(encoding='utf-8-sig', newline='') as stream:
        columns = next(csv.reader(stream))
    if len(columns) != 17:
        raise ValueError('Expected 17 metadata columns')
    with (folder/'relation_queue.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns + ['relation_priority','relation_reason'])
        writer.writeheader()
        for identity in sorted(selected, key=lambda i: (selected[i][0], i)):
            priority, reason = selected[identity]
            writer.writerow(dict(meta[identity], relation_priority=priority, relation_reason=reason))
    return Counter(p for p, _ in selected.values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=ROOT/'runtime'/'relationships')
    print(build(parser.parse_args().folder))

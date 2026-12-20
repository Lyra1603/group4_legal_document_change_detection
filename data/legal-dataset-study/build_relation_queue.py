"""Build a download queue without changing the candidate catalogue."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import re

from download_relationships import DATA, ROOT, rows


def available(catalog, corpus, root):
    names = {p.name.casefold() for p in corpus.rglob('*.docx')}
    for identity, row in catalog.items():
        path = Path(row.get('download_path') or '.')
        number = re.sub(r'\s+', '', row['so_ky_hieu']).replace('–','-').replace('—','-')
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', number).casefold()
        if ((path.suffix.lower() == '.docx' and (root/path).is_file())
                or f'vbpl-{identity}.docx' in names or f'{safe}-{identity}.docx' in names
                or (safe and f'{safe}.docx' in names)):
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
    parser.add_argument('--folder', type=Path, default=DATA)
    print(build(parser.parse_args().folder))

"""Find candidate consolidations. Metadata alone never constitutes review."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import re

from download_relationships import DATA, ROOT, rows

FIELDS = ['v1_id', 's_id', 'vbhn_id', 'v1_number', 's_number', 'vbhn_number',
          's_type', 'directive_estimate', 'preferred']


def triples(edges, missing, metadata):
    members = defaultdict(set)
    changes = set()
    for edge in edges:
        a, b = edge['source_id'], edge['target_id']
        if edge['relation'] == 'CONSOLIDATES':
            members[a].add(b)
        elif edge['relation'] in ('AMENDS', 'SUPPLEMENTS'):
            changes.add((a, b))
    incomplete = {e['source_id'] for e in missing if e['relation'] == 'CONSOLIDATES'}
    for v, sources in members.items():
        if v in incomplete or len(sources) != 2 or v in sources:
            continue
        if not (sources | {v}) <= metadata.keys():
            continue
        if metadata[v]['loai_van_ban'].casefold() != 'văn bản hợp nhất':
            continue
        x, y = sorted(sources)
        if ((x, y) in changes) == ((y, x) in changes):
            continue
        base, amendment = (y, x) if (x, y) in changes else (x, y)
        yield base, amendment, v


def rank(trios, metadata, estimates, civil_ids=frozenset()):
    result = []
    for base, amendment, v in trios:
        kind = metadata[amendment]['loai_van_ban']
        n = estimates.get(amendment)
        preferred = kind in ('Thông tư', 'Nghị định')
        priority = 0 if preferred and n is not None and 3 <= n <= 15 else 1 if preferred else 2
        scope = (base not in civil_ids, amendment not in civil_ids)
        result.append(((*scope, priority), [base, amendment, v,
                                  *(metadata[i]['so_ky_hieu'] for i in (base, amendment, v)),
                                  kind, n, int(priority == 0)]))
    return [row for _, row in sorted(result, key=lambda pair: (pair[0], pair[1][:3]))]


def estimate(text):
    # Ranking only. Gold labels must be checked against all three documents.
    return len(re.findall(r'(?im)^\s*(?:điều\s+\d+[a-zđ]?|[0-9]+|[a-zđ])[.)]\s*'
                          r'(?:sửa đổi|bổ sung|bãi bỏ|thay thế|thay cụm từ)\b', text))


def has_sources(trio, metadata, texts):
    base, amendment, consolidated = trio
    files = [texts/f'{i}.txt' for i in trio]
    if not all(p.is_file() and p.stat().st_size for p in files):
        return False
    body = re.sub(r'\s+', '', files[-1].read_text(encoding='utf-8-sig')).casefold()
    for i in (base, amendment):
        number = re.sub(r'\s+', '', metadata[i]['so_ky_hieu']).casefold()
        if not number or number not in body:
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--relations', type=Path, default=ROOT/'runtime/relationships')
    parser.add_argument('--texts', type=Path, help='Optional directory of S texts named <id>.txt')
    parser.add_argument('--require-sources', action='store_true',
                        help='Require all three text files and both numbers in VBHN')
    parser.add_argument('--output', type=Path, default=ROOT/'runtime/gold-candidates.csv')
    parser.add_argument('--downloads', type=Path, help='Write a separate, deduplicated downloader CSV')
    parser.add_argument('--limit', type=int, help='Maximum number of triples to select')
    args = parser.parse_args()
    if args.require_sources and not args.texts:
        parser.error('--require-sources requires --texts')
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    if args.downloads and args.downloads.resolve() == args.output.resolve():
        parser.error('Use separate paths for the triples and downloader input')
    metadata = {r['id']: r for r in rows(DATA/'metadata.csv')}
    cases = list(triples(rows(args.relations/'relationships.csv'),
                         rows(args.relations/'missing_relationships.csv'), metadata))
    estimates = {}
    if args.require_sources:
        cases = [t for t in cases if has_sources(t, metadata, args.texts)]
    if args.texts:
        for identity in {s for _, s, _ in cases}:
            file = args.texts/f'{identity}.txt'
            if file.is_file():
                estimates[identity] = estimate(file.read_text(encoding='utf-8-sig'))
    catalog = {r['id']: r for r in rows(DATA/'ung_vien_dan_su.csv')}
    ranked = rank(cases, metadata, estimates, catalog)[:args.limit]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS + ['id', 'title', 'so_ky_hieu', 'v1_in_civil', 's_in_civil'])
        for row in ranked:
            vbhn = metadata[row[2]]
            writer.writerow(row + [row[2], vbhn['title'], vbhn['so_ky_hieu'],
                                   int(row[0] in catalog), int(row[1] in catalog)])
    if args.downloads:
        from build_relation_queue import available
        present = set(available(catalog, DATA/'lightrag', ROOT))
        selected = dict.fromkeys(i for row in ranked for i in row[:3] if i not in present)
        args.downloads.parent.mkdir(parents=True, exist_ok=True)
        with args.downloads.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(next(iter(metadata.values()))))
            writer.writeheader()
            writer.writerows(metadata[i] for i in selected)
    print(len(ranked), 'candidates', args.output)


if __name__ == '__main__':
    main()

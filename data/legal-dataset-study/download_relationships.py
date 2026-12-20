"""Normalize directed VBPL edges from the pinned HF snapshot."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.request import urlopen
import shutil

DATA = Path(__file__).resolve().parent / 'data'
ROOT = DATA.parents[2]
REVISION = '8977887f17be2defae4c5171d55562e1cde7d695'
URL = f'https://huggingface.co/datasets/th1nhng0/vietnamese-legal-documents/resolve/{REVISION}/data/relationships.parquet'
DIGEST = '2cdb628b4dfdc92e33d234785f80378d0b99418c7711adcbe6402ade98b57ffb'
DIRECT = {
    'Sửa đổi, bổ sung': 'AMENDS', 'Sửa đổi': 'AMENDS', 'Bổ sung': 'SUPPLEMENTS',
    'Văn bản được sửa đổi': 'AMENDS', 'Văn bản được bổ sung': 'SUPPLEMENTS',
    'Thay thế': 'REPLACES', 'Bãi bỏ': 'REPEALS', 'Hợp nhất': 'CONSOLIDATES',
    'Quy định chi tiết, hướng dẫn thi hành': 'GUIDES', 'Hướng dẫn áp dụng': 'GUIDES',
    'Văn bản được HD, QĐ chi tiết': 'GUIDES',
}
INVERSE = {'Văn bản sửa đổi': 'AMENDS', 'Văn bản bổ sung': 'SUPPLEMENTS',
           'Văn bản HD, QĐ chi tiết': 'GUIDES'}
FIELDS = ('source_id','target_id','relation','raw_label','source_number','target_number',
          'source_candidate','target_candidate')


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        yield from csv.DictReader(stream)


def parquet_rows(path):
    import pyarrow.parquet as pq
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != DIGEST:
            raise ValueError('Unexpected relationships.parquet SHA-256')
    for batch in pq.ParquetFile(path).iter_batches(columns=['doc_id','other_doc_id','relationship']):
        yield from zip(*(col.to_pylist() for col in batch.columns))


def regex_edges(graph):
    ids = {n['id']: str(n['dataset_id']) for n in graph['nodes'] if n.get('dataset_id')}
    return {(ids[e['source_id']], ids[e['target_id']], e['relation']) for e in graph['edges']
            if e['source_id'] in ids and e['target_id'] in ids
            and e['relation'] in ('AMENDS','SUPPLEMENTS','REPEALS')}


def normalize(records, numbers, candidates, graph, output):
    seen, comparable = set(), set()
    counts, other = Counter(), Counter()
    missing = duplicates = 0
    regex = regex_edges(graph)
    output.mkdir(parents=True, exist_ok=True)
    with (output/'relationships.csv').open('w', encoding='utf-8-sig', newline='') as out, \
         (output/'missing_relationships.csv').open('w', encoding='utf-8-sig', newline='') as bad:
        writer, review = csv.writer(out), csv.writer(bad)
        writer.writerow(FIELDS)
        review.writerow((*FIELDS,'missing_side'))
        for source, target, raw in records:
            source, target, raw = str(source or '').strip(), str(target or '').strip(), raw or ''
            label = ' '.join(raw.split())
            if label in INVERSE:
                source, target = target, source
            kind = INVERSE.get(label, DIRECT.get(label, 'OTHER'))
            key = source, target, raw
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            a, b = source in candidates, target in candidates
            row = (source,target,kind,raw,numbers.get(source,''),numbers.get(target,''),int(a),int(b))
            if source not in numbers or target not in numbers:
                missing += 1
                review.writerow((*row, ','.join(side for side, i in [('source',source),('target',target)]
                                                if i not in numbers)))
                continue
            writer.writerow(row)
            counts[kind] += 1
            if kind == 'OTHER':
                other[raw] += 1
            if a and b and kind in ('AMENDS','SUPPLEMENTS','REPEALS'):
                comparable.add((source,target,kind))
    union = len(comparable | regex)
    common = len(comparable & regex)
    return dict(revision=REVISION, edges_by_type=dict(counts), other_labels=dict(other),
                missing_metadata=missing, duplicates=duplicates,
                comparison=dict(key='source_id,target_id,relation', hf=len(comparable), regex=len(regex),
                                common=common, hf_only=len(comparable-regex), regex_only=len(regex-comparable),
                                overlap_ratio=common/union if union else None,
                                difference_ratio=(union-common)/union if union else None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parquet', type=Path)
    parser.add_argument('--graph', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT/'runtime'/'relationships')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.dry_run:
        print(args.parquet or URL, '->', args.output)
        return
    import sys
    sys.path.insert(0, str(ROOT))
    if args.graph:
        from backend.app.context.corpus_document_graph import CATALOG_PATH, CORPUS_DIR
        from backend.app.context.corpus_snapshot import capture_binding, require_binding
        graph = json.loads(args.graph.read_text(encoding='utf-8-sig'))
        require_binding(graph['corpus_binding'], capture_binding(ROOT/CORPUS_DIR, ROOT/CATALOG_PATH))
    else:
        from backend.app.context.corpus_document_graph import build_corpus_graph
        graph, _ = build_corpus_graph(ROOT)
    numbers = {r['id']:r['so_ky_hieu'] for r in rows(DATA/'metadata.csv')}
    candidates = {r['id'] for r in rows(DATA/'ung_vien_dan_su.csv')}
    with tempfile.TemporaryDirectory() as temp:
        path = args.parquet or Path(temp)/'relationships.parquet'
        if not args.parquet:
            with urlopen(URL, timeout=120) as response, path.open('wb') as dest:
                shutil.copyfileobj(response, dest)
        report = normalize(parquet_rows(path), numbers, candidates, graph, args.output)
    report['sha256'] = {}
    for name in ('relationships.csv', 'missing_relationships.csv'):
        with (args.output/name).open('rb') as table:
            report['sha256'][name] = hashlib.file_digest(table, 'sha256').hexdigest()
    (args.output/'SHA256SUMS').write_text(
        ''.join(f'{digest}  {name}\n' for name, digest in report['sha256'].items()),
        encoding='ascii', newline='\n')
    (args.output/'relationships_report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(report['edges_by_type'], report['comparison'])


if __name__ == '__main__':
    main()

"""Offline evaluation of the graph HTTP boundary, legal search and literal edits."""
import argparse
import hashlib
import json
import math
import platform
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient

from backend.app.change_analysis.text_diff import compute_text_diff, validate_text_diff
from backend.app.context.document_graph_view import DocumentGraphView
from backend.shared_demo import create_app

# Invented identifiers in deliberately adverse order. All judgments refer to
# catalog search only. No inference about legal status or provider recall.
ROWS = [
    ('d11', '11/2020/NĐ-CP', 'Quy định về tài sản'),
    ('d1', '1/2020/NĐ-CP', 'Quy định về đất đai'),
    ('d2', '02/2020/TT-BTP', 'Đăng ký quyền sử dụng đất'),
    ('d3', '03/2020/TT-BTP', 'Quy định về đất đai'),
]
QUERIES = [
    ('1/2020/NĐ-CP', {'d1'}),
    ('1 / 2020 / NĐ – CP', {'d1'}),
    ('02/2020/tt-btp', {'d2'}),
    ('dất đai', {'d1', 'd3'}),
    ('dang ky QUYEN', {'d2'}),
    ('d1', {'d1'}),
    ('tài sản', {'d11'}),
]
TEXT_PAIRS = [
    ('30 ngày', '15 ngày', 'REPLACE'), ('', 'bổ sung', 'INSERT'),
    ('hết hạn', '', 'DELETE'), ('Điều 1', 'Điều 1', 'EQUAL'),
    ('Điều 3', None, 'UNKNOWN'), ('đất đai', 'đất  đai', 'INSERT'),
    ('Điều 2', 'Điều 3', 'REPLACE'),
]


def synthetic(path):
    path.write_text(json.dumps(dict(nodes=[
        dict(id=key, number=number, title=title, full_text_status='AVAILABLE')
        for key, number, title in ROWS], edges=[])), encoding='utf-8')
    graph = DocumentGraphView(path)
    ranks, recalls = [], []
    for query, relevant in QUERIES:
        found = [row['id'] for row in graph.search(query, 0, 3)['matches']]
        rank = next((i for i, key in enumerate(found, 1) if key in relevant), None)
        ranks.append(1 / rank if rank else 0)
        recalls.append(len(relevant.intersection(found)) / len(relevant))
    grades = []
    for i, (before, after, expected) in enumerate(TEXT_PAIRS):
        item = dict(amendment_id=str(i), before_text=before, after_text=after)
        result = compute_text_diff(item)
        validate_text_diff(item, result)
        ops = ['UNKNOWN'] if result is None else [c['type'] for c in result['changes']] or ['EQUAL']
        grades.append(ops == [expected])
    return dict(queries=len(ranks), precision_at_1=ranks.count(1) / len(ranks),
                recall_at_3=statistics.mean(recalls), mrr_at_3=statistics.mean(ranks),
                no_hit_ok=graph.search('không tồn tại', 0, 3)['total'] == 0,
                edit_cases=len(grades), exact_operation_accuracy=statistics.mean(grades))


def latency(samples):
    return dict(n=len(samples), ms=[round(x, 3) for x in samples],
                p50_ms=round(statistics.median(samples), 3),
                p95_ms=round(sorted(samples)[math.ceil(len(samples) * .95) - 1], 3))


def benchmark(path, runtime, samples):
    cold, warm, startup = [], [], []
    expected = None
    for i in range(samples):
        start = perf_counter()
        app = create_app(settings={}, runtime=runtime / str(i), document_graph_path=path)
        with TestClient(app) as client:
            startup.append((perf_counter() - start) * 1000)
            for measurements in (cold, warm):
                start = perf_counter()
                response = client.get('/api/demo/document-graph/overview')
                measurements.append((perf_counter() - start) * 1000)
                response.raise_for_status()
                body = response.json()
                canonical = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
                fingerprint = hashlib.sha256(canonical).hexdigest()
                if expected is not None and fingerprint != expected:
                    raise ValueError('Graph changed during benchmark')
                expected = fingerprint
    return dict(graph_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                nodes=len(body['nodes']), edges=len(body['edges']),
                response_sha256=expected, response_bytes=len(response.content),
                app_start=latency(startup), cold_overview=latency(cold), warm_overview=latency(warm))


def append_latency(samples):
    text = 'Điều 1. Tổ chức và cá nhân có trách nhiệm cung cấp hồ sơ.\n' * 45
    item = dict(amendment_id='1', before_text=text, after_text=text + '2. Thời hạn là 15 ngày.')
    times = []
    for _ in range(samples):
        start = perf_counter()
        result = compute_text_diff(item)
        times.append((perf_counter() - start) * 1000)
        validate_text_diff(item, result)
    return latency(times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--graph', type=Path, help='Prebuilt graph. Default: small synthetic fixture')
    parser.add_argument('--samples', type=int, default=5)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error('samples must be positive')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        fixture = root / 'fixture.json'
        results = dict(python=platform.python_version(), platform=platform.system(),
                       mode='offline', synthetic=synthetic(fixture), append=append_latency(args.samples),
                       graph_input='artifact' if args.graph else 'synthetic',
                       timing=benchmark(args.graph or fixture, root, args.samples))
    text = json.dumps(results, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + '\n', encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()

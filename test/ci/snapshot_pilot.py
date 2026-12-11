"""Prepare four real DOCX; optionally run a disposable, source-checked LightRAG pilot.

The S/V1 pair and RG-04 semantic pair are separate cases, not an indirect-impact chain.
No credentials or provider response bodies are written to the report.
"""
import argparse
import csv
from dataclasses import replace
import json
from pathlib import Path
import shutil
from uuid import uuid4

from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.corpus_ingest import (catalog_document_ids, discover_docx,
    query_indexed_corpus, run_corpus_ingest)
from backend.app.context.corpus_snapshot import capture_binding, require_binding, verify_manifest_binding
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from backend.app.context.document_graph_view import DocumentGraphView
from backend.app.context.groq_relay import GroqBudget, GroqRelay
from backend.app.context.lightrag_client import RetrievalError
from backend.app.context.owned_server import OwnedLightRAG, read_provider_env
from backend.app.context.civil_semantic_graph import relate
from backend.civil_semantic_cli import scan as semantic_scan

ROOT = Path(__file__).resolve().parents[2]
IDS = ('26170', '56666', '159372', '147004')
QUERIES = (
    ('direct_S', 'Thông tư 08/2014/TT-BTP sửa đổi khoản 2 Điều 2 Thông tư 05/2011/TT-BTP', 'dataset:56666'),
    ('semantic_A', '99/2022/NĐ-CP thời điểm có hiệu lực đăng ký quyền sử dụng đất Sổ địa chính', 'dataset:159372'),
    ('semantic_B', '21/2021/NĐ-CP khoản 2 Điều 23 hiệu lực đối kháng người thứ ba thời điểm đăng ký', 'dataset:147004'),
)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def prepare(output):
    output.mkdir(parents=True, exist_ok=False)
    sample = output / 'sample-repo'
    corpus = sample / CORPUS_DIR
    corpus.mkdir(parents=True)
    with (ROOT / CATALOG_PATH).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        selected = [row for row in reader if row['id'] in IDS and row['download_status'] == 'success']
    if sorted(row['id'] for row in selected) != sorted(IDS):
        raise ValueError('PILOT_SOURCE_ID_MISSING_OR_AMBIGUOUS')
    for row in selected:
        source = ROOT / row['download_path']
        destination = corpus / source.name
        shutil.copyfile(source, destination)
        row['download_path'] = destination.relative_to(sample).as_posix()
    catalog = sample / CATALOG_PATH
    with catalog.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(selected)
    graph, _ = build_corpus_graph(sample)
    write(output / 'document-graph.json', graph)
    if not any(e['source_id'] == 'dataset:56666' and e['target_id'] == 'dataset:26170'
               and e['relation'] == 'AMENDS' for e in graph['edges']):
        raise ValueError('PILOT_DIRECT_EDGE_MISSING')
    # Resolve metadata against this sample repo, without the CLI's global ROOT.
    semantic_docs = []
    for row in selected:
        path = sample / row['download_path']
        node, attrs = semantic_scan(path, path.name, [row])
        semantic_docs.append({**node, 'attributes': [a for a in attrs if 'semantic_role' in a['values']]})
    relations = relate(semantic_docs)
    (output / 'semantic').mkdir()
    write(output / 'semantic/relations.json', relations)
    edge, = [e for e in relations if e['status'] == 'SUPPORTED'
             and e['source_id'] == 'dataset:159372' and e['target_id'] == 'dataset:147004']
    write(output / 'semantic/cases.json', [dict(case='RG-04', passed=True, edge=edge)])
    view = DocumentGraphView(output / 'document-graph.json',
                            semantic_path=output / 'semantic/cases.json', root=sample)
    if view.summary['semantic_edge_count'] != 1 or view.semantic_review:
        raise ValueError('PILOT_SEMANTIC_EVIDENCE_INVALID')
    summary = dict(status='PREPARED_NOT_INDEXED', corpus_snapshot_id=graph['corpus_binding']['snapshot_id'],
                   source_ids=list(IDS), graph_summary=view.summary,
                   scope='Separate real S/V1 and RG-04 semantic cases; no complete indirect-impact chain.')
    write(output / 'pilot-summary.json', summary)
    return summary


def settings_from_file(path):
    values = read_provider_env(path)
    if values.get('LLM_BINDING') == values.get('EMBEDDING_BINDING') == 'openai':
        if (values.get('LLM_BINDING_HOST', '').rstrip('/') != 'https://api.openai.com/v1'
                or values.get('EMBEDDING_BINDING_HOST', '').rstrip('/') != 'https://api.openai.com/v1'
                or values.get('LLM_BINDING_API_KEY') != values.get('EMBEDDING_BINDING_API_KEY')):
            raise ValueError('PILOT_PROVIDER_CONFIG_UNSUPPORTED')
        return dict(LEGAL_AI_PROVIDER='openai', OPENAI_MODEL=values['LLM_MODEL'],
                    OPENAI_API_KEY=values['LLM_BINDING_API_KEY'],
                    OPENAI_EMBEDDING_MODEL=values['EMBEDDING_MODEL'],
                    OPENAI_EMBEDDING_DIM=values['EMBEDDING_DIM'])
    return values


def run_live(output, provider_file, budget):
    sample = output / 'sample-repo'
    corpus, catalog = sample / CORPUS_DIR, sample / CATALOG_PATH
    graph = json.loads((output / 'document-graph.json').read_text(encoding='utf-8'))
    binding = capture_binding(corpus, catalog)
    require_binding(graph.get('corpus_binding'), binding)
    summary = json.loads((output / 'pilot-summary.json').read_text(encoding='utf-8'))
    summary.update(status='RUNNING', live_lightRAG=True, retrieval=[], failure=None)
    server = relay = rate_budget = None
    try:
        settings = settings_from_file(provider_file)
        if settings.get('LEGAL_AI_PROVIDER') == 'groq-jina':
            try:
                rate_budget = GroqBudget(settings, output / 'groq-requests.jsonl')
                relay = GroqRelay(rate_budget)
            except (KeyError, OSError, ValueError, RuntimeError):
                raise RetrievalError('PILOT_GROQ_RELAY_UNAVAILABLE') from None
        server = OwnedLightRAG(output / 'server', uuid4().hex, settings, budget=budget, groq_relay=relay)
        client = server.start()
        config = replace(client.config, mode='naive')
        client.close()
        server.client = None
        job = output / 'index'
        manifest_path = job / 'manifest.json'
        report = run_corpus_ingest(corpus, manifest_path, job / 'run.json', config,
                                  catalog=catalog, repo_root=sample, batch_size=min(12, config.max_chunks),
                                  deadline_seconds=budget, deadline=server.deadline)
        if report['state'] != 'READY':
            raise RetrievalError(report.get('fatal_error') or 'INDEX_NOT_READY')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        verify_manifest_binding(manifest, binding, discover_docx(corpus),
                                catalog_document_ids(corpus, catalog, repo_root=sample))
        for name, text, expected in QUERIES:
            result = query_indexed_corpus(corpus, manifest_path, config, text, catalog=catalog,
                                          expected_binding=binding, repo_root=sample, deadline=server.deadline)
            found = expected in {item['document_id'] for item in result['evidence']}
            write(job / (name + '.json'), result)
            summary['retrieval'].append(dict(case=name, expected_document_id=expected, found=found,
                                             evidence_count=len(result['evidence'])))
        first = next(corpus.glob('*.docx'))
        original = first.read_bytes()
        try:
            first.write_bytes(original + b'\nsnapshot-drift-test')
            try:
                query_indexed_corpus(corpus, manifest_path, config, QUERIES[0][1],
                                     catalog=catalog, expected_binding=binding, repo_root=sample, deadline=server.deadline)
            except RetrievalError as exc:
                summary['drift_rejected'] = exc.code == 'CORPUS_SNAPSHOT_MISMATCH'
                summary['drift_code'] = exc.code
            else:
                summary['drift_rejected'] = False
        finally:
            first.write_bytes(original)
        require_binding(binding, capture_binding(corpus, catalog))
        summary['status'] = ('MATCHED_VERIFIED' if summary['drift_rejected'] and
                             all(item['found'] for item in summary['retrieval']) else 'NEEDS_REVIEW')
    except (OSError, ValueError, RetrievalError) as exc:
        summary.update(status='FAILED', failure=exc.code if isinstance(exc, RetrievalError)
                       else str(exc) if isinstance(exc, ValueError) else 'LOCAL_RUNTIME_ERROR')
    finally:
        try:
            summary['cleanup_issues'] = server.finish() if server is not None else []
            summary['server_stopped_after_test'] = server is None or not server.started
        finally:
            if relay is not None:
                relay.close()
            elif rate_budget is not None:
                rate_budget.client.close()
        write(output / 'pilot-summary.json', summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--provider-env-file', type=Path)
    parser.add_argument('--budget', type=int, default=1800)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    summary = (json.loads((output / 'pilot-summary.json').read_text(encoding='utf-8'))
               if output.exists() else prepare(output))
    if args.provider_env_file:
        summary = run_live(output, args.provider_env_file, args.budget)
    print(json.dumps(summary, ensure_ascii=False))
    return int(summary['status'] not in {'PREPARED_NOT_INDEXED', 'MATCHED_VERIFIED'})


if __name__ == '__main__':
    raise SystemExit(main())

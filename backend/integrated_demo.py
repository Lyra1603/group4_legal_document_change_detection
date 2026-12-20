"""Build/reuse a snapshot-bound graph and launch the shared demo."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from .app.context.corpus_snapshot import capture_binding, require_binding, verify_manifest_binding
from .app.context.corpus_ingest import catalog_document_ids, discover_docx
from .app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from .app.context.document_graph_view import DocumentGraphView
from .app.config import LightRAGConfig

ROOT = Path(__file__).resolve().parents[1]


def run(module, *args):
    subprocess.run([sys.executable, '-B', '-m', 'backend.' + module, *map(str, args)],
                   cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8002)
    parser.add_argument('--provider-env-file', type=Path, default=ROOT / 'deploy/lightrag/.env.llm')
    parser.add_argument('--graph', type=Path)
    parser.add_argument('--knowledge-results', type=Path)
    parser.add_argument('--build-knowledge', action='store_true',
                        help='Extract attributes and semantic rules for this snapshot')
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--ingest', action='store_true', help='Submit the catalogued DOCX to the configured workspace')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    if args.ingest and (not args.manifest or args.check_only):
        parser.error('--ingest requires --manifest and cannot run with --check-only')
    corpus, catalog = ROOT / CORPUS_DIR, ROOT / CATALOG_PATH
    binding = capture_binding(corpus, catalog)
    folder = ROOT / 'runtime/integrated' / binding['snapshot_id']
    graph = args.graph.resolve() if args.graph else folder / 'graph/document-graph.json'
    if not graph.exists() and not args.graph:
        run('document_graph_cli', '--mode', 'corpus', '--output-dir', graph.parent)
    with graph.open(encoding='utf-8') as stream:
        require_binding(json.load(stream).get('corpus_binding'), binding)
    options = ['--port', args.port, '--document-graph-file', graph]
    if args.provider_env_file.is_file():
        options.extend(['--provider-env-file', args.provider_env_file.resolve()])
    elif args.provider_env_file != parser.get_default('provider_env_file'):
        parser.error('Provider file missing')
    if args.build_knowledge:
        if args.knowledge_results:
            parser.error('Choose --build-knowledge or --knowledge-results')
        args.knowledge_results = folder / 'knowledge'
        if not (args.knowledge_results / 'attribute-index.json').exists():
            run('civil_semantic_cli', '--output-dir', args.knowledge_results)
    if args.knowledge_results:
        options.extend(['--knowledge-results', args.knowledge_results.resolve()])
    if args.manifest:
        manifest = args.manifest.resolve()
        config = LightRAGConfig.from_env()
        if args.ingest:
            run('corpus_cli', '--root', corpus, '--catalog', catalog, '--manifest', manifest, '--batch-size', 5)
        index = json.loads(manifest.read_text(encoding='utf-8'))
        verify_manifest_binding(index, binding, discover_docx(corpus),
                                catalog_document_ids(corpus, catalog, repo_root=ROOT))
        if index.get('state') != 'READY' or index.get('workspace') != config.workspace:
            parser.error('Index not ready for selected workspace')
        options.extend(['--indexed-corpus-root', corpus, '--indexed-corpus-catalog', catalog,
                        '--indexed-corpus-manifest', manifest])
    require_binding(binding, capture_binding(corpus, catalog))
    print('Snapshot', binding['snapshot_id'], 'Index', 'MATCHED' if args.manifest else 'NOT_ATTACHED', flush=True)
    if args.check_only:
        view = DocumentGraphView(graph, root=ROOT, knowledge_results=args.knowledge_results)
        if args.knowledge_results and view.knowledge is None:
            parser.error('Knowledge results failed source verification')
        print(json.dumps({key: view.summary.get(key) for key in ('direct_edge_count', 'semantic_edge_count')}))
    else:
        run('shared_demo', *options)


if __name__ == '__main__':
    main()

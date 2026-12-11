"""Check catalogue, DOCX, document graph and optional index without model calls."""
import argparse
import json
from pathlib import Path
from .app.context.corpus_snapshot import capture_binding, require_binding, verify_manifest_binding
from .app.context.corpus_ingest import discover_docx, catalog_document_ids
from .app.context.document_graph import CATALOG_PATH, CORPUS_DIR


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--graph', type=Path, required=True)
    parser.add_argument('--manifest', type=Path)
    args = parser.parse_args()
    try:
        root = args.repo.resolve()
        corpus, catalog = root / CORPUS_DIR, root / CATALOG_PATH
        binding = capture_binding(corpus, catalog)
        graph = json.loads(args.graph.read_text(encoding='utf-8'))
        require_binding(graph.get('corpus_binding'), binding)
        result = dict(status='GRAPH_ONLY', corpus_snapshot_id=binding['snapshot_id'],
                      docx_files=len(binding['files']), index_status='NOT_ATTACHED')
        if args.manifest:
            manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
            verify_manifest_binding(manifest, binding, discover_docx(corpus),
                                    catalog_document_ids(corpus, catalog, repo_root=root))
            result['index_status'] = manifest.get('state', 'UNKNOWN')
            result['status'] = 'MATCHED' if result['index_status'] == 'READY' else 'INDEX_NOT_READY'
        print(json.dumps(result))
        return int(result['status'] == 'INDEX_NOT_READY')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps(dict(status='UNVERIFIED', issue=str(exc) if isinstance(exc, ValueError)
                              else 'CORPUS_BINDING_SOURCE_INVALID')))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

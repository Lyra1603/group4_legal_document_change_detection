"""No live providers. Check complete responses even on the accelerated paths."""
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from backend.app.change_analysis.text_diff import compute_text_diff, validate_text_diff
from backend.app.context.document_graph import CORPUS_DIR, CATALOG_PATH
from backend.app.context.document_graph_view import DocumentGraphView
from backend.app.context.corpus_snapshot import capture_binding
from backend.app.document_processing.parser.legal_structure_parser import read_docx_blocks, NS
from backend.shared_demo import create_app
from scripts.benchmark_offline import synthetic, latency

OVERVIEW = '/api/demo/document-graph/overview'


class GraphRefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.graph = self.root / 'direct.json'
        synthetic(self.graph)
        self.app = create_app(settings={}, runtime=self.root / 'run',
                              document_graph_path=self.graph, snapshot_root=self.root)

    def test_simultaneous_first_requests_build_once(self):
        with TestClient(self.app) as client, patch(
                'backend.shared_demo.DocumentGraphView', wraps=DocumentGraphView) as load:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(client.get, [OVERVIEW] * 8))
            self.assertEqual(load.call_count, 1)
            self.assertTrue(all(r.status_code == 200 for r in results))
            self.assertEqual(len({r.content for r in results}), 1)
            self.assertEqual(results[0].json()['snapshot_status'], 'UNVERIFIED')

    def test_replaced_file_same_size_and_mtime_and_invalid_rebuild(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.get(OVERVIEW).json()['nodes'][0]['id'], 'd11')
            info = self.graph.stat()
            newer = self.root / 'next.json'
            newer.write_bytes(self.graph.read_bytes().replace(b'd11', b'd22'))
            os.utime(newer, ns=(info.st_atime_ns, info.st_mtime_ns))
            newer.replace(self.graph)
            self.assertEqual(client.get(OVERVIEW).json()['nodes'][0]['id'], 'd22')
            graph = json.loads(self.graph.read_bytes())
            graph['nodes'].append(graph['nodes'][0])
            self.graph.write_text(json.dumps(graph), encoding='utf-8')
            self.assertEqual(client.get(OVERVIEW).status_code, 503)
            self.graph.unlink()
            self.assertEqual(client.get('/health').json()['graph_artifact'], 'MISSING')
            self.assertEqual(client.get(OVERVIEW).status_code, 503)

    def test_corpus_change_blocks_cached_overview(self):
        corpus = self.root / CORPUS_DIR
        corpus.mkdir(parents=True)
        catalog = self.root / CATALOG_PATH
        catalog.write_bytes(b'id')
        file = corpus / 'sample.docx'
        file.write_bytes(b'snapshot')
        graph = json.loads(self.graph.read_bytes())
        graph['corpus_binding'] = capture_binding(corpus, catalog)
        self.graph.write_text(json.dumps(graph), encoding='utf-8')
        file.unlink()
        with TestClient(self.app) as client, patch(
                'backend.shared_demo.DocumentGraphView', wraps=DocumentGraphView) as load:
            self.assertEqual(client.get(OVERVIEW).status_code, 503)
            file.write_bytes(b'snapshot')
            self.assertEqual(client.get(OVERVIEW).json()['snapshot_status'], 'MATCHED')
            self.assertEqual(load.call_count, 2)
            file.write_bytes(b'new content')
            self.assertEqual(client.get(OVERVIEW).json()['detail']['code'], 'CORPUS_SNAPSHOT_MISMATCH')
            file.unlink()
            self.assertEqual(client.get(OVERVIEW).status_code, 503)

    def test_changed_during_load_is_not_cached(self):
        def replacing(*args, **kwargs):
            view = DocumentGraphView(*args, **kwargs)
            self.graph.write_bytes(self.graph.read_bytes().replace(b'd11', b'd01') + b' ')
            return view

        with TestClient(self.app) as client:
            with patch('backend.shared_demo.DocumentGraphView', side_effect=replacing):
                self.assertEqual(client.get(OVERVIEW).status_code, 503)
            self.assertEqual(client.get(OVERVIEW).json()['nodes'][0]['id'], 'd01')

    def test_quality_fixture_and_pagination(self):
        scores = synthetic(self.graph)
        self.assertTrue(scores['no_hit_ok'])
        for metric in ['precision_at_1', 'recall_at_3', 'mrr_at_3', 'exact_operation_accuracy']:
            self.assertEqual(scores[metric], 1, metric)
        graph = DocumentGraphView(self.graph)
        self.assertEqual(graph.search('1/2020/NĐ-CP', 1, 1)['matches'][0]['id'], 'd11')
        self.assertEqual(latency(list(range(1, 21)))['p95_ms'], 19)


class InputAndDiffTests(unittest.TestCase):
    def test_xml_declarations_and_normal_vietnamese_text(self):
        def read(prefix, encoding):
            stream = BytesIO()
            xml = prefix + f'<w:document xmlns:w="{NS["w"]}"><w:body><w:p><w:r><w:t>Điều 2</w:t></w:r></w:p></w:body></w:document>'
            with ZipFile(stream, 'w') as archive:
                archive.writestr('word/document.xml', xml.encode(encoding))
            return read_docx_blocks(stream)

        for encoding in ('utf-8', 'utf-16'):
            self.assertEqual(read('', encoding)[0][0]['text'], 'Điều 2')
            with self.assertRaisesRegex(ValueError, 'DTD'):
                read('<!DOCTYPE document>', encoding)

    def test_exact_append_and_tail_delete_match_reference_opcodes(self):
        for prefix, extra in product(['', 'aaa', 'Điều 1.\r\n', 'e\u0301😀', '15 ngày ' * 30],
                                     ['a', 'aaa', 'Điều 1.\r\n', '😀\t', '15 ngày ']):
            for before, after in [(prefix, prefix + extra), (prefix + extra, prefix)]:
                item = dict(amendment_id='a', before_text=before, after_text=after)
                result = compute_text_diff(item)
                validate_text_diff(item, result)
                actual = [(c['type'].lower(), c['old_start'], c['old_end'], c['new_start'], c['new_end'])
                          for c in result['changes']]
                expected = [op for op in SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
                            if op[0] != 'equal']
                self.assertEqual(actual, expected)

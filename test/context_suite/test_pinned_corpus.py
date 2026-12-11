"""Pinned corpus tests with an explicit read-only HTTP contract double."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.app.context.document_graph import prepare_pilot,CORPUS_DIR,CATALOG_PATH
from backend.app.context.corpus_snapshot import capture_binding
from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.pinned_corpus import PinnedCorpusReader
from backend.app.context.lightrag_client import RetrievalError
from backend.app.pipeline import DocumentInput,parse_documents
from backend.app.document_processing.target_lookup import load_catalog
from backend.shared_demo import create_app
from test.ci.snapshot_pilot import prepare,ROOT
from backend.app.context.pinned_service import PinnedContextService


class Double:
    ready=True
    def __init__(self,registry): self.registry=registry;self.calls=0;self.corrupt=False
    def query(self,text):
        self.calls+=1
        values=[dict(file_path=c.file_source,content=c.indexed_text) for c in self.registry.chunks.values()]
        if self.corrupt: values[-1]['file_path']='foreign.txt'
        return dict(chunks=values)


class PinnedCorpusTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'pilot';prepare(self.path)
        self.root=self.path/'sample-repo'
        refs={'26170':'block:11','56666':'block:22','159372':'block:60','147004':'block:121'}
        import csv
        with (self.root/CATALOG_PATH).open(encoding='utf-8-sig') as stream:
            rows=list(csv.DictReader(stream))
        self.binding=capture_binding(self.root/CORPUS_DIR,self.root/CATALOG_PATH)
        selection=dict(documents=[dict(dataset_id=r['id'],sha256=next(x['sha256'] for x in self.binding['files'] if x['path']==Path(r['download_path']).name),source_page_url=None,index_refs=[refs[r['id']]]) for r in rows])
        graph,self.registry=prepare_pilot(self.root,selection,'test-pinned')
        self.client=Double(self.registry)
        self.graph,_=build_corpus_graph(self.root)
        self.reader=PinnedCorpusReader(self.root,self.binding,self.client,self.registry,self.graph)
        self.graph_path=self.path/'graph.json';self.graph_path.write_text(json.dumps(self.graph),encoding='utf-8')
        self.service=PinnedContextService(self.reader)

    def test_scope_source_and_fresh_evidence_guard(self):
        self.assertFalse(self.reader.coverage('number:missing')['indexed'])
        result=self.reader.search('đăng ký biện pháp bảo đảm','dataset:159372')
        self.assertEqual(len(result['evidence']),4)
        self.assertTrue(result['evidence'][0]['selected_document'])
        ref=result['evidence'][0]
        self.assertEqual(self.reader.evidence(ref['evidence_id'])['version'],ref['version'])
        f=next((self.root/CORPUS_DIR).glob('*.docx'));f.write_bytes(f.read_bytes()+b'changed')
        before=self.client.calls
        with self.assertRaisesRegex(RetrievalError,'CORPUS_SNAPSHOT_MISMATCH'):
            self.reader.search('đăng ký','dataset:159372')
        with self.assertRaisesRegex(RetrievalError,'CORPUS_SNAPSHOT_MISMATCH'):
            self.reader.evidence(ref['evidence_id'])
        self.assertEqual(before,self.client.calls)

    def test_invalid_candidate_is_rejected_atomically(self):
        self.client.corrupt=True
        with self.assertRaisesRegex(RetrievalError,'RETRIEVAL_SOURCE_REJECTED'):
            self.reader.search('nghĩa vụ')
        self.assertFalse(self.reader.evidence_records)
        with self.assertRaisesRegex(RetrievalError,'DOCUMENT_NOT_IN_INDEX_SCOPE'):
            self.reader.search('nghĩa vụ','number:missing')

    def parsed(self):
        documents=[]
        for dataset_id,role,docid in [('26170','BASE','v1'),('56666','AMENDMENT','s')]:
            source=next((self.root/CORPUS_DIR).glob('*-'+dataset_id+'.docx'))
            documents.append(DocumentInput(docid,role,source.name,source))
        return parse_documents(documents,self.path/'parsed',monotonic()+90)

    def test_context_rebinds_only_hash_matched_report_sources(self):
        parsed=self.parsed()
        outcome=self.service.compare(parsed,'report-test',monotonic()+120,
            catalog=lambda:load_catalog(ROOT),expected_base_number='05/2011/TT-BTP')
        self.assertTrue(any(x['text_diff'] for x in outcome.results))
        self.assertNotIn('LIGHTRAG_DISABLED',{w['code'] for w in outcome.warnings})
        artifact=self.service.context('report-test')
        self.assertTrue(artifact['retrieval_attempted'])
        checked=[x for x in artifact['items'] if x['verified']]
        self.assertTrue(checked)
        for item in checked:
            self.assertTrue(set(e['document_id'] for e in item['evidence']) <= {'s','v1'})
            self.assertTrue(item['corpus_source_bindings'])
            self.assertTrue(set(item['omitted_documents']) <= {'dataset:159372','dataset:147004'})
        for result in outcome.results:
            if result['text_diff'] is not None and result['amendment']['operation']=='AMEND':
                self.assertTrue(any(e['document_id'] in {'s','v1'} for e in result['amendment']['context']['evidence']))

    def test_setup_failure_releases_gate_without_caching_empty_result(self):
        parsed = self.parsed()
        options = dict(catalog=lambda: load_catalog(ROOT), expected_base_number='05/2011/TT-BTP')
        with patch.object(self.reader, 'report_context', side_effect=OSError('test source read failed')):
            with self.assertRaises(OSError):
                self.service.compare(parsed, 'failed-setup', monotonic() + 120, **options)

        self.assertIsNone(self.service.context('failed-setup'))
        result = self.service.compare(parsed, 'after-failure', monotonic() + 120, **options)
        self.assertTrue(any(item['text_diff'] for item in result.results))
        self.assertTrue(self.service.context('after-failure')['retrieval_attempted'])
        self.assertGreater(self.client.calls, 0)

    def test_busy_comparison_leaves_the_other_calls_gate_locked(self):
        with self.service.gate:
            with patch.object(self.reader, 'report_context') as setup:
                with self.assertRaisesRegex(RetrievalError, 'DEMO_BUSY'):
                    self.service.compare([], 'busy', monotonic() + 120)
                setup.assert_not_called()
            self.assertTrue(self.service.gate.locked())
        self.assertIsNone(self.service.context('busy'))

    def test_same_number_different_bytes_cannot_borrow_index_context(self):
        parsed=self.parsed()
        base=next(x for x in parsed if x.document.role=='BASE')
        changed=self.path/'same-number.docx'
        changed.write_bytes(base.document.path.read_bytes()+b'different-version')
        from dataclasses import replace
        altered=replace(base,document=replace(base.document,path=changed))
        provider=self.reader.report_context([altered,*[x for x in parsed if x is not base]])
        outcome=provider.prepare(dict(amendment_id='a',review_reason=None),None)
        self.assertEqual(outcome.issues[0]['code'],'REPORT_BASE_OUTSIDE_PINNED_SCOPE')
        self.assertFalse(provider.attempted)
        self.assertEqual(self.client.calls,0)

    def test_multiple_chunks_in_one_document_keep_exact_evidence_ids(self):
        from backend.app.context.chunk_builder import build_chunks
        from backend.app.context.source_registry import SourceRegistry
        parsed=self.parsed()
        documents=list(self.registry.documents.values())
        base=next(d for d in documents if d['document_id']=='dataset:26170')
        source=next(p for p in parsed if p.document.role=='BASE')
        block=next(b for b in source.tree['source_blocks'] if b['source_ref']=='block:23')
        base['blocks'].append(dict(source_ref=block['source_ref'],text=block['text']))
        versions={c.document_id:c.version for c in self.registry.chunks.values()}
        self.registry=SourceRegistry(build_chunks('multi',documents,versions),documents)
        self.client.registry=self.registry;self.reader.registry=self.registry
        self.service.compare(parsed,'multi-report',monotonic()+120,
            catalog=lambda:load_catalog(ROOT),expected_base_number='05/2011/TT-BTP')
        refs=[]
        for item in self.service.context('multi-report')['items']:
            for evidence in item['evidence']:
                actual=self.reader.evidence(evidence['evidence_id'])
                self.assertEqual(actual['source_refs'],evidence['source_refs'])
                self.assertEqual(actual['quote'],evidence['quote'])
                if evidence['document_id']=='v1':refs.extend(evidence['source_refs'])
        self.assertIn('block:11',refs);self.assertIn('block:23',refs)

    def test_deadline_is_bounded_and_relevance_is_not_claimed(self):
        deadline=monotonic()+10
        result=self.reader.search('đăng ký',deadline=deadline)
        self.assertEqual(self.client.deadline,deadline)
        self.assertEqual(result['relevance_status'],'NOT_ASSESSED')
        self.assertFalse(result['legal_impact_confirmed'])

    def test_api_scope_and_evidence(self):
        app=create_app(settings={},service=self.service,document_graph_path=self.graph_path,
                       snapshot_root=self.root,corpus_reader=self.reader)
        with TestClient(app) as http:
            config=http.get('/api/demo/config').json()
            self.assertTrue(config['graph_retrieval_enabled'])
            with next((self.root/CORPUS_DIR).glob('*-56666.docx')).open('rb') as stream:
                lookup=http.post('/api/demo/targets',files={'doc_s':('s.docx',stream)}).json()
            choices=next(t for t in lookup['targets'] if t['document_number']=='05/2011/TT-BTP')['candidates']
            self.assertTrue(any(c['index_snapshot_match'] for c in choices))
            self.assertTrue(any(not c['index_snapshot_match'] for c in choices))
            self.assertEqual(http.get('/api/demo/integration').json()['integration_status'],'MATCHED_FOR_SCOPE')
            self.assertEqual(http.post('/api/demo/corpus/index').status_code,409)
            result=http.post('/api/demo/document-graph/retrieve',json=dict(node_id='dataset:159372',query='đăng ký')).json()
            self.assertEqual(result['state'],'VERIFIED_FOR_SCOPE')
            evidence=http.get('/api/demo/corpus/evidence/'+result['evidence'][0]['evidence_id'])
            self.assertEqual(evidence.status_code,200)
            self.assertTrue(evidence.json()['quote'])
            first=next((self.root/CORPUS_DIR).glob('*.docx'));first.write_bytes(first.read_bytes()+b'changed')
            self.assertEqual(http.get('/api/demo/corpus/evidence/'+result['evidence'][0]['evidence_id']).status_code,503)

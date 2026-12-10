"""Fresh-checkout sample and provider-independent demo wiring."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from fastapi.testclient import TestClient
from backend.pinned_demo import prepare_sample,make_app
from backend.app.context.document_graph import prepare_pilot
from test.context_suite.test_pinned_corpus import Double

class PinnedDemoTests(unittest.TestCase):
 def test_prepare_and_wire_index_or_explicitly_disable(self):
  with TemporaryDirectory() as folder:
   root=Path(folder);prepared=prepare_sample(root/'sample')
   sample=Path(prepared['sample_dir']);selection=json.loads(Path(prepared['selection_file']).read_text(encoding='utf-8'))
   _,registry=prepare_pilot(sample,selection,'fresh')
   client=Double(registry);client.comparison_id='fresh';client.registry_sources=set(registry.chunks)
   app=make_app(sample,selection,root/'enabled',client)
   with TestClient(app) as http:
    self.assertTrue(http.get('/api/demo/config').json()['graph_retrieval_enabled'])
    response=http.post('/api/demo/document-graph/retrieve',json=dict(node_id='dataset:159372',query='đăng ký'))
    self.assertEqual(response.status_code,200)
    self.assertEqual(response.json()['relevance_status'],'NOT_ASSESSED')
   app=make_app(sample,None,root/'disabled')
   with TestClient(app) as http:
    self.assertFalse(http.get('/api/demo/config').json()['graph_retrieval_enabled'])
    self.assertEqual(http.post('/api/demo/document-graph/retrieve',json=dict(node_id='dataset:159372',query='đăng ký')).status_code,503)
 def test_foreign_index_source_map_is_rejected(self):
  with TemporaryDirectory() as folder:
   root=Path(folder);prepared=prepare_sample(root/'sample');sample=Path(prepared['sample_dir'])
   selection=json.loads(Path(prepared['selection_file']).read_text(encoding='utf-8'))
   _,registry=prepare_pilot(sample,selection,'fresh')
   client=Double(registry);client.comparison_id='fresh';client.registry_sources={'foreign.txt'}
   with self.assertRaisesRegex(ValueError,'INDEX_SOURCE_MAP_MISMATCH'):
    make_app(sample,selection,root/'out',client)

if __name__=='__main__':unittest.main()

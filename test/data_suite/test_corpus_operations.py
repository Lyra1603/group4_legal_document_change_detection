"""Read-only inventory and review staging must not mutate the live corpus."""
import csv
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from docx import Document

ROOT=Path(__file__).resolve().parents[2]
STUDY=ROOT/'data/legal-dataset-study'
sys.path.insert(0,str(STUDY))
def module(name):
 spec=importlib.util.spec_from_file_location('corpus_ops_'+name,STUDY/(name+'.py'))
 result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result
readiness=module('audit_corpus_readiness');staging=module('stage_corpus_batch');version=module('verify_data_version')

def write_csv(path,rows,fields=None):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('w',encoding='utf-8-sig',newline='') as stream:
  writer=csv.DictWriter(stream,fieldnames=fields or list(rows[0]));writer.writeheader();writer.writerows(rows)

class CorpusOperationsTests(unittest.TestCase):
 def setUp(self):
  temporary=TemporaryDirectory();self.addCleanup(temporary.cleanup);self.root=Path(temporary.name)
  self.data=self.root/staging.CATALOG.parent;self.corpus=self.root/staging.CORPUS;self.corpus.mkdir(parents=True)
  self.identity='uuid-with-hyphens';self.number='01/2020/NĐ-CP'
  self.stage=self.root/'stage';self.stage.mkdir();self.file=self.stage/('01_2020_NĐ-CP-'+self.identity+'.docx')
  doc=Document();doc.add_paragraph('Số: '+self.number);doc.add_paragraph('Điều 1. Quy định thử nghiệm.');doc.save(self.file)
  self.row=dict(id=self.identity,so_ky_hieu=self.number,download_status='failed',download_result='',download_path='',docx_sha256='',resolved_document_number='',document_number_evidence='')
  self.source={**self.row,'download_status':'success','docx_sha256':sha256(self.file.read_bytes()).hexdigest(),'resolved_document_number':self.number,'document_number_evidence':'source header'}
  write_csv(self.root/staging.CATALOG,[self.row]);write_csv(self.data/'metadata.csv',[dict(id=self.identity,so_ky_hieu=self.number)])
  self.candidates=self.stage/'batch.csv';write_csv(self.candidates,[self.source])
  write_csv(self.data/'corpus_quality_audit.csv',[],['id','docx_sha256','quality_status','source_status','flags'])
  write_csv(self.data/'document_number_audit.csv',[],['id','check_status'])
 def test_staging_is_review_only_and_duplicate_import_is_skipped(self):
  before=(self.root/staging.CATALOG).read_bytes()
  record,patch,payload=list(staging.build(self.stage,self.root,self.candidates))[0]
  self.assertEqual(record['status'],'READY_FOR_SOURCE_REVIEW')
  self.assertFalse(record['historical_version_verified']);self.assertEqual(patch['id'],self.identity)
  self.assertEqual(payload,self.file.read_bytes());self.assertFalse(any(self.corpus.iterdir()))
  self.assertEqual(before,(self.root/staging.CATALOG).read_bytes())
  (self.corpus/self.file.name).write_bytes(payload)
  write_csv(self.root/staging.CATALOG,[patch])
  record,patch,payload=list(staging.build(self.stage,self.root,self.candidates))[0]
  self.assertEqual(record['status'],'ALREADY_PRESENT');self.assertIsNone(patch)
 def test_identical_file_requires_consistent_catalog(self):
  installed=self.corpus/self.file.name
  installed.write_bytes(self.file.read_bytes())
  valid={**self.source,'download_path':installed.relative_to(self.root).as_posix()}
  for changes,reason in [
   (None,'CATALOG_RECORD_MISSING'),
   ({'download_status':'failed'},'CATALOG_DOWNLOAD_NOT_SUCCESSFUL'),
   ({'download_path':'wrong/'+self.file.name},'CATALOG_PATH_MISMATCH'),
   ({'download_path':''},'CATALOG_PATH_MISMATCH'),
   ({'docx_sha256':'stale'},'CATALOG_HASH_MISMATCH'),
   ({'so_ky_hieu':'other'},'CATALOG_NUMBER_MISMATCH'),
   ({'resolved_document_number':'other'},'CATALOG_NUMBER_MISMATCH'),
  ]:
   with self.subTest(reason=reason,changes=changes):
    rows=[] if changes is None else [{**valid,**changes}]
    write_csv(self.root/staging.CATALOG,rows,list(valid))
    record,patch,payload=list(staging.build(self.stage,self.root,self.candidates))[0]
    self.assertEqual((record['status'],record['detail']),('REVIEW',reason))
    self.assertIsNone(patch);self.assertIsNone(payload)
 def test_legacy_success_with_matching_file_and_no_hash(self):
  installed=self.corpus/self.file.name
  installed.write_bytes(self.file.read_bytes())
  path=installed.relative_to(self.root).as_posix().replace('/','\\')
  write_csv(self.root/staging.CATALOG,[{**self.source,'download_path':path,'docx_sha256':''}])
  record,patch,payload=list(staging.build(self.stage,self.root,self.candidates))[0]
  self.assertEqual(record['status'],'ALREADY_PRESENT')
  self.assertIsNone(patch);self.assertIsNone(payload)
 def test_normalized_source_number_matches_raw_catalog_without_losing_leading_zeros(self):
  raw='Số: '+self.number.lower()
  write_csv(self.data/'metadata.csv',[dict(id=self.identity,so_ky_hieu=raw)])
  write_csv(self.candidates,[{**self.source,'so_ky_hieu':raw}])
  record,patch,payload=next(staging.build(self.stage,self.root,self.candidates))
  self.assertEqual(record['status'],'READY_FOR_SOURCE_REVIEW')
  self.assertEqual(patch['resolved_document_number'],self.number)
  (self.corpus/self.file.name).write_bytes(payload)
  write_csv(self.root/staging.CATALOG,[patch])
  self.assertEqual(next(staging.build(self.stage,self.root,self.candidates))[0]['status'],'ALREADY_PRESENT')
  write_csv(self.candidates,[{**self.source,'so_ky_hieu':raw,'resolved_document_number':self.number[1:]}])
  self.assertEqual(next(staging.build(self.stage,self.root,self.candidates))[0]['detail'],'TEXT_HASH_OR_IDENTITY_NOT_VERIFIED')
 def test_different_bytes_and_unverified_identity_are_not_imported(self):
  (self.corpus/self.file.name).write_bytes(self.file.read_bytes()+b'old')
  record,patch,_=list(staging.build(self.stage,self.root,self.candidates))[0]
  self.assertEqual(record['detail'],'EXISTING_CORPUS_RECORD_CONFLICT');self.assertIsNone(patch)
  write_csv(self.candidates,[{**self.source,'docx_sha256':'wrong'}])
  record,patch,_=list(staging.build(self.stage,self.root,self.candidates))[0]
  self.assertEqual(record['detail'],'TEXT_HASH_OR_IDENTITY_NOT_VERIFIED');self.assertIsNone(patch)
 def test_missing_source_and_duplicate_ids_remain_unresolved(self):
  self.file.unlink()
  self.assertEqual(list(staging.build(self.stage,self.root,self.candidates))[0][0]['status'],'NEEDS_SOURCE')
  with self.assertRaises(ValueError):staging.unique_by_id([self.row,self.row])
 def test_inventory_separates_missing_and_stale_audits_for_hyphenated_id(self):
  installed=self.corpus/self.file.name;installed.write_bytes(self.file.read_bytes())
  row=list(readiness.build(self.data,self.corpus))[0]
  self.assertEqual(row['id'],self.identity);self.assertIn('QUALITY_AUDIT_MISSING',row['flags'])
  write_csv(self.data/'corpus_quality_audit.csv',[dict(id=self.identity,docx_sha256='old',quality_status='PASS_SAMPLED',source_status='SOURCE_READABLE',flags='')])
  self.assertIn('QUALITY_AUDIT_STALE',list(readiness.build(self.data,self.corpus))[0]['flags'])
 def test_inventory_order_is_portable_across_operating_systems(self):
  import json
  (self.corpus/'a.docx').write_bytes(b'lowercase')
  (self.corpus/'B.docx').write_bytes(b'uppercase')
  records=sorted([[p.relative_to(self.root).as_posix(),sha256(p.read_bytes()).hexdigest()] for p in self.corpus.glob('*.docx')])
  expected=sha256(json.dumps(records,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()
  self.assertEqual(version.inventory(self.root)['sha256'],expected)
 def test_version_detects_content_drift_but_ignores_text_newlines(self):
  installed=self.corpus/self.file.name;installed.write_bytes(self.file.read_bytes())
  tool=self.root/'tool.py';tool.write_bytes(b'print(1)\r\n')
  paths=[staging.CATALOG.as_posix()];expected=version.signature(self.root,['tool.py'],paths)
  manifest=dict(version='test',signature=expected)
  tool.write_bytes(b'print(1)\n');self.assertEqual(version.verify(self.root,manifest)['status'],'MATCHED')
  installed.write_bytes(installed.read_bytes()+b'changed')
  self.assertIn('docx',version.verify(self.root,manifest)['differences'])

if __name__=='__main__':unittest.main()

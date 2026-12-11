"""Offline re-conversion and delivery checks for the 12 list-label recoveries."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from docx import Document
from backend.app.document_processing.html_to_docx import convert_html_to_docx,_compact,_doc_text


def main():
 evidence=Path(__file__).resolve().parent
 manifest=json.loads((evidence/'manifest.json').read_text(encoding='utf-8'))
 with (ROOT/'data/legal-dataset-study/data/ung_vien_dan_su.csv').open(encoding='utf-8-sig',newline='') as f:
  candidates={r['id']:r for r in csv.DictReader(f)}
 with (ROOT/'data/legal-dataset-study/data/docx_failures.csv').open(encoding='utf-8-sig',newline='') as f:
  failures={r['id'] for r in csv.DictReader(f)}
 assert len(manifest['imported'])==12
 with TemporaryDirectory(prefix='pocs_list_recovery_') as temp:
  for item in manifest['imported']:
   identity=item['id'];row=candidates[identity];source=evidence/'input-html'/(identity+'.html');delivered=ROOT/item['path']
   assert sha256(source.read_bytes()).hexdigest()==item['source_sha256'],identity
   assert sha256(delivered.read_bytes()).hexdigest()==item['docx_sha256'],identity
   assert row['download_status']=='success' and row['download_path']==item['path'] and identity not in failures,identity
   assert row['docx_sha256']==item['docx_sha256'],identity
   fresh,report=convert_html_to_docx(source,output_dir=Path(temp),encoding='utf-8',document_number=row['so_ky_hieu'],dataset_id=identity)
   generated=json.loads(report.read_text(encoding='utf-8'))
   stored=json.loads((evidence/'reports'/delivered.with_suffix('.report.json').name).read_text(encoding='utf-8'))
   assert generated['integrity_non_whitespace_exact_match'] and stored['integrity_non_whitespace_exact_match'],identity
   def normalized(path,audit):
    labels={r['output_paragraph_0based']:r['prefix'] for r in audit['generated_list_labels']}
    return _compact(_doc_text(Document(path),labels))
   assert normalized(fresh,generated)==normalized(delivered,stored),identity
   print(identity,'PASS',flush=True)
 print('12/12 recoveries verified; corpus and CSV unchanged.')

if __name__=='__main__':main()

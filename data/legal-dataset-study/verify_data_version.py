"""Verify the recorded corpus/catalog/tool version without changing any input."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_csv, sha256_bytes

ROOT=Path(__file__).resolve().parents[2]
MANIFEST=Path(__file__).with_name('DATA_VERSION.json')
CORPUS=Path('data/legal-dataset-study/data/lightrag')
FORMAT='pocs-civil-data-version-v1'


def text_hash(path):
 text=path.read_text(encoding='utf-8-sig').replace('\r\n','\n')
 return sha256_bytes(text.encode('utf-8'))


def inventory(root):
 records=[]
 # Sort normalized strings: Path ordering differs on Windows and Linux.
 for path in sorted((root/CORPUS).glob('*.docx'),key=lambda p:p.relative_to(root).as_posix()):
  data=path.read_bytes()
  if data.startswith(b'version https://git-lfs.github.com/spec/v1'):
   raise ValueError(f'{path.name}: Git LFS pointer. Run git lfs pull before verifying DOCX.')
  records.append([path.relative_to(root).as_posix(),sha256_bytes(data)])
 encoded=json.dumps(records,ensure_ascii=False,separators=(',',':')).encode('utf-8')
 return dict(count=len(records),sha256=sha256_bytes(encoded))


def signature(root,tool_paths,csv_paths):
 rows=read_csv(root/'data/legal-dataset-study/data/ung_vien_dan_su.csv')
 return dict(docx=inventory(root),candidate_rows=len(rows),
  download_status=dict(sorted(Counter(row['download_status'] for row in rows).items())),
  csv_files={p:text_hash(root/p) for p in csv_paths},tool_files={p:text_hash(root/p) for p in tool_paths})


def verify(root,manifest):
 expected=manifest['signature']
 current=signature(root,expected['tool_files'],expected['csv_files'])
 differences=[]
 for key in ('docx','candidate_rows','download_status'):
  if current[key]!=expected[key]:differences.append(key)
 for key in ('csv_files','tool_files'):
  differences.extend(path for path,digest in current[key].items() if digest!=expected[key][path])
 return dict(status='MATCHED' if not differences else 'MISMATCH',version=manifest['version'],
  docx_count=current['docx']['count'],candidate_rows=current['candidate_rows'],
  download_status=current['download_status'],differences=differences)


def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--root',type=Path,default=ROOT)
 parser.add_argument('--manifest',type=Path,default=MANIFEST)
 parser.add_argument('--output-dir',type=Path)
 args=parser.parse_args()
 manifest=json.loads(args.manifest.read_text(encoding='utf-8'))
 if manifest.get('format')!=FORMAT:parser.error('Unsupported data version manifest')
 result=verify(args.root,manifest)
 if args.output_dir:
  args.output_dir.mkdir(parents=True,exist_ok=True)
  (args.output_dir/'data-version-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(result,ensure_ascii=False,indent=2))
 return result['status']!='MATCHED'

if __name__=='__main__':raise SystemExit(main())

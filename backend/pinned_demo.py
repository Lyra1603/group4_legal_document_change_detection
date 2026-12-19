"""Run the project UI against a source-pinned, read-only LightRAG block index."""
import argparse
import csv
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import shutil
from uuid import uuid4

from .app.context.corpus_document_graph import build_corpus_graph
from .app.context.corpus_snapshot import capture_binding,require_binding
from .app.context.document_graph import CATALOG_PATH,CORPUS_DIR,prepare_pilot
from .app.context.groq_relay import GroqBudget,GroqRelay
from .app.context.lightrag_client import RetrievalError
from .app.context.owned_server import OwnedLightRAG,read_provider_env
from .app.context.pinned_corpus import PinnedCorpusReader
from .app.context.pinned_service import PinnedContextService
from .shared_demo import create_app

ROOT=Path(__file__).resolve().parents[1]
SAMPLE_REFS={'26170':'block:11','56666':'block:22','159372':'block:60','147004':'block:121'}


def write(path,value):
 path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def prepare_sample(output,root=ROOT):
 output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
 sample=output/'sample-repo';corpus=sample/CORPUS_DIR;corpus.mkdir(parents=True)
 with (root/CATALOG_PATH).open(encoding='utf-8-sig',newline='') as stream:
  reader=csv.DictReader(stream);fields=reader.fieldnames
  selected=[r for r in reader if r['id'] in SAMPLE_REFS and r['download_status']=='success']
 if sorted(r['id'] for r in selected)!=sorted(SAMPLE_REFS):raise ValueError('SAMPLE_ID_MISSING_OR_AMBIGUOUS')
 selection=[]
 for row in selected:
  source=(root/row['download_path']).resolve()
  if not source.is_relative_to((root/CORPUS_DIR).resolve()) or not source.is_file():raise ValueError('SAMPLE_SOURCE_INVALID')
  destination=corpus/source.name;shutil.copyfile(source,destination)
  row['download_path']=destination.relative_to(sample).as_posix()
  selection.append(dict(dataset_id=row['id'],sha256=sha256(destination.read_bytes()).hexdigest(),
   source_page_url='https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID='+row['id'],index_refs=[SAMPLE_REFS[row['id']]]))
 with (sample/CATALOG_PATH).open('w',encoding='utf-8',newline='') as stream:
  writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(selected)
 write(output/'selection.json',dict(documents=selection))
 return dict(sample_dir=str(sample),selection_file=str(output/'selection.json'),index_scope='SELECTED_DOCX_BLOCKS_ONLY')


def make_app(sample,selection,output,client=None,semantic_cases=None,*,settings=None):
 """Expose an already indexed client; caller owns its lifecycle."""
 sample=Path(sample).resolve();output=Path(output);output.mkdir(parents=True,exist_ok=True)
 app_settings={key: value for key, value in (settings or {}).items()
               if key.startswith(('POCS_SEMANTIC_', 'POCS_INDIRECT_'))}
 graph,_=build_corpus_graph(sample)
 graphfile=output/'document-graph.json';write(graphfile,graph)
 if client is None:
  return create_app(settings=app_settings,snapshot_root=sample,document_graph_path=graphfile,semantic_graph_cases=semantic_cases)
 _,registry=prepare_pilot(sample,selection,client.comparison_id)
 binding=capture_binding(sample/CORPUS_DIR,sample/CATALOG_PATH);require_binding(graph['corpus_binding'],binding)
 if set(client.registry_sources)!=set(registry.chunks):raise ValueError('INDEX_SOURCE_MAP_MISMATCH')
 reader=PinnedCorpusReader(sample,binding,client,registry,graph)
 return create_app(settings=app_settings,service=PinnedContextService(reader,settings=app_settings),snapshot_root=sample,
  document_graph_path=graphfile,semantic_graph_cases=semantic_cases,corpus_reader=reader)


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--prepare-sample',type=Path,help='Create a new isolated four-DOCX sample then exit.')
 parser.add_argument('--sample-dir',type=Path)
 parser.add_argument('--selection-file',type=Path)
 parser.add_argument('--provider-env-file',type=Path)
 parser.add_argument('--runtime-dir',type=Path,default=ROOT/'runtime/lightrag/pinned-demo')
 parser.add_argument('--semantic-cases-file',type=Path)
 parser.add_argument('--port',type=int,default=8005)
 parser.add_argument('--budget',type=int,default=900)
 parser.add_argument('--disable-retrieval',action='store_true')
 args=parser.parse_args(argv)
 if args.prepare_sample:
  print(json.dumps(prepare_sample(args.prepare_sample),ensure_ascii=False));return
 if args.sample_dir is None:parser.error('--sample-dir is required')
 if not args.disable_retrieval and args.selection_file is None:parser.error('--selection-file is required')
 if not 1024<=args.port<=65535:parser.error('port must be 1024..65535')
 identity=uuid4().hex;output=args.runtime_dir.resolve()/identity;output.mkdir(parents=True,exist_ok=False)
 server=relay=None
 try:
  sample=args.sample_dir.resolve()
  selection=json.loads(args.selection_file.read_text(encoding='utf-8')) if args.selection_file else None
  settings=read_provider_env(args.provider_env_file) if (args.provider_env_file or not args.disable_retrieval) else {}
  if args.disable_retrieval:
   app=make_app(sample,selection,output,semantic_cases=args.semantic_cases_file,settings=settings)
  else:
   binding=capture_binding(sample/CORPUS_DIR,sample/CATALOG_PATH)
   graph,registry=prepare_pilot(sample,selection,identity)
   if settings.get('LEGAL_AI_PROVIDER')=='groq-jina':
    relay=GroqRelay(GroqBudget(settings,output/'groq-requests.jsonl'))
   server=OwnedLightRAG(output/'server',identity,settings,budget=args.budget,groq_relay=relay)
   client=server.start()
   client.config=replace(client.config,mode='naive',max_chunks=max(12,len(registry.chunks)),max_chunk_chars=2500)
   require_binding(binding,capture_binding(sample/CORPUS_DIR,sample/CATALOG_PATH))
   client.index(list(registry.chunks.values()))
   require_binding(binding,capture_binding(sample/CORPUS_DIR,sample/CATALOG_PATH))
   write(output/'index-manifest.json',dict(state='READY',index_scope=graph['index_scope'],
    corpus_binding=binding,full_corpus_indexed=False,source_map=registry.manifest()))
   app=make_app(sample,selection,output,client,args.semantic_cases_file,settings=settings)
  print(f'Pinned corpus demo: http://127.0.0.1:{args.port}',flush=True)
  import uvicorn
  uvicorn.run(app,host='127.0.0.1',port=args.port,proxy_headers=False,log_level='warning')
 except RetrievalError as error:
  parser.exit(1,'Demo unavailable: '+error.code+'\n')
 except (ValueError,OSError):
  parser.exit(1,'Invalid source selection, snapshot, runtime or provider configuration.\n')
 finally:
  if server is not None:
   issues=server.finish()
   if issues:print('Cleanup requires review: '+','.join(issues),flush=True)
  if relay is not None:relay.close()

if __name__=='__main__':main()

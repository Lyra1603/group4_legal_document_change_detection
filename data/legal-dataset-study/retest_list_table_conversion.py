"""Reproduce unresolved list/table cases in an isolated evidence directory."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
STUDY=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(STUDY)]
from open_document import _stream_documents,REVISION
from backend.app.document_processing.html_to_docx import convert_html_to_docx


def run(label,fetch=False,table_policy="reject",group=None):
    base=ROOT/'data/conversion-experiments'
    source_dir=base/'input-html';source_dir.mkdir(parents=True,exist_ok=True)
    work=list(csv.DictReader((STUDY/'data/readiness-review/failure_worklist.csv').open(encoding='utf-8-sig')))
    selected={row['id']:row for row in work if row['group'] in {'LIST_LABEL_INTEGRITY','TABLE_OVERLAP'} and (group is None or row['group']==group)}
    candidate={row['id']:row for row in csv.DictReader((STUDY/'data/ung_vien_dan_su.csv').open(encoding='utf-8-sig'))}
    needed={identity for identity in selected if not (source_dir/(identity+'.html')).exists()}
    if fetch and needed:
        documents=iter(_stream_documents())
        try:
            for document in documents:
                identity=str(document['id'])
                if identity not in needed:continue
                (source_dir/(identity+'.html')).write_text(document.get('content_html') or '',encoding='utf-8',newline='')
                needed.remove(identity)
                print('CACHED',identity,flush=True)
                if not needed:break
        finally:
            try:documents.close()
            except Exception:pass
    results=[]
    for identity,row in selected.items():
        source=source_dir/(identity+'.html');output=base/label
        record={'id':identity,'group':row['group'],'revision':REVISION,'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest() if source.exists() else '', 'status':'SOURCE_NOT_CACHED','error':'','docx':'','integrity_verified':False,'warnings':''}
        if source.exists():
            try:
                path,report=convert_html_to_docx(source,encoding='utf-8',document_number=candidate[identity]['so_ky_hieu'],dataset_id=identity,output_dir=output,table_overlap_policy=table_policy)
                data=json.loads(report.read_text(encoding='utf-8'))
                # Report paths are local-only; write portable evidence reports for review.
                data['input']='input-html/'+source.name;data['output']=path.relative_to(base).as_posix()
                report.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
                record.update(status='CONVERTED_REVIEW_REQUIRED' if data.get('linearized_table_count') else 'CONVERTED',docx=path.relative_to(base).as_posix(),integrity_verified=data['integrity_non_whitespace_exact_match'],warnings='|'.join(x['code'] for x in data['warnings']))
            except Exception as error:record.update(status='FAILED',error=type(error).__name__+': '+str(error))
        results.append(record)
        print(identity,record['status'],record['error'],flush=True)
    with (base/(label+'-results.csv')).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(results[0]));writer.writeheader();writer.writerows(results)
    print('RESULT',label,'total',len(results),'converted',sum(x['status'].startswith('CONVERTED') for x in results),flush=True)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--label',required=True);parser.add_argument('--fetch',action='store_true');parser.add_argument('--table-policy',choices=('reject','linearize'),default='reject');parser.add_argument('--group',choices=('LIST_LABEL_INTEGRITY','TABLE_OVERLAP'));args=parser.parse_args();run(args.label,args.fetch,args.table_policy,args.group)

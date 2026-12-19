"""Inspect pinned source for the unresolved queue; does not retry downloads."""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from lxml import html
from hashlib import sha256

ROOT=Path(__file__).resolve().parents[2]
STUDY=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(STUDY)]
from open_document import _stream_documents,REVISION
from backend.app.document_processing.html_content import parse_html_content,html_identity_text


def run():
    folder=STUDY/'data/readiness-review'
    with (folder/'failure_worklist.csv').open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
    requested={row['id']:row for row in rows};evidence={}
    documents=iter(_stream_documents())
    try:
        for document in documents:
            identity=str(document.get('id',''))
            if identity not in requested:continue
            source=document.get('content_html') or ''
            item={'id':identity,'revision':REVISION,'html_sha256':sha256(source.encode('utf-8')).hexdigest(),'html_bytes':len(source.encode('utf-8')),'images':0,'attachment_urls':[],'source_text_excerpt':'','category':'SOURCE_READABLE'}
            try:
                tree=html.document_fromstring(source)
                item['images']=len(tree.xpath('//img'))
                item['attachment_urls']=tree.xpath('//a/@href|//iframe/@src|//embed/@src|//object/@data')
            except Exception:pass
            try:
                _,body,_,_=parse_html_content(source)
                text=html_identity_text(body)
                item.update(source_text_excerpt=' '.join(text.split())[:500],source_characters=len(' '.join(text.split())))
            except ValueError as error:
                item['validation_error']=str(error)
                if item['images']:item['category']='SOURCE_IMAGE_WITHOUT_READABLE_TEXT'
                elif item['attachment_urls']:item['category']='SOURCE_ATTACHMENT_WITHOUT_READABLE_TEXT'
                elif '\u200b' in source or '\ufeff' in source:item['category']='SOURCE_INVISIBLE_TEXT_ONLY'
                else:item['category']='SOURCE_EMPTY_OR_FRAME_ONLY'
            evidence[identity]=item
    finally:
        close=getattr(documents,'close',None)
        if close:
            try:close()
            except Exception:pass
    for row in rows:
        detail=evidence.get(row['id'])
        row['source_recheck']=detail['category'] if detail else 'NOT_IN_PINNED_CONTENT'
        row['source_sha256']=detail['html_sha256'] if detail else ''
        row['evidence_file']='failed_snapshot_evidence.json#'+row['id']
    with (folder/'failure_worklist.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    (folder/'failed_snapshot_evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    counts=Counter(row['source_recheck'] for row in rows)
    print(json.dumps({'requested':len(rows),'found':len(evidence),'counts':dict(counts)},ensure_ascii=False))

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');run()

"""Independent readiness research. Never updates download CSV or corpus files."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from lxml import etree

ROOT=Path(__file__).resolve().parents[2]
STUDY=Path(__file__).resolve().parent
DATA=STUDY/'data'
REVISION='8977887f17be2defae4c5171d55562e1cde7d695'
GATEWAY='https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/'
SHORT_SIX={'113111','133814','92770','104207','152392','116999'}
sys.path[:0]=[str(ROOT),str(STUDY)]
from backend.app.document_processing.html_content import parse_html_content,html_identity_text


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))


def write_csv(path,rows):
    if not rows:return
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def digest(data):return hashlib.sha256(data).hexdigest()


def extract_docx(path):
    with zipfile.ZipFile(path) as archive:root=etree.fromstring(archive.read('word/document.xml'))
    return '\n'.join(''.join(p.xpath('.//*[local-name()="t"]/text()')) for p in root.xpath('//*[local-name()="p"]'))


def fetch_record(identity,folder):
    target=folder/(identity+'.json')
    if target.exists():
        cached=json.loads(target.read_text(encoding='utf-8'))
        if cached.get('http_status')==200:return cached
    url=GATEWAY+urllib.parse.quote(identity,safe='')
    item={'id':identity,'url':url,'fetched_at':datetime.now(timezone.utc).isoformat()}
    try:
        with urllib.request.urlopen(url,timeout=35) as response:raw=response.read()
        payload=json.loads(raw)
        item.update(http_status=200,sha256=digest(raw),payload=payload)
    except Exception as error:item.update(http_status='ERROR',error=type(error).__name__+': '+str(error))
    target.write_text(json.dumps(item,ensure_ascii=False,indent=2),encoding='utf-8')
    return item


def fetch_original(identity,record,folder):
    data=record.get('payload',{}).get('data') or {}
    output=[]
    for field in ('documentContentFileName','documentContentFileDocName'):
        filename=data.get(field)
        if not filename:continue
        filename=filename.strip()
        url=GATEWAY+'minio/buckets/vbpl/'+urllib.parse.quote(identity,safe='')+'/'+urllib.parse.quote(filename,safe='')+'/download'
        row={'id':identity,'field':field,'source_filename':filename,'url':url,'status':'UNAVAILABLE','sha256':'','file':'','bytes':0}
        try:
            with urllib.request.urlopen(url,timeout=45) as response:raw=response.read()
            kind='.pdf' if raw.startswith(b'%PDF-') else ('.doc' if raw.startswith(bytes.fromhex('d0cf11e0a1b11ae1')) else ('.docx' if raw.startswith(b'PK') and zipfile.is_zipfile(__import__('io').BytesIO(raw)) else None))
            if kind is None:raise ValueError('Response is not PDF/OLE/ZIP document')
            target=folder/(identity+'-'+field+kind)
            target.write_bytes(raw)
            row.update(status='DOWNLOADED_UNVERIFIED_CONTENT',sha256=digest(raw),file=target.name,bytes=len(raw))
        except Exception as error:row['status']=type(error).__name__+': '+str(error)
        output.append(row)
    return output


def failure_group(row):
    code=row['failure_code'];detail=row['failure_detail']
    if code=='empty_or_invalid_html':return 'SOURCE_HTML_UNUSABLE','Inspect original attachment or acquire official full text; do not retry conversion blindly'
    if code=='not_found':return 'SNAPSHOT_CONTENT_NOT_FOUND','Verify ID in pinned content; inspect official source; do not alter dataset ID'
    if code=='skipped_unverified':return 'EXISTING_FILE_PROVENANCE','Compare existing file with source and record ID/revision/hash before changing status'
    if 'mơ hồ/xung đột' in detail:return 'NUMBER_CONFLICT','Compare metadata/header/issuer/date; retain conflict until evidence resolves it'
    if 'Nhãn danh sách' in detail:return 'LIST_LABEL_INTEGRITY','Reproduce in isolated conversion; check generated list markers and saved paragraph order'
    if 'Số ký hiệu không hợp lệ' in detail:return 'NUMBER_UNSUPPORTED','Review raw number and header; extend only evidence-backed normalization'
    if 'ô bảng chồng nhau' in detail:return 'TABLE_OVERLAP','Inspect source rowspan/colspan; do not guess merged cells'
    if 'U+FFFD' in detail:return 'SOURCE_REPLACEMENT_CHARACTER','Inspect source encoding/original; do not silently replace damaged characters'
    if 'toàn vẹn' in detail:return 'TEXT_INTEGRITY','Locate exact source/output text difference before changing converter'
    return 'OTHER','Review exact error evidence'


def run(fetch=False):
    output=DATA/'readiness-review';output.mkdir(exist_ok=True)
    snapshots=output/'source-snapshots';snapshots.mkdir(exist_ok=True)
    originals=output/'replacement-originals';originals.mkdir(exist_ok=True)
    candidates=read_csv(DATA/'ung_vien_dan_su.csv');by_id={x['id']:x for x in candidates}
    before={name:digest((DATA/name).read_bytes()) for name in ('metadata.csv','ung_vien_dan_su.csv','docx_failures.csv')}
    audit=read_csv(DATA/'corpus_quality_audit.csv');audit_by={x['id']:x for x in audit}
    short=[x for x in audit if 'DOCX_SHORT' in x['flags'].split('|')]
    selected={x['id'] for x in short}|SHORT_SIX
    live={}
    if fetch:
        with ThreadPoolExecutor(max_workers=5) as pool:
            for future in as_completed([pool.submit(fetch_record,i,snapshots) for i in selected]):
                item=future.result();live[item['id']]=item
        print('OFFICIAL_RECORDS',len(live),flush=True)
    else:
        live={p.stem:json.loads(p.read_text(encoding='utf-8')) for p in snapshots.glob('*.json')}
    replacement=[]
    for identity in sorted(SHORT_SIX):
        record=live.get(identity,{})
        if fetch:replacement.extend(fetch_original(identity,record,originals))
    if replacement:write_csv(output/'replacement_downloads.csv',replacement)
    elif (output/'replacement_downloads.csv').exists():replacement=read_csv(output/'replacement_downloads.csv')
    previous_review={row['id']:row for row in read_csv(output/'short_documents_review.csv')} if (output/'short_documents_review.csv').exists() else {}
    previous_registry={row['id']:row for row in read_csv(output/'corpus_review_registry.csv')} if (output/'corpus_review_registry.csv').exists() else {}
    review=[]
    for row in short:
        identity=row['id'];candidate=by_id[identity];text=extract_docx(DATA/'lightrag'/row['docx_filename'])
        joined=re.sub(r'\s+',' ',text).strip()
        # Strong attachment instruction is evidence of scope dependency, not proof of a missing original.
        attachment=re.search(r'ban\s+hành\s+kèm\s+theo|Điều\s+1[.:]\s*Nay\s+ban\s+hành\s+bản\s+Quy\s+định',joined,re.I)
        if attachment:
            finding='ATTACHMENT_NOT_SHOWN_IN_SHORT_TEXT';next_action='Verify/download attached regulation; root decision alone cannot stand for attached rules'
        elif candidate['loai_van_ban']=='Lệnh':
            finding='SHORT_PROMULGATION_ORDER';next_action='Retain as separate order; find the promulgated law separately; verify original completeness'
        elif re.search(r'phê\s+chuẩn',joined,re.I):
            finding='SHORT_RATIFICATION_ACT';next_action='Retain as separate act; do not treat it as full text of the agreement'
        else:
            finding='SHORT_SUBSTANTIVE_ACT';next_action='Review own operative text; length alone does not justify exclusion'
        official=(live.get(identity,{}).get('payload',{}).get('data') or {})
        raw_html=(official.get('documentContent') or {}).get('content') or ''
        try:
            _,body,_,_=parse_html_content(raw_html);live_chars=len(re.sub(r'\s+',' ',html_identity_text(body)).strip())
        except ValueError:live_chars=''
        review.append({'id':identity,'number':candidate['so_ky_hieu'],'title':candidate['title'],'doc_type':candidate['loai_van_ban'],'docx_chars':row['docx_chars'],'finding':finding,'decision':'REVIEW_REQUIRED','next_action':next_action,'evidence':joined,'docx_sha256':row['docx_sha256'],'source_sha256':row['source_sha256'],'official_record_url':GATEWAY+identity,'official_record_saved':str((snapshots/(identity+'.json')).relative_to(output)).replace('\\','/') if identity in live else '', 'live_html_chars':live_chars,'original_pdf_name':official.get('documentContentFileName') or '', 'original_doc_name':official.get('documentContentFileDocName') or '', 'verified_number':'','verification_source':'','review_note':''})
    for row in review:
        row.update({key:previous_review.get(row['id'],{}).get(key,'') for key in ('verified_number','verification_source','review_note')})
    write_csv(output/'short_documents_review.csv',review)
    work=[]
    for row in read_csv(DATA/'docx_failures.csv'):
        group,action=failure_group(row)
        work.append({'id':row['id'],'number':row['so_ky_hieu'],'title':row['title'],'group':group,'failure_code':row['failure_code'],'evidence':row['failure_detail'],'next_action':action,'resolution_status':'OPEN','dataset_revision':row['dataset_revision'] or REVISION})
    write_csv(output/'failure_worklist.csv',work)
    # A separate registry models decisions, it does not enable/disable existing ingest.
    registry=[]
    for row in candidates:
        identity=row['id'];a=audit_by.get(identity,{})
        stage='NEEDS_SOURCE' if row['download_status']!='success' else ('HOLD_SOURCE_INCOMPLETE' if identity in SHORT_SIX else ('REVIEW_SHORT_TEXT' if identity in {x['id'] for x in short} else 'PENDING_CONTENT_AND_DOMAIN_REVIEW'))
        registry.append({'id':identity,'download_status':row['download_status'],'download_path':row['download_path'],'source_revision':REVISION,'source_sha256':a.get('source_sha256',''),'docx_sha256':a.get('docx_sha256',''),'source_quality':stage,'conversion_check':a.get('conversion_status','NOT_AUDITED'),'parser_review':'NOT_REVIEWED','civil_domain_review':'NOT_REVIEWED','legal_version_review':'NOT_REVIEWED','corpus_release_decision':'PENDING','decision_evidence':'short_source_review.csv' if identity in SHORT_SIX else ('short_documents_review.csv' if stage=='REVIEW_SHORT_TEXT' else ''),'reviewer':'','review_note':''})
    work_by={row['id']:row for row in work}
    for row in registry:
        if row['id'] in work_by:
            group=work_by[row['id']]['group']
            if group=='EXISTING_FILE_PROVENANCE':row['source_quality']='VERIFY_EXISTING_FILE'
            elif group in {'NUMBER_CONFLICT','LIST_LABEL_INTEGRITY','TABLE_OVERLAP','NUMBER_UNSUPPORTED','TEXT_INTEGRITY'}:row['source_quality']='SOURCE_READABLE_CONVERSION_BLOCKED'
        row.update({key:previous_registry.get(row['id'],{}).get(key,row.get(key,'')) for key in ('parser_review','civil_domain_review','legal_version_review','corpus_release_decision','decision_evidence','reviewer','review_note')})
    write_csv(output/'corpus_review_registry.csv',registry)
    assert before=={name:digest((DATA/name).read_bytes()) for name in before},'Source CSV changed'
    assert len(work)==416 and len(review)==37 and len(registry)==4093
    summary={'base_commit':'7a85e0b5e2c4652bc3da0bb593854268179e43f9','generated_at':datetime.now(timezone.utc).isoformat(),'source_csv_hashes':before,'failure_groups':dict(Counter(x['group'] for x in work)),'short_findings':dict(Counter(x['finding'] for x in review)),'official_snapshots':len(live),'downloaded_originals':sum(x['status']=='DOWNLOADED_UNVERIFIED_CONTENT' for x in replacement),'replacement_download_records':len(replacement),'corpus_registry_rows':len(registry),'corpus_modified':False}
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--fetch-official',action='store_true');args=parser.parse_args();run(args.fetch_official)

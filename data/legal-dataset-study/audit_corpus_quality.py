"""Read-only corpus quality audit. Only the separate report CSV is written."""
import argparse
import csv
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from lxml import etree

ROOT = Path(__file__).resolve().parents[2]
STUDY = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from backend.app.document_processing.html_content import parse_html_content, html_identity_text

FIELDS = ('id','title','docx_filename','docx_bytes','docx_sha256','docx_chars','docx_paragraphs',
          'docx_articles','source_status','download_status','download_integrity','dataset_revision','conversion_status','quality_status',
          'flags','source_chars','source_sha256','source_excerpt_start','source_excerpt_end',
          'docx_excerpt_start','docx_excerpt_end','review_note')
ARTICLE = re.compile(r'(?im)(?:^|\n)\s*Điều\s+\d+[a-zđ]?(?:\s*[.:]|\s*\n)')
ENDING = re.compile(r'(?:Nơi\s+nhận|TM\.|KT\.|CHỦ\s+TỊCH|BỘ\s+TRƯỞNG|hiệu\s+lực)', re.I)

def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))

def docx_text(path):
    with zipfile.ZipFile(path) as archive:
        tree = etree.fromstring(archive.read('word/document.xml'))
    parts = []
    for paragraph in tree.xpath('//*[local-name()="p"]'):
        line = ''.join(paragraph.xpath('.//*[local-name()="t"]/text()')).strip()
        if line:
            parts.append(line)
    return '\n'.join(parts), len(parts)

def compact(value):
    return re.sub(r'\s+', ' ', value).strip()

def compare(source, target):
    """Measure retained word order; whitespace and layout changes are ignored."""
    a = re.findall(r'\w+', source.casefold(), re.UNICODE)
    b = re.findall(r'\w+', target.casefold(), re.UNICODE)
    if not a:
        return None
    # Use several source windows; missing end or middle is a review signal.
    window = min(14, max(5, len(a)//10))
    if len(a)<window:
        return int(all(word in b for word in a))
    starts = sorted({0, max(0,len(a)//2-window//2), max(0,len(a)-window)})
    checks = []
    for start in starts:
        needle = a[start:start+window]
        checks.append(any(b[offset:offset+window]==needle for offset in range(max(0,len(b)-window+1))))
    return round(100*sum(checks)/len(checks))

def run(args):
    candidates = {row['id']:row for row in read_csv(args.candidates)}
    old = {row['id']:row for row in read_csv(args.output)} if args.output.exists() else {}
    source_files = {}
    for directory in args.html_dir:
        if directory.is_dir():
            for file in directory.glob('vbpl-*.html'):
                source_files[file.stem[5:]] = file
    if args.dataset_source:
        from datasets import load_dataset
        needed = set(candidates)
        stream = load_dataset('th1nhng0/vietnamese-legal-documents', 'content', split='data', streaming=True, revision='8977887f17be2defae4c5171d55562e1cde7d695')
        source_count = 0
        for document in stream:
            identity = str(document.get('id',''))
            if identity in needed and identity not in source_files:
                source_files[identity] = document.get('content_html') or ''
                source_count += 1
        print(json.dumps({'dataset_source_records':source_count},ensure_ascii=False),flush=True)
    output = []
    for file in sorted(args.docx_dir.glob('*.docx')):
        identity = next((key for key in candidates if file.name.endswith('-'+key+'.docx')), None)
        if identity is None:
            # Filenames are expected to end in ID; never guess an owner from number alone.
            continue
        candidate = candidates[identity]
        record = dict.fromkeys(FIELDS,'')
        record.update(id=identity,title=candidate.get('title',''),docx_filename=file.name,
                      docx_bytes=file.stat().st_size,docx_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                      download_status=candidate.get('download_status',''),dataset_revision='8977887f17be2defae4c5171d55562e1cde7d695',review_note=old.get(identity,{}).get('review_note',''))
        flags=[]
        try:
            text, count = docx_text(file)
            record.update(docx_chars=len(compact(text)),docx_paragraphs=count,docx_articles=len(ARTICLE.findall(text)),
                          docx_excerpt_start=compact(text[:220]),docx_excerpt_end=compact(text[-220:]))
        except (OSError,KeyError,ValueError,etree.XMLSyntaxError,zipfile.BadZipFile) as error:
            flags.append('DOCX_UNREADABLE')
            text=''
        source = source_files.get(identity)
        if source:
            data=source.read_bytes() if isinstance(source,Path) else source.encode('utf-8')
            record['source_sha256']=hashlib.sha256(data).hexdigest()
            try:
                _,body,_,_=parse_html_content(data.decode('utf-8-sig'))
                html_text=html_identity_text(body)
                record.update(source_status='SOURCE_READABLE',source_chars=len(compact(html_text)),
                              source_excerpt_start=compact(html_text[:220]),source_excerpt_end=compact(html_text[-220:]))
                if len(compact(html_text))<500: flags.append('SOURCE_VERY_SHORT')
                elif len(compact(html_text))<1000: flags.append('SOURCE_SHORT')
                if text:
                    raw_source=''.join(body.itertext())
                    without_space=lambda value: re.sub(r'\s+','',value)
                    verified=without_space(raw_source)==without_space(text)
                    if not verified and body.xpath('.//ol|.//ul'):
                        from docx import Document
                        from docx.oxml.ns import qn
                        from backend.app.document_processing.html_to_docx import _Converter, _doc_text
                        reference=Document()
                        converter=_Converter(reference)
                        converter.container(reference,body)
                        positions={paragraph:index for index,paragraph in enumerate(reference.element.body.iter(qn('w:p')))}
                        prefixes={positions[paragraph]:prefix for paragraph,prefix in converter.labels}
                        actual=Document(file)
                        verified=without_space(raw_source)==without_space(_doc_text(actual,prefixes))
                    retention=100 if verified else compare(html_text,text)
                    record['conversion_status']='FULL_TEXT_MATCH_IGNORING_LAYOUT_AND_GENERATED_LIST_LABELS' if verified else str(retention)+'%_SAMPLED_WINDOWS'
                    if retention is not None and retention<100: flags.append('SOURCE_WINDOWS_MISSING_IN_DOCX')
                    if len(compact(text))<len(compact(html_text))*.75: flags.append('DOCX_MUCH_SHORTER_THAN_SOURCE')
            except (UnicodeError,ValueError) as error:
                record['source_status']='SOURCE_UNREADABLE'
                flags.append('SOURCE_UNREADABLE')
        else:
            record['source_status']='SOURCE_NOT_LOCAL'
        length=int(record['docx_chars'] or 0)
        if length<500:flags.append('DOCX_VERY_SHORT')
        elif length<1000:flags.append('DOCX_SHORT')
        # Short legal acts can be complete; an absent article or signature alone is not a failure.
        if length>=1000 and not int(record['docx_articles']):flags.append('NO_NUMBERED_ARTICLE')
        if length>=1000 and not ENDING.search(text[-1000:]):flags.append('NO_END_MARKER')
        if candidate.get('docx_sha256'):
            record['download_integrity']='HASH_MATCH' if candidate['docx_sha256']==record['docx_sha256'] else 'HASH_MISMATCH'
            if record['download_integrity']=='HASH_MISMATCH':flags.append('RECORDED_HASH_MISMATCH')
        else:
            record['download_integrity']='NO_RECORDED_HASH'
        if not record['conversion_status']:
            record['conversion_status']='NOT_COMPARED' if not source else 'UNVERIFIED'
        hard={'DOCX_UNREADABLE','RECORDED_HASH_MISMATCH'}
        record['quality_status']='FAIL' if hard.intersection(flags) else ('REVIEW' if flags else ('PASS_SAMPLED' if source else 'UNVERIFIED'))
        record['flags']='|'.join(flags)
        output.append(record)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8-sig',newline='',dir=args.output.parent,delete=False) as stream:
        temp=Path(stream.name)
        writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader();writer.writerows(output)
    temp.replace(args.output)
    print(json.dumps({'documents':len(output),'status':dict(Counter(row['quality_status'] for row in output)),
                      'flags':dict(Counter(flag for row in output for flag in row['flags'].split('|') if flag)),
                      'output':str(args.output)},ensure_ascii=False))

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docx-dir',type=Path,default=STUDY/'data/lightrag')
    parser.add_argument('--candidates',type=Path,default=STUDY/'data/ung_vien_dan_su.csv')
    parser.add_argument('--html-dir',type=Path,action='append',default=[])
    parser.add_argument('--output',type=Path,default=STUDY/'data/corpus_quality_audit.csv')
    parser.add_argument('--dataset-source',action='store_true',help='Read pinned source HTML from Hugging Face during audit without storing it.')
    args=parser.parse_args()
    if args.output.resolve()==args.candidates.resolve():parser.error('Output cannot overwrite candidates CSV')
    run(args)

"""Staged recovery. Never writes to the corpus, metadata or download ledger."""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import audit_document_completeness as audit

root = audit.ROOT
out = root/'runtime/corpus-recovery'
if not out.exists() and (root/'runtime/recovery-62').is_dir():
    out = root/'runtime/recovery-62'
sys.path.insert(0, str(root))

from backend.app.document_processing.html_content import html_identity_text, parse_html_content
from backend.app.document_processing.document_number import identify_document_number
from backend.app.document_processing.html_to_docx import convert_html_to_docx


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(text):
    return re.sub(r'[\s\u200b\ufeff]+', '', text)


def equivalent(a, b):
    """Staging only. Preserve the actual header, including its punctuation."""
    def key(value):
        value = re.sub(r'^0+(?=\d)', '', value.upper().strip())
        return re.sub(r'(?<=[A-ZĐ])/', '-', value)
    return bool(a and b and key(a) == key(b))


def attachment(text, source, linked, own_number="", title=""):
    heading = re.compile(r'(?im)^[ \t]*(?:phụ lục|biểu mẫu|mẫu số|quy chế|quy định|danh mục)'
                         r'(?:[ \t]+(?:[ivx\d]+[a-z]?|số\s*\d+))?[ .:\t]*$')
    if heading.search(text):
        return 'ATT01'
    if heading.search(source) and compact(source) != compact(text):
        return 'ATT02'
    if linked:
        return 'ATT03'
    flat = ' '.join(text.lower().split())
    # A numbered act can be the current act. Never infer physical presence from a reference.
    ref = re.compile(r'kèm (?:theo|với) (?:quyết định|thông tư(?: liên tịch)?|nghị định|'
                     r'nghị quyết|quyêt định|văn bản|chỉ thị|luật) (?:số\s*:?\s*)?'
                     r'(này\b|\d+(?:[a-zđ])?(?:\s*[/\-]\s*[a-zđ0-9]+)+)(?![\w/-])')
    matches = list(ref.finditer(flat))
    normalize = lambda v: re.sub(r'\s+', '', v.casefold()).removeprefix('số:')
    own = normalize(own_number)
    if own and any(normalize(m[1]) == own for m in matches):
        return 'ATT08'
    if own and any(m[1] == 'này' and flat[:m.start()].endswith('ban hành ') for m in matches):
        return 'ATT09'
    if any(m[1] == 'này' for m in matches):
        return 'ATT05'
    # Ignore incidental requests to attach application forms. Preserve ambiguous annexes.
    triggers = list(re.finditer(r'(?:ban hành|phụ lục) (kèm (?:theo|với))\b', flat))
    if own and matches and triggers and all(t.start(1) in {m.start() for m in matches} for t in triggers):
        amendment = re.compile(r'\b(?:sửa đổi|bổ sung|sửa quy|bãi bỏ|thay thế|đính chính)\b')
        if amendment.search(title.casefold()) or any(
                amendment.search(flat[max(0, m.start()-240):m.start()]) for m in matches):
            return 'ATT07'
        return 'ATT04'
    if re.search(r'(?:không|không phải) (?:gửi|nộp|đính)?\s*kèm theo', flat) and flat.count('kèm theo') == 1:
        return 'ATT06'
    return 'ATT05'


def convert(path, row, header, current, result):
    from source_quality import assess_source
    if assess_source(path.read_text(encoding='utf-8-sig'), row)['decision'] == 'REJECT':
        return 'SOURCE_REJECT'
    number = row['so_ky_hieu']
    try:
        own, _ = identify_document_number(header)
    except ValueError:
        return 'HEADER_CONFLICT'
    mode = 'STRICT'
    if own and own != number and equivalent(own, number):
        number, mode = own, 'HEADER_VARIANT'
    with TemporaryDirectory(dir=out) as temp:
        for policy in ('reject', 'linearize'):
            try:
                target, _ = convert_html_to_docx(path, document_number=number, output_dir=temp,
                                                 dataset_id=row['id'], table_overlap_policy=policy)
                break
            except ValueError as exc:
                msg = str(exc)
                if 'chồng nhau' in msg and policy == 'reject':
                    mode = 'TABLE_LINEARIZED'
                    continue
                for phrase, code in [('xung đột', 'NUMBER_CONFLICT'), ('không hợp lệ','INVALID_NUMBER'),
                                     ('U+FFFD','ENCODING'), ('thứ tự','INTEGRITY')]:
                    if phrase in msg:
                        return code
                return 'CONVERSION_REVIEW'
        data = target.read_bytes()
        text, tables, issue = audit.extract(data)
        if issue or not compact(text):
            return 'INTEGRITY'
        if current is not None:
            return 'TEXT_MATCH' if compact(text) == compact(current) else 'TEXT_DIFF'
        dest = out/'converted'/row['id']
        dest.mkdir(parents=True, exist_ok=True)
        for p in Path(temp).iterdir():
            if p.is_file():
                (dest/p.name).write_bytes(p.read_bytes())
        result.update(candidate_sha256=digest(data), candidate_screen=audit.screen(text, row, tables)['status'])
        return mode




def stage_html(ids):
    import source_cache
    import pyarrow.parquet as pq
    dest = out/'html'
    dest.mkdir(exist_ok=True, parents=True)
    seen = set()
    for batch in pq.ParquetFile(source_cache.SourceCache().parquet_path).iter_batches(
            batch_size=128, columns=['id','content_html']):
        for idx, value in enumerate(batch.column(0).to_pylist()):
            key = str(value)
            if key not in ids:
                continue
            if key in seen:
                raise ValueError('Duplicate source ID ' + key)
            seen.add(key)
            (dest/(key+'.html')).write_bytes((batch.column(1)[idx].as_py() or '').encode())
    print('Snapshot:',len(seen),'of',len(ids))


def inspect_html(key, row, record, action):
    result = dict(id=key, action=action, reasons=record.get('reasons',''),
                  original_sha256=record.get('sha256',''), html_sha256='', comparison='',
                  attachment='', conversion='', candidate_sha256='', candidate_screen='')
    text = None
    if record:
        data = (audit.DATA/'lightrag'/record['filename']).read_bytes()
        if digest(data) != record['sha256']:
            raise ValueError('Stale audit ' + key)
        text = audit.extract(data)[0]
    path = out/'html'/(key+'.html')
    if not path.exists():
        result['comparison'] = 'MISSING'
        return result
    raw = path.read_bytes()
    result['html_sha256'] = digest(raw)
    try:
        _, body, _, _ = parse_html_content(raw.decode('utf-8-sig'))
    except ValueError:
        result['comparison'] = 'UNREADABLE'
        return result
    source = html_identity_text(body)
    if text is not None:
        result['comparison'] = 'MATCH' if compact(text) == compact(source) else 'DIFF'
        if 'CHECK_ATTACHMENT' in record['reasons']:
            linked = any(re.search(r'\.(?:docx?|pdf|xlsx?|zip)(?:[?#]|$)', link, re.I)
                         for link in body.xpath('.//a/@href'))
            result['attachment'] = attachment(text, source, linked, row["so_ky_hieu"], row["title"])
    else:
        result['comparison'] = 'HAS_TEXT'
    if result['comparison'] == 'DIFF' and body.xpath('.//li'):
        if convert(path, row, source, text, result) == 'TEXT_MATCH':
            result['comparison'] = 'LIST_REPLAY_MATCH'
    if action in ('VERIFY_ID','CHECK_CONVERSION'):
        result['conversion'] = convert(path, row, source, text, result)
    return result


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return {r['id']:r for r in csv.DictReader(stream)}


def save_csv(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def analyze(queue, records, candidates, ids):
    results = []
    for key in sorted(ids):
        action = queue.get(key, {}).get('action','REVIEW')
        results.append(inspect_html(key, candidates[key], records.get(key, {}), action))
    save_csv(out/'analysis.csv', results)
    for col in ('comparison','attachment','conversion'):
        print(col, Counter(r[col] for r in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('html','fetch','analyze','report'):
        parser.add_argument('--'+option, action='store_true')
    args = parser.parse_args()
    queue = read_csv(audit.OUT/'recovery_queue.csv')
    records = read_csv(audit.OUT/'document_completeness.csv')
    candidates = audit.rows('ung_vien_dan_su')
    ids = set(queue) | {k for k,v in records.items() if v['status'] != 'PASS'}
    if any(not re.fullmatch(r'[0-9a-zA-Z_-]+', k) or k not in candidates for k in ids):
        raise ValueError('Unexpected ID in audit')
    out.mkdir(exist_ok=True, parents=True)
    if args.html:
        stage_html(ids)
    if args.fetch:
        fetch(queue)
    if args.analyze:
        analyze(queue, records, candidates, ids)
    if args.report:
        report(queue, candidates, ids)


ACTIONS = ('RECOVER_INCOMPLETE','RESTORE_OR_VERIFY_FALLBACK','VERIFY_FALLBACK',
           'MANUAL_FALLBACK','SEARCH_SOURCE')


def fetch(queue):
    import fetch_official_source as f
    pool, allrows = f.load_source_error_pool(catalog_db=None)
    limiter = f.RateLimiter(min_interval=1.8)
    opener = f.make_default_opener()
    for action in ACTIONS:
        for key, task in queue.items():
            if task['action'] != action:
                continue
            path = out/(key+'.json')
            if path.exists():
                continue
            row = pool.get(key) or dict(allrows[key], failure_code='SOURCE_INCOMPLETE')
            entry, _ = f.process_one_candidate(row, output_dir=out, corpus_dir=out/'docx',
                                                opener=opener, limiter=limiter)
            path.write_text(json.dumps(entry, ensure_ascii=False), encoding='utf8')


def verified_bytes(entry, kind):
    path = (root/entry[kind+'_path']).resolve()
    if not path.is_relative_to((out/kind).resolve()):
        raise ValueError('Unexpected staged file location')
    data = path.read_bytes()
    if digest(data) != entry[kind+'_sha256']:
        raise ValueError('Staged hash mismatch ' + entry['id'])
    return data


def report(queue, candidates, ids):
    prior = audit.rows('fallback_sources')
    results = read_csv(out/'analysis.csv')
    if set(results) != ids:
        raise ValueError('Re-run --analyze after changing the audit')
    from urllib.parse import urlsplit
    for key, row in results.items():
        raw = out/'html'/(key+'.html')
        if (digest(raw.read_bytes()) if raw.exists() else '') != row['html_sha256']:
            raise ValueError('Snapshot changed ' + key)
        if row['action'] != queue.get(key, {}).get('action','REVIEW'):
            raise ValueError('Queue changed ' + key)
        row['source_url'] = ''
        row.update(provider='', pdf_sha256='', previous_pdf='', fallback='', number_check='',
                   candidate_words='', decision='REVIEW')
        if row['conversion'] in ('STRICT','TABLE_LINEARIZED','HEADER_VARIANT'):
            paths = list((out/'converted'/key).glob('*.docx'))
            if len(paths) != 1 or digest(paths[0].read_bytes()) != row['candidate_sha256']:
                raise ValueError('Check staged conversion ' + key)
        if row['action'] not in ACTIONS:
            continue
        entry = json.loads((out/(key+'.json')).read_bytes())
        if entry['id'] != key:
            raise ValueError('Unexpected fallback identity')
        row.update(provider=entry.get('source_provider',''), fallback=entry['result_status'])
        url = urlsplit(entry.get('source_file_url',''))
        if url.scheme == 'https' and url.netloc in ('vbpl-bientap-gateway.moj.gov.vn','vbpl.vn',
                                                     'congbaocdn.chinhphu.vn','congbao.chinhphu.vn'):
            row['source_url'] = url._replace(query='', fragment='').geturl()
        if entry.get('pdf_sha256'):
            verified_bytes(entry, 'pdf')
            row['pdf_sha256'] = entry['pdf_sha256']
            old = prior.get(key, {}).get('pdf_sha256')
            if old:
                row['previous_pdf'] = 'MATCH' if old == entry['pdf_sha256'] else 'DIFF'
        if row['fallback'] == 'converted':
            data = verified_bytes(entry, 'docx')
            text, tables, issue = audit.extract(data)
            check = audit.screen(text, candidates[key], tables)
            number = candidates[key]['so_ky_hieu']
            found = entry.get('resolved_document_number')
            if not row['pdf_sha256'] or not row['source_url']:
                raise ValueError('Missing source for ' + key)
            row.update(candidate_sha256=digest(data), candidate_screen=issue or check['status'],
                       candidate_words=check['words'],
                       number_check='MATCH' if number and (found or '').upper() == number.upper() else 'CHECK')
    save_csv(out/'recovery.csv', list(results.values()))
    for action in ACTIONS:
        group = [r for r in results.values() if r['action']==action]
        print(action, Counter(r['fallback'] for r in group), Counter(r['previous_pdf'] for r in group))
    print('Candidate screens', Counter(r['candidate_screen'] for r in results.values()))

if __name__ == '__main__':
    main()

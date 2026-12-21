"""Offline screening only. PASS means no flagged defect, not legal certification."""
import csv
import hashlib
import json
import re
import zipfile
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from io import BytesIO
from pathlib import Path
from unicodedata import normalize
from lxml import etree

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / 'data'
OUT = ROOT / 'runtime' / 'completeness'
ID = re.compile(r'-(\d+|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$', re.I)
ARTICLE = re.compile(r'(?im)(?:^[^\S\n]*(?:[-–•][ \t]*)?|[ \t\xa0]{4,})điều[ \t]*(\d{1,4})(?:[.:](?!\d)|[ \t]+|$)')
PROFILES = {
    'quyết định': r'quyết định\s*:|quyết định ban hành',
    'nghị quyết': r'quyết nghị\s*:|thông qua\s*:',
    'chỉ thị': r'yêu cầu|chỉ thị\s*:|giao cho|có trách nhiệm|tổ chức thực hiện',
    'thông tư': r'hướng dẫn|quy định|thực hiện|áp dụng',
    'thông tư liên tịch': r'hướng dẫn|quy định|thực hiện|áp dụng',
}
STRUCTURED = {'luật', 'bộ luật', 'pháp lệnh', 'nghị định', 'văn bản hợp nhất'}


def words(text):
    return re.findall(r'[^\W_]+', normalize('NFC', text).casefold())


def screen(text, row, tables=0):
    text = normalize('NFC', text)
    norm = re.sub(r'\s+', ' ', text.casefold()).strip()
    kind = row.get('loai_van_ban', '').strip().casefold()
    tokens = words(text)
    title = words(row.get('title', ''))
    ratio = SequenceMatcher(None, title, tokens, autojunk=False).ratio() if title and len(tokens) <= 160 else 0
    numbers = [int(m[1]) for m in ARTICLE.finditer(text)]
    flags = []
    def result(status, reason):
        return dict(status=status, reasons=reason, words=len(tokens), articles=len(numbers),
                    similarity=round(ratio, 4) if title and len(tokens) <= 160 else '',
                    start=norm[:190], end=norm[-190:])
    if not tokens:
        return result('HOLD', 'NO_READABLE_TEXT')
    declaration = re.search(r'\bnay công bố\s*:?\s*(.+)', norm)
    operative = re.search(r'\b(?:quyết nghị|quyết định)\s*:\s*\S|có hiệu lực|chịu trách nhiệm|'
                          r'\bđiều\s+\d+[a-zđ]?\s*[.:]|nay công bố|phải thực hiện', norm)
    if ratio >= .75 and len(tokens) <= 90 and not operative and not tables:
        return result('HOLD', 'TITLE_OR_SUMMARY_ONLY')
    if '\ufffd' in text:
        flags.append('DAMAGED_TEXT')
    if re.search(r'[:;,(]$|(?<![./\xad])-$|(?:như sau|gồm có|bao gồm)$', norm):
        flags.append('ABRUPT_END')
    if 1 in numbers:
        numbers = numbers[numbers.index(1):]
    if re.match(r'^(?:[a-zđ]\)|\d+[.)]\s)', norm) or (numbers and numbers[0] > 1):
        flags.append('CHECK_START')
    if any(y > x+1 and x+1 not in numbers[i+2:] for i, (x, y) in enumerate(zip(numbers, numbers[1:]))):
        flags.append('ARTICLE_GAP')
    if re.search(r'ban hành (?:kèm theo|kèm với|bản quy (?:chế|định))|phụ lục (?:kèm theo|ban hành)', norm):
        attachment = re.search(r'(?im)^\s*(?:phụ lục|biểu (?:mức|phí)|quy chế|quy định|danh mục|'
                               r'điều lệ|bảng giá|quy tắc|quy trình|mẫu số)\b', text)
        if not attachment and not tables and numbers.count(1) < 2:
            flags.append('CHECK_ATTACHMENT')
    if kind == 'lệnh' and declaration:
        if not (re.search(r'chủ tịch nước', norm) and 'căn cứ' in norm
                and re.search(r'đã được|thông qua|phê chuẩn', declaration[1])):
            flags.append('CHECK_PROMULGATION')
        if not flags:
            return result('PASS', 'SHORT_PROMULGATION_ORDER')
    elif kind in STRUCTURED and not numbers:
        flags.append('NO_ARTICLE_STRUCTURE')
    elif not numbers and kind in PROFILES and not re.search(PROFILES[kind], norm):
        flags.append('CHECK_BODY')
    if len(tokens) < 100:
        flags.append('SHORT_CHECK')
    if len(text.splitlines()) <= 2 and not tables:
        flags.append('LOW_STRUCTURE')
    if not numbers and not operative and len(tokens) < 200:
        flags.append('WEAK_BODY')
    if not row:
        flags.append('NO_METADATA')
    return result('REVIEW', '|'.join(flags)) if flags else result('PASS', 'NO_BLOCKING_SIGNAL')


def extract(data):
    if data.startswith(b'version https://git-lfs.github.com/spec/'):
        return '', 0, 'LFS_POINTER'
    with zipfile.ZipFile(BytesIO(data)) as z:
        xml = etree.fromstring(z.read('word/document.xml'), etree.XMLParser(resolve_entities=False, no_network=True))
    w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    body = xml.find(w+'body')
    if body is None:
        raise ValueError('no body')
    lines = [''.join(t.text or '' for t in p.iter(w+'t')).strip() for p in body.iter(w+'p')]
    return '\n'.join(filter(None, lines)), sum(1 for _ in body.iter(w+'tbl')), ''


def rows(name):
    with (DATA/(name+'.csv')).open(encoding='utf-8-sig', newline='') as f:
        return {r['id']: r for r in csv.DictReader(f)}


def check(path, row, previous):
    locked = False
    try:
        raw = path.read_bytes()
    except PermissionError:
        # The index identifies the current staged revision, not the locked working copy.
        pointer = subprocess.run(
            ['git', 'show', ':' + path.relative_to(ROOT).as_posix()],
            cwd=ROOT, capture_output=True, check=False)
        match = re.search(rb'(?m)^oid sha256:([a-f0-9]{64})\r?$', pointer.stdout)
        if pointer.returncode or not pointer.stdout.startswith(b'version https://git-lfs.github.com/spec/v1') or not match:
            raise PermissionError('No LFS pointer in index') from None
        digest = match[1].decode('ascii')
        git_dir = subprocess.check_output(['git','rev-parse','--git-common-dir'], cwd=ROOT, text=True).strip()
        raw = (ROOT/git_dir/'lfs/objects'/digest[:2]/digest[2:4]/digest).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('invalid LFS copy')
        locked = True
    digest = hashlib.sha256(raw).hexdigest()
    text, tables, problem = extract(raw)
    r = screen(text, row, tables)
    if problem:
        r.update(status='HOLD', reasons=problem)
    same = previous.get('docx_sha256') == digest
    problems = []
    if row.get("download_status") == "failed":
        problems.append("UNVERIFIED_FILE_ID")
    if locked:
        problems.append('LOCAL_LOCKED')
    if row.get('docx_sha256') and row['docx_sha256'] != digest:
        problems.append('HASH_MISMATCH')
    if previous and not same:
        problems.append('AUDIT_STALE')
    if row and Path(row.get('download_path','')).name != path.name:
        problems.append('PATH_MISMATCH')
    if problems:
        if r['status'] == 'PASS':
            r['status'] = 'REVIEW'
        r['reasons'] += '|'+'|'.join(problems)
    return dict(r, sha256=digest, paragraphs=len(text.splitlines()), tables=tables,
                source='LFS_COPY' if locked else 'LOCAL', old_hash_match=same)


def run():
    candidates = rows('ung_vien_dan_su')
    prior = rows('corpus_quality_audit')
    short = rows('short_source_review')
    fallback = rows('fallback_sources')
    names = {Path(r['download_path']).name: k for k,r in candidates.items() if r['download_path']}
    records = []
    for p in sorted((DATA/'lightrag').glob('*.docx')):
        match = ID.search(p.stem)
        identity = match[1] if match else names.get(p.name, '')
        row = candidates.get(identity, {})
        try:
            report = check(p, row, prior.get(identity, {}))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, etree.XMLSyntaxError, RuntimeError) as error:
            report = dict(status='REVIEW', reasons=type(error).__name__, source='UNREADABLE')
        old = short.get(identity, {})
        confirmed = bool(old.get('conclusion') == 'SOURCE_INCOMPLETE' and report.get('source') == 'LOCAL' and report.get('old_hash_match')
                         and old.get('source_sha256') and old['source_sha256'] == prior[identity]['source_sha256'])
        if confirmed:
            report['status'] = 'HOLD'
            report['reasons'] += '|SOURCE_INCOMPLETE'
        records.append(dict(id=identity, filename=p.name, size=p.stat().st_size,
                            number=row.get('so_ky_hieu',''), kind=row.get('loai_van_ban',''),
                            title=row.get('title',''), prior_review=old.get('reference_evidence',''),
                            url=old.get('reference_url',''), confirmed=confirmed,
                            fallback=fallback.get(identity,{}).get('result_status',''), **report))
    counts = Counter(r['id'] for r in records)
    for r in records:
        if not r['id'] or counts[r['id']] > 1:
            if r['status'] == 'PASS':
                r['status'] = 'REVIEW'
            r['reasons'] += '|CHECK_ID'
    records.sort(key=lambda r: (r['size'],r['filename']))
    OUT.mkdir(exist_ok=True,parents=True)
    fields = list(dict.fromkeys(k for r in records for k in r))
    for name,group in [('document_completeness', records), ('review',[r for r in records if r['status']=='REVIEW']),
                       ('hold',[r for r in records if r['status']=='HOLD'])]:
        with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=fields)
            writer.writeheader()
            writer.writerows(group)
    # Planning only: no automatic promotion into the corpus or overwriting of success rows.
    queue = []
    for r in records:
        if r['confirmed']:
            queue.append((r['id'],r['number'],'RECOVER_INCOMPLETE',r['sha256'],r['url']))
    for k, row in candidates.items():
        if row['download_status'] != 'failed':
            continue
        f = fallback.get(k, {})
        code = row['download_result'].split(':')[0]
        action = {'conversion_error':'CHECK_CONVERSION','skipped_unverified':'VERIFY_ID',
                  'empty_or_invalid_html':'SEARCH_SOURCE','not_found':'SEARCH_SOURCE'}.get(code,'REVIEW')
        if f:
            if f['result_status'] == 'converted':
                target = (ROOT/f['docx_path']).resolve()
                valid = (target.is_relative_to((ROOT/'runtime').resolve()) and target.is_file()
                         and hashlib.sha256(target.read_bytes()).hexdigest() == f['docx_sha256'])
                action = 'VERIFY_FALLBACK' if valid else 'RESTORE_OR_VERIFY_FALLBACK'
            else:
                action = 'MANUAL_FALLBACK'
        queue.append((k,row['so_ky_hieu'],action,f.get('docx_sha256',''),f.get('source_file_url','')))
    with (OUT/'recovery_queue.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['id','number','action','recorded_hash','reference_url'])
        writer.writerows(queue)
    summary = dict(queue=Counter(r[2] for r in queue), total=len(records), by_status=Counter(r['status'] for r in records),
                   by_reason=Counter(k for r in records for k in r['reasons'].split('|')),
                   sources=Counter(r['source'] for r in records),
                   missing_success=sum(k not in counts and r['download_status']=='success' for k,r in candidates.items()))
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    print(summary)
    if '--check' in __import__('sys').argv:
        expected = json.loads(Path(__file__).with_name('completeness-baseline.json').read_text(encoding='utf8'))
        for field, value in expected.items():
            if value != summary[field]:
                raise SystemExit(f'Completeness changed: {field}, expected {value}, got {summary[field]}')


if __name__ == '__main__':
    run()

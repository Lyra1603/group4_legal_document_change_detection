from collections import defaultdict
import csv
from hashlib import file_digest
import json
from pathlib import Path
import re

from data.gold.eval.match import scored_sides, without_notes

HERE = Path(__file__).resolve().parents[1]


def predictions(folder, *, verified_base_number=None):
    from backend.app.document_processing.parser.legal_structure_parser import parse_docx
    from backend.app.document_processing.document_adapter import adapt_documents
    from backend.app.document_processing.amendment_linker import link_amendments
    docs = [parse_docx(folder/f'{role}.docx', document_id=role) for role in ('v1', 's')]
    items, _ = link_amendments(adapt_documents(docs), verified_base_number=verified_base_number)
    for item in items:
        if item['applicability'] == 'OTHER_DOCUMENT':
            continue
        locator = item['target_locator']
        if locator.startswith('Điều '):
            locator = locator.split(' (')[0].split(' ·')[0]
        yield dict(item, locator=locator)


MIN_REVIEWED_CASES = 30
FILES = {'v1': ('BASE', 'v1.docx'), 's': ('AMENDMENT', 's.docx'),
         'vbhn': ('REFERENCE', 'vbhn.docx'), 'gold': ('GOLD', 'gold.json')}


def load_groups(gold_dir):
    groups = defaultdict(list)
    with (gold_dir/'manifest.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            case = row['pair_id']
            if not re.fullmatch(r'case_[0-9]+', case or ''):
                raise ValueError(f'Invalid case ID: {case}')
            groups[case].append(row)
    return groups


def verify_reviewed_case(case, rows, gold_dir):
    from backend.app.document_processing.parser.legal_structure_parser import parse_docx
    from backend.app.schemas.contracts import AmendmentItem
    from backend.app.schemas.report_validation import validate_payload, validate_sources

    records = {r['document_id']: r for r in rows}
    if len(rows) != len(FILES) or records.keys() != FILES.keys():
        raise ValueError('manifest must contain exactly one V1, S, VBHN and gold row')
    people = {(r['annotator'].strip().casefold(), r['reviewer'].strip().casefold()) for r in rows}
    if len(people) != 1:
        raise ValueError('manifest rows disagree on annotator or reviewer')
    annotator, reviewer = next(iter(people))
    if not annotator or not reviewer or annotator == reviewer:
        raise ValueError('an independent reviewer must be recorded')
    folder = gold_dir/case
    documents = {}
    for identity, (role, name) in FILES.items():
        record, path = records[identity], folder/name
        manifest_path = Path(record['local_path'])
        if (record['role'] != role or tuple(manifest_path.parts[-2:]) != (case, name)
                or not path.resolve().is_relative_to(gold_dir.resolve())):
            raise ValueError(f'invalid role or path for {identity}')
        with path.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != record['sha256']:
                raise ValueError(f'SHA-256 mismatch for {identity}')
        if identity != 'gold':
            parsed = parse_docx(path, document_id=identity)
            documents[identity] = {'blocks': parsed['source_blocks']}

    gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
    if (gold.get('case_id') != case or not isinstance(gold.get('directives'), list)
            or not gold['directives'] or gold.get('pending_editorial_notes')):
        raise ValueError('invalid case identity, missing directives or pending editorial notes')
    reviews = gold.get('after_review', {})
    if not isinstance(reviews, dict) or any(
            not isinstance(review, dict) or review.get('basis') != 'S' for review in reviews.values()):
        raise ValueError('unresolved or invalid S/VBHN content review')
    source_ids = tuple(gold['sources'][identity]['id'] for identity in ('v1', 's', 'vbhn'))
    if any(not isinstance(x, str) or not x.strip() for x in source_ids) or len(set(source_ids)) != 3:
        raise ValueError('three distinct source IDs are required')
    for identity, source_id in zip(('v1', 's', 'vbhn'), source_ids):
        source = gold['sources'][identity]
        if (source['number'] != records[identity]['document_number']
                or not records[identity]['parent_files'].endswith(':' + source_id)):
            raise ValueError(f'gold source and manifest disagree for {identity}')
    amendment_ids = set()
    for item in gold['directives']:
        validate_payload(AmendmentItem, item)
        aid = item['amendment_id']
        if (aid in amendment_ids or item['needs_review'] or item['review_reason']
                or item['applicability'] != 'APPLIES' or item['operation'] not in {'AMEND', 'ADD', 'REPEAL'}
                or item['after_basis'] == 'UNRESOLVED' or not item['target_locator'].strip()):
            raise ValueError('duplicate, unresolved or invalid directive')
        amendment_ids.add(aid)
        evidence_roles = {e['document_id'] for e in item['evidence']}
        if item['instruction']['document_id'] != 's' or not {'s', 'v1', 'vbhn'} <= evidence_roles:
            raise ValueError('a directive must include evidence from S, V1 and VBHN')
        validate_sources(item, documents)
        sides = scored_sides(item['operation'])
        for side in sides:
            if not (item[side+'_text'] or '').strip():
                raise ValueError('missing text on a scored side')
        if item['operation'] == 'ADD' and item['before_text'] is not None:
            raise ValueError('ADD must have an absent before side')
        if item['operation'] == 'REPEAL' and (item['after_text'] is not None or item['after_basis'] != 'ABSENT'):
            raise ValueError('REPEAL must have an absent after side')
        review = reviews.get(aid)
        if review and ('after' not in sides or not isinstance(review.get('start'), int)
                       or not isinstance(review.get('end'), int)
                       or not 0 <= review['start'] < review['end'] <= len(item['instruction']['quote'])
                       or not item['instruction']['quote'][review['start']:review['end']].strip()):
            raise ValueError('invalid S content review span')
        notes = gold.get('editorial_notes', {}).get(aid, [])
        if notes:
            if 'after' not in sides:
                raise ValueError('editorial notes must refer to an after side')
            without_notes(item['after_text'], notes)
    if (reviews.keys() | gold.get('editorial_notes', {}).keys()) - amendment_ids:
        raise ValueError('content review refers to an unknown directive')
    return source_ids, tuple(records[identity]['sha256'] for identity in ('v1', 's', 'vbhn'))


def readiness(gold_dir=HERE, groups=None, *, verify=None):
    from xml.etree.ElementTree import ParseError
    from zipfile import BadZipFile

    gold_dir = Path(gold_dir)
    if groups is None:
        groups = load_groups(gold_dir)
    accepted, invalid = [], {}
    technical, unreviewed = 0, 0
    checked_sources, checked_hashes = set(), set()
    for case, rows in groups.items():
        splits = {r['split'].strip().casefold() for r in rows}
        statuses = {r['review_status'] for r in rows}
        if (len(splits) != 1 or '' in splits or len(statuses) != 1
                or not statuses <= {'REVIEWED', 'UNREVIEWED'}):
            invalid[case] = 'inconsistent or blank split/review status'
            continue
        if splits == {'technical'}:
            technical += 1
            continue
        if statuses == {'UNREVIEWED'}:
            unreviewed += 1
            continue
        try:
            source_ids, hashes = (verify or verify_reviewed_case)(case, rows, gold_dir)
            if source_ids in checked_sources or hashes in checked_hashes:
                raise ValueError('duplicate reviewed source triple')
        except (ValueError, KeyError, TypeError, OSError, BadZipFile, ParseError, AttributeError) as exc:
            invalid[case] = str(exc)
            continue
        checked_sources.add(source_ids)
        checked_hashes.add(hashes)
        accepted.append(case)
    return dict(ready=len(accepted) >= MIN_REVIEWED_CASES and not invalid,
                required_reviewed_cases=MIN_REVIEWED_CASES, reviewed_cases=len(accepted),
                reviewed_case_ids=accepted, technical_cases=technical,
                unreviewed_nontechnical_cases=unreviewed, invalid_cases=invalid)

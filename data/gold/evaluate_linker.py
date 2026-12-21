"""Measure locator matches and diagnose source-aligned content differences."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import file_digest
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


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


def normalize(text):
    return None if text is None else ' '.join(text.split())


def without_notes(text, notes):
    """Strip only explicitly annotated VBHN spans, never generic numbers."""
    end = len(text)
    for note in sorted(notes, key=lambda n: n['offset'], reverse=True):
        pos, marker = note['offset'], note['marker']
        if not marker or pos < 0 or pos + len(marker) > end or not text.startswith(marker, pos):
            raise ValueError(f'Invalid editorial annotation at {pos}')
        text = text[:pos] + text[pos+len(marker):]
        end = pos
    return text


def compare_text(expected, actual, notes=()):
    clean = without_notes(expected, notes) if notes else expected
    left, right = normalize(clean), normalize(actual)
    if left == right or normalize(expected) == right:
        return {'match': True, 'notes_ignored': len(notes)}
    if right is None or left is None:
        return {'match': False, 'reason': 'MISSING' if right is None else 'UNEXPECTED'}
    start = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b),
                 min(len(left), len(right)))
    return dict(match=False, reason='DIFFERENT', offset=start,
                expected=left[max(0, start-30):start+60], actual=right[max(0, start-30):start+60])


def scored_sides(operation):
    return {'ADD': ('after',), 'REPEAL': ('before',)}.get(operation, ('before', 'after'))


def diagnose(gold, predictions):
    """Use the S block to distinguish missed instructions from unresolved targets."""
    remaining = set(range(len(predictions)))
    records = []
    groups = defaultdict(list)
    for d in gold['directives']:
        block = gold.get('instruction_blocks', {}).get(d['amendment_id'],
                                                        d['instruction']['source_refs'][0])
        if block not in d['instruction']['source_refs']:
            raise ValueError('Instruction anchor outside source evidence')
        groups[block].append(d)
    for block, directives in groups.items():
        hits = [i for i in sorted(remaining) if block in predictions[i]['instruction']['source_refs']]
        # Reserve exact pairs first. One unresolved output cannot earn several matches.
        pending = list(directives)
        for mode in ('pair', 'locator', 'operation', 'any'):
            for d in pending.copy():
                choices = []
                for i in hits:
                    if i not in remaining:
                        continue
                    pred = predictions[i]
                    op = pred['operation'] == d['operation']
                    loc = pred['locator'] == d['target_locator']
                    if not {'pair': op and loc, 'locator': loc, 'operation': op, 'any': True}[mode]:
                        continue
                    choices.append(i)
                if not choices:
                    continue
                idx = choices[0]
                remaining.remove(idx)
                pending.remove(d)
                pred = predictions[idx]
                errors = []
                rec = dict(id=d['amendment_id'], block=block, operation=d['operation'],
                           locator=d['target_locator'], prediction=pred['amendment_id'],
                           predicted_operation=pred['operation'], predicted_locator=pred['locator'],
                           applicability=pred['applicability'], reason=pred['review_reason'], errors=errors)
                if pred['operation'] != d['operation']:
                    errors.append('WRONG_OPERATION')
                if pred['locator'] != d['target_locator']:
                    errors.append('UNRESOLVED_TARGET' if pred['applicability']=='UNRESOLVED'
                                  else 'WRONG_TARGET')
                review = gold.get('after_review', {}).get(d['amendment_id'])
                if review:
                    rec['after_review'] = review
                if not errors:
                    for side in scored_sides(d['operation']):
                        key = side+'_text'
                        notes = gold.get('editorial_notes', {}).get(d['amendment_id'], []) if side=='after' else []
                        expected = d[key]
                        if side == 'after' and review:
                            if review['basis'] == 'CONFLICT':
                                continue
                            if review['basis'] != 'S':
                                raise ValueError('Unknown comparison basis')
                            quote = d['instruction']['quote']
                            start, end = review['start'], review['end']
                            if not 0 <= start < end <= len(quote):
                                raise ValueError('Invalid instruction span')
                            expected = quote[start:end]
                            notes = ()
                            rec['vbhn_comparison'] = compare_text(d[key], pred[key])
                        rec[side] = compare_text(expected, pred[key], notes)
                        if not rec[side]['match']:
                            errors.append('WRONG_'+side.upper())
                records.append(rec)
        for d in pending:
            records.append(dict(id=d['amendment_id'], block=block, operation=d['operation'],
                                locator=d['target_locator'],
                                errors=['MISSING_TARGET' if hits else 'MISSED_INSTRUCTION']))
    extras = [dict(id=predictions[i]['amendment_id'], blocks=predictions[i]['instruction']['source_refs'],
                   operation=predictions[i]['operation'], locator=predictions[i]['locator'],
                   reason=predictions[i]['review_reason']) for i in sorted(remaining)]
    return records, extras


def summarize(records):
    result = {}
    for op in sorted({r['operation'] for r in records}):
        sides = scored_sides(op)
        rows = [r for r in records if r['operation']==op and all(s in r for s in sides)]
        eligible = [r for r in records if r['operation'] == op]
        denominators = {s: sum(s in r for r in eligible) for s in sides}
        counts = {s: sum(r[s]['match'] for r in eligible if s in r) if s in sides else None
                  for s in ('before', 'after')}
        matches = sum(not r['errors'] for r in rows)
        result[op] = dict(compared=len(rows), denominators=denominators, **counts, unit_matches=matches,
                          both=matches if len(sides)==2 else None)
    return result


def measure(expected, actual):
    gold, found = Counter(expected), Counter(actual)
    correct = gold & found
    metrics = {}
    for operation in sorted({k[1] for k in gold | found}):
        tp, total, predicted = (sum(n for key, n in c.items() if key[1] == operation)
                                for c in (correct, gold, found))
        metrics[operation] = dict(matches=tp, expected=total, predicted=predicted,
                                  precision=tp/predicted if predicted else None,
                                  recall=tp/total if total else None)
    return dict(by_operation=metrics, missed=list((gold-found).elements()),
                extra=list((found-gold).elements()))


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


def readiness(gold_dir=HERE, groups=None):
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
            source_ids, hashes = verify_reviewed_case(case, rows, gold_dir)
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


def evaluate(gold_dir=HERE, include_drafts=False, *, reviewed_preview=False):
    if include_drafts and reviewed_preview:
        raise ValueError("Choose one preview mode")
    gold_dir = Path(gold_dir)
    sha = lambda ref: subprocess.check_output(['git','rev-parse',ref], cwd=ROOT, text=True).strip()
    expected, actual, cases = [], [], []
    diagnostics, unmatched = [], []
    groups = load_groups(gold_dir)
    gate = readiness(gold_dir, groups) if not include_drafts else None
    if reviewed_preview and (gate['invalid_cases'] or not gate['reviewed_case_ids']):
        raise ValueError("Reviewed preview needs valid reviewed cases and no invalid cases")
    if gate is not None and not reviewed_preview and not gate['ready']:
        raise ValueError(f"Official baseline blocked: {gate['reviewed_cases']}/{MIN_REVIEWED_CASES} "
                         "valid reviewed cases. Run --check-readiness for details or --include-drafts for preview.")
    eligible = groups.keys() if include_drafts else gate['reviewed_case_ids']
    for case in eligible:
        folder = gold_dir/case
        gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
        cases.append(case)
        for item in gold['directives']:
            expected.append((case, item['operation'], item['target_locator']))
        # Mirror the demo after V1 confirmation. Never use the expected target
        # or the operation to filter predictions, including unresolved ones.
        number = None
        if not include_drafts:
            number = next(r['document_number'] for r in groups[case] if r['document_id'] == 'v1')
            if not number.strip():
                raise ValueError(f'Missing reviewed V1 number for {case}')
        found = list(predictions(folder, verified_base_number=number))
        actual.extend((case, p['operation'], p['locator']) for p in found)
        records, extras = diagnose(gold, found)
        diagnostics.extend(dict(case=case, **r) for r in records)
        unmatched.extend(dict(case=case, **r) for r in extras)
    counts = Counter(e for r in diagnostics for e in r['errors'])
    categories = ('MISSED_INSTRUCTION', 'WRONG_OPERATION', 'WRONG_TARGET', 'UNRESOLVED_TARGET',
                  'MISSING_TARGET', 'WRONG_BEFORE', 'WRONG_AFTER')
    return dict(main_sha=sha('origin/main'), evaluated_sha=sha('HEAD'), include_drafts=include_drafts,
                official=not (include_drafts or reviewed_preview),
                base_number_source=None if include_drafts else "reviewed_v1_manifest",
                mode='all_drafts_preview' if include_drafts else (
                    'reviewed_preview' if reviewed_preview else 'official'),
                cases=cases, **measure(expected, actual), content_by_operation=summarize(diagnostics),
                error_counts={key: counts[key] for key in categories},
                diagnostics=diagnostics, unmatched_predictions=unmatched)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--include-drafts', action='store_true', help='Diagnostic preview; not an official baseline')
    mode.add_argument('--reviewed-preview', action='store_true',
                      help='Preview validated reviewed cases only, never an official baseline')
    mode.add_argument('--check-readiness', action='store_true', help='Check review/integrity without scoring')
    parser.add_argument('--gold-dir', type=Path, default=HERE)
    parser.add_argument('--report', '--output', dest='output', type=Path)
    args = parser.parse_args()
    try:
        result = readiness(args.gold_dir) if args.check_readiness else evaluate(
            args.gold_dir, args.include_drafts, reviewed_preview=args.reviewed_preview)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, str(exc) + '\n')
    if args.check_readiness:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result['ready'] else 2)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload+'\n', encoding='utf8')
    print(payload)

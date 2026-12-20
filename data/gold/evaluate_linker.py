"""Measure locator matches and diagnose source-aligned content differences."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


def predictions(folder):
    from backend.app.document_processing.parser.legal_structure_parser import parse_docx
    from backend.app.document_processing.document_adapter import adapt_documents
    from backend.app.document_processing.amendment_linker import link_amendments
    docs = [parse_docx(folder/f'{role}.docx', document_id=role) for role in ('v1', 's')]
    items, _ = link_amendments(adapt_documents(docs))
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


def evaluate(gold_dir=HERE, include_drafts=False):
    sha = lambda ref: subprocess.check_output(['git','rev-parse',ref], cwd=ROOT, text=True).strip()
    expected, actual, cases = [], [], []
    diagnostics, unmatched = [], []
    groups = defaultdict(list)
    with (gold_dir/'manifest.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            groups[row['pair_id']].append(row)
    for case, rows in groups.items():
        if not re.fullmatch(r'case_\d+', case):
            raise ValueError(f'Invalid case ID: {case}')
        if not include_drafts and not all(r['review_status']=='REVIEWED' and r['split']!='technical'
                                          for r in rows):
            continue
        folder = gold_dir/case
        gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
        cases.append(case)
        for item in gold['directives']:
            expected.append((case, item['operation'], item['target_locator']))
        found = list(predictions(folder))
        actual.extend((case, p['operation'], p['locator']) for p in found)
        records, extras = diagnose(gold, found)
        diagnostics.extend(dict(case=case, **r) for r in records)
        unmatched.extend(dict(case=case, **r) for r in extras)
    counts = Counter(e for r in diagnostics for e in r['errors'])
    categories = ('MISSED_INSTRUCTION', 'WRONG_OPERATION', 'WRONG_TARGET', 'UNRESOLVED_TARGET',
                  'MISSING_TARGET', 'WRONG_BEFORE', 'WRONG_AFTER')
    return dict(main_sha=sha('origin/main'), evaluated_sha=sha('HEAD'), include_drafts=include_drafts,
                cases=cases, **measure(expected, actual), content_by_operation=summarize(diagnostics),
                error_counts={key: counts[key] for key in categories},
                diagnostics=diagnostics, unmatched_predictions=unmatched)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--include-drafts', action='store_true')
    parser.add_argument('--gold-dir', type=Path, default=HERE)
    parser.add_argument('--report', '--output', dest='output', type=Path)
    args = parser.parse_args()
    result = evaluate(args.gold_dir, args.include_drafts)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload+'\n', encoding='utf8')
    print(payload)

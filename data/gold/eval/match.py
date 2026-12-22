from collections import defaultdict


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

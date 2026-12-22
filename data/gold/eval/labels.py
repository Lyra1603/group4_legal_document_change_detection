"""Independent annotations, adjudication and exact source checks."""
from itertools import combinations
import json

from data.gold.eval.match import normalize, scored_sides, without_notes
from data.gold.eval.metrics import kappa


def read_labels(folder, gold, cfg):
    case = folder.name
    expected = {d['amendment_id']: d for d in gold['directives']}
    raters = {}
    final = None
    for path in sorted((folder/'labels').glob('*.json')):
        if path.stem.startswith('.'):
            continue
        doc = json.loads(path.read_text(encoding='utf-8-sig'))
        who = doc['annotator']
        adjudicated = path.stem == 'adjudicated'
        if (doc['case_id'] != case or doc['taxonomy_version'] != cfg['taxonomy_version']
                or not isinstance(who, str) or not who.strip()
                or (not adjudicated and who != path.stem)):
            raise ValueError(f'{path}: invalid annotation identity or taxonomy')
        labels = {}
        for item in doc['items']:
            aid = item['amendment_id']
            groups = item['groups']
            level = item['significance']
            if (aid not in expected or aid in labels or not isinstance(groups, list)
                    or not groups or len(set(groups)) != len(groups)
                    or not set(groups) <= set(cfg['groups']) or level not in cfg['levels']
                    or type(item['critical']) is not bool
                    or item['critical'] != (level in cfg['annotation_critical_levels'])
                    or not isinstance(item['rationale'], str) or not item['rationale'].strip()):
                raise ValueError(f'{path}: invalid or duplicate label {aid}')
            directive = expected[aid]
            for side in ('before', 'after'):
                quote = item['evidence'][side]
                if side not in scored_sides(directive['operation']):
                    if quote is not None:
                        raise ValueError(f'{path}: {aid} expected null {side}')
                    continue
                text = directive[side + '_text']
                allowed = [text]
                if side == 'after':
                    notes = gold.get('editorial_notes', {}).get(aid, [])
                    allowed.append(without_notes(text, notes))
                    review = gold.get('after_review', {}).get(aid)
                    if review and review['basis'] == 'S':
                        allowed = [directive['instruction']['quote'][review['start']:review['end']]]
                if (not isinstance(quote, str) or not quote.strip()
                        or not any(normalize(quote) in normalize(src) for src in allowed)):
                    raise ValueError(f'{path}: {aid} invalid {side} evidence')
            labels[aid] = item
        if labels.keys() != expected.keys():
            raise ValueError(f'{path}: missing directives')
        if adjudicated:
            final = labels
            judge = who
        else:
            raters[who] = labels
    if final is not None:
        if len(raters) < 2 or judge in raters:
            raise ValueError(f'{case}: two raters and a separate adjudicator required')
        for aid, item in final.items():
            votes = [r[aid] for r in raters.values()] + [item]
            if len({(frozenset(v['groups']), v['significance']) for v in votes}) > 1:
                reason = item.get('adjudication_reason')
                if not isinstance(reason, str) or not reason.strip():
                    raise ValueError(f'{aid}: document the disagreement')
    return raters, final


def agreement(by_case, groups):
    pairs = {}
    for case, raters in by_case.items():
        for left, right in combinations(sorted(raters), 2):
            rows = pairs.setdefault((left, right), [])
            rows.extend((raters[left][k], raters[right][k]) for k in raters[left])
    results = []
    for pair, rows in pairs.items():
        def score(fn):
            return kappa([(fn(a), fn(b)) for a, b in rows])
        results.append(dict(annotators=pair, n=len(rows),
                            critical=score(lambda x: x['critical']),
                            groups=score(lambda x: tuple(sorted(x['groups']))),
                            by_group={g: score(lambda x: g in x['groups']) for g in groups}))
    return results

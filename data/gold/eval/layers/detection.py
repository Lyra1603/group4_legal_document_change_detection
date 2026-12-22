"""Aggregate counts before division so large and small cases have equal item weights."""
from collections import Counter

from data.gold.eval.metrics import METRICS


def scores(rows, legacy_matches):
    counts = Counter(r['group'] for r in rows)
    tp = counts['MATCH']
    expected = tp + counts['MISSED']
    predicted = tp + counts['WRONG']
    total = predicted + counts['HELD']
    strict = sum(r['strict'] for r in rows)
    normalized = sum(r.get('normalized', r['strict']) for r in rows)
    return dict(legacy=METRICS['prf'](legacy_matches, total, expected),
                loose=METRICS['prf'](tp, predicted, expected),
                strict=METRICS['prf'](strict, predicted, expected),
                normalized=METRICS['prf'](normalized, predicted, expected),
                held=counts['HELD'], held_rate=counts['HELD']/total if total else None,
                held_on_gold=sum(r.get('held_kind') == 'ON_GOLD' for r in rows),
                held_no_gold=sum(r.get('held_kind') == 'NO_GOLD' for r in rows),
                wrong=counts['WRONG'], missed=counts['MISSED'])


def aggregate(cases):
    result = {}
    for name in ('legacy', 'loose', 'strict', 'normalized'):
        metrics = METRICS['prf'](*(sum(c[name][key] for c in cases)
                                   for key in ('tp', 'predicted', 'expected')))
        for key in ('precision', 'recall', 'f1'):
            result[f'{name}.{key}'] = metrics[key]
    total = sum(c['legacy']['predicted'] for c in cases)
    result['held_rate'] = sum(c['held'] for c in cases)/total if total else None
    return result

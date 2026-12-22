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
    return dict(legacy=METRICS['prf'](legacy_matches, total, expected),
                loose=METRICS['prf'](tp, predicted, expected),
                strict=METRICS['prf'](strict, predicted, expected),
                held=counts['HELD'], held_rate=counts['HELD']/total if total else None,
                wrong=counts['WRONG'], missed=counts['MISSED'])

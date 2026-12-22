from collections import Counter
from data.gold.eval.match import scored_sides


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


def prf(tp, predicted, expected):
    total = predicted + expected
    return dict(tp=tp, predicted=predicted, expected=expected,
                precision=tp/predicted if predicted else None,
                recall=tp/expected if expected else None,
                f1=2*tp/total if total else None)


METRICS = {'prf': prf}

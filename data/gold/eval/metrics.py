from collections import Counter
from random import Random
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


def bootstrap(by_case, aggregate, *, samples, seed):
    """Resample whole cases and retain the number of defined replicates per metric."""
    if not by_case or samples < 1:
        raise ValueError('Bootstrap requires cases and a positive sample count')
    rng = Random(seed)
    cases = [by_case[key] for key in sorted(by_case)]
    values = {name: [] for name in aggregate(cases)}
    for _ in range(samples):
        for name, value in aggregate(rng.choices(cases, k=len(cases))).items():
            if value is not None:
                values[name].append(value)

    def percentile(data, q):
        if not data:
            return None
        rank = (len(data)-1)*q
        low = int(rank)
        return data[low] + (data[min(low+1, len(data)-1)]-data[low])*(rank-low)

    intervals = {}
    for key, data in values.items():
        data.sort()
        intervals[key] = dict(low=percentile(data, .025), high=percentile(data, .975),
                              defined=len(data))
    return dict(samples=samples, seed=seed, unit='case', intervals=intervals)


def kappa(pairs):
    """Cohen's kappa. Undefined when expected agreement equals one."""
    n = len(pairs)
    a, b = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    chance = sum(a[k]*b[k] for k in a)
    equal = sum(x == y for x, y in pairs)
    return (n*equal-chance)/(n*n-chance) if n*n != chance else None

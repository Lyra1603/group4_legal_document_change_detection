"""Multilabel exact-set accuracy and F1 over supported groups."""
from data.gold.eval.metrics import prf


def semantic(rows, config):
    correct = sum(r['system_groups'] is not None and
                  set(r['gold_groups']) == set(r['system_groups']) for r in rows)
    counts = {}
    for group in config['groups']:
        pairs = [(group in r['gold_groups'], group in (r['system_groups'] or [])) for r in rows]
        counts[group] = prf(sum(a and b for a, b in pairs), sum(b for _, b in pairs),
                            sum(a for a, _ in pairs))
    active = [v['f1'] for v in counts.values() if v['f1'] is not None]
    micro = prf(*(sum(v[k] for v in counts.values()) for k in ('tp', 'predicted', 'expected')))
    return dict(n=len(rows), correct=correct, accuracy=correct/len(rows) if rows else None,
                macro_f1=sum(active)/len(active) if active else None, active_groups=len(active),
                micro_f1=micro['f1'], micro=micro, by_group=counts)

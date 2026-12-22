"""Recall of adjudicated critical amendments, with the alerts it costs.

Recall alone rewards marking everything HIGH. Precision counts every gold-bound
row that the system raised to a critical level, so over-alerting is visible.
"""
from data.gold.eval.metrics import prf


def critical(rows, config):
    levels = config['critical_levels']
    eligible = [r for r in rows if r['gold_critical']]
    hits = sum(r['system_level'] in levels for r in eligible)
    alerts = sum(r['system_level'] in levels for r in rows)
    summary = prf(hits, alerts, len(eligible))
    return dict(n=len(eligible), hits=hits, recall=summary['recall'],
                alerts=alerts, false_alarms=alerts - hits,
                precision=summary['precision'], f1=summary['f1'])

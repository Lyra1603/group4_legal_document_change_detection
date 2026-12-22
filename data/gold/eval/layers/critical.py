"""Recall of adjudicated critical amendments, not proposed severity."""
def critical(rows, config):
    eligible = [r for r in rows if r['gold_critical']]
    hits = sum(r['system_level'] in config['critical_levels'] for r in eligible)
    return dict(n=len(eligible), hits=hits, recall=hits/len(eligible) if eligible else None)

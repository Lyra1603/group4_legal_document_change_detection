"""Join source-bound S reports to the exact predictions evaluated in A."""
import json
from hashlib import sha256

from data.gold.eval.labels import agreement, read_labels
from data.gold.eval.layers.critical import critical
from data.gold.eval.layers.semantic import semantic
from data.gold.eval.metrics import bootstrap


def critical_with_proposals(rows, config):
    """Diagnostic only: C as if every model proposal were confirmed."""
    return critical([dict(r, system_level=r.get('system_proposed_level')) for r in rows], config)


LAYERS = {'B': (semantic, ('accuracy', 'macro_f1', 'micro_f1')),
          'C': (critical, ('recall', 'precision')),
          'C_PROPOSED': (critical_with_proposals, ('recall', 'precision'))}


def report_outputs(path, folder, number, predictions, cfg):
    from backend.app.schemas.s_report_validation import validate_s_report

    report = json.loads(path.read_text(encoding='utf-8-sig'))
    validate_s_report(report)
    targets = [t for t in report['targets'] if t['document_number'] == number and t['report']]
    if len(targets) != 1:
        raise ValueError(f'{path}: no unique completed target for {number}')
    target = targets[0]
    for role in ('s', 'v1'):
        digest = sha256((folder/f'{role}.docx').read_bytes()).hexdigest()
        if target['source_bindings'][role]['content_sha256'] != digest:
            raise ValueError(f'{path}: wrong {role} hash')
    expected = {p['amendment_id']: p for p in predictions}
    outputs = {}
    for result in target['report']['results']:
        item = result['amendment']
        if item['applicability'] == 'OTHER_DOCUMENT':
            continue
        aid = item['amendment_id']
        keys = ('operation', 'target_locator', 'applicability', 'before_text', 'after_text', 'instruction')
        if (aid not in expected or aid in outputs or
                any(item[k] != expected[aid][k] for k in keys)):
            raise ValueError(f'{path}: prediction differs from A at {aid}')
        changes = (result.get('semantic_diff') or {}).get('changes', [])
        groups = {a['field_group'] for change in changes for a in change['aspects'] if a['field_group']}
        scoring = result.get('scoring') or []
        levels = [s['significance'] for s in scoring if s['significance']]
        proposed = levels + [s['proposed_significance'] for s in scoring if s.get('proposed_significance')]
        if not groups <= set(cfg['groups']) or not set(proposed) <= set(cfg['levels']):
            raise ValueError(f'{path}: unexpected prediction taxonomy')
        highest = lambda values: max(values, key=cfg['levels'].index, default=None)
        outputs[aid] = (sorted(groups) or None, highest(levels), highest(proposed))
    if outputs.keys() != expected.keys():
        raise ValueError(f'{path}: prediction set differs from A')
    return outputs


def measure_layers(data, cfg, layers):
    results = {}
    for name in layers:
        fn, keys = LAYERS[name]

        def compute(cases):
            rows = [r for case in cases for r in case]
            return {'conditional': fn([r for r in rows if r['group'] == 'MATCH'], cfg),
                    'end_to_end': fn(rows, cfg)}

        def values(cases):
            return {f'{mode}.{k}': result[k] for mode, result in compute(cases).items() for k in keys}

        results[name] = dict(overall=compute(data.values()),
                             by_case={c: compute([rows]) for c, rows in data.items()},
                             ci95=bootstrap(data, values, **cfg['bootstrap']))
    return results


def assess(report, inputs, cfg, layers, reports):
    # Official C reads significance only; proposals are scored beside it, never in it.
    layers = [*layers, 'C_PROPOSED'] if 'C' in layers else list(layers)
    raters, data = {}, {}
    missing_labels, missing_reports = [], []
    if not cfg['critical_levels'] or not set(cfg['critical_levels']) <= set(cfg['levels']):
        raise ValueError('Invalid critical levels')
    report['taxonomy_version'] = cfg['taxonomy_version']
    report['critical_levels'] = cfg['critical_levels']
    for case, (folder, gold, number, found, items) in inputs.items():
        raters[case], labels = read_labels(folder, gold, cfg)
        path = reports / f'{case}.json' if reports else None
        if labels is None:
            missing_labels.append(case)
        if not path or not path.is_file():
            missing_reports.append(case)
            continue
        outputs = report_outputs(path, folder, number, found, cfg)
        if labels is None:
            continue
        data[case] = []
        for row in items:
            groups, level, proposed = outputs.get(row['prediction'], (None, None, None))
            row.update(system_groups=groups, system_level=level, system_proposed_level=proposed)
            if not row['gold_id']:
                continue
            label = labels[row['gold_id']]
            row.update(gold_groups=sorted(label['groups']), gold_level=label['significance'],
                       gold_critical=label['significance'] in cfg['critical_levels'])
            data[case].append(row)
    report['agreement'] = agreement(raters, cfg['groups'])
    report['annotation_status'] = dict(missing_labels=missing_labels, missing_reports=missing_reports,
                                       complete_cases=len(data), total_cases=len(inputs))
    incomplete = missing_labels or missing_reports
    if not data or incomplete and report.get('mode') == 'official':
        report.update({k: {'status': 'NOT_READY'} for k in layers})
        return
    report.update(measure_layers(data, cfg, layers))
    if incomplete:
        # One case the app refuses must not hide the others, but a subset is
        # never presented as the score of the whole set.
        for name in layers:
            report[name].update(status='PARTIAL', cases=list(data))

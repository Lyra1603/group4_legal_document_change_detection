import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from data.gold.eval.assessment import assess
from data.gold.eval.loader import load_groups, readiness, predictions, MIN_REVIEWED_CASES
from data.gold.eval.match import diagnose, classify
from data.gold.eval.layers.detection import aggregate, scores
from data.gold.eval.report import write_tables
from data.gold.eval.metrics import bootstrap, measure, summarize


def _commit_sha(ref, *, optional=False):
    """A PR-only checkout may lack origin/main. Never substitute HEAD for it."""
    result = subprocess.run(
        ['git', 'rev-parse', '--verify', '--quiet', ref + '^{commit}'],
        cwd=ROOT, stdout=subprocess.PIPE, text=True,
    )
    if optional and result.returncode == 1:
        return None
    result.check_returncode()
    return result.stdout.strip()


def evaluate(gold_dir=HERE, include_drafts=False, *, reviewed_preview=False, predict=predictions, check=readiness, split=None, detailed=False, layers=(), reports=None, manifest_numbers=False):
    if include_drafts and reviewed_preview:
        raise ValueError("Choose one preview mode")
    gold_dir = Path(gold_dir)
    expected, actual, cases = [], [], []
    diagnostics, unmatched = [], []
    groups = load_groups(gold_dir)
    gate = check(gold_dir, groups) if not include_drafts else None
    if reviewed_preview and (gate['invalid_cases'] or not gate['reviewed_case_ids']):
        raise ValueError("Reviewed preview needs valid reviewed cases and no invalid cases")
    if gate is not None and not reviewed_preview and not gate['ready']:
        raise ValueError(f"Official baseline blocked: {gate['reviewed_cases']}/{MIN_REVIEWED_CASES} "
                         "valid reviewed cases. Run --check-readiness for details or --include-drafts for preview.")
    eligible = groups.keys() if include_drafts else gate['reviewed_case_ids']
    if detailed or split:
        config = json.loads((gold_dir/'eval_config.json').read_bytes())
    if split:
        splits = config['splits']
        for ids in (splits['dev'], splits['test']):
            if not isinstance(ids, list) or len(ids) != len(set(ids)):
                raise ValueError('Invalid or duplicate case IDs in split')
        if set(splits['dev']) & set(splits['test']):
            raise ValueError('Overlapping dev/test cases')
        if not splits[split] or set(splits[split]) - set(eligible):
            raise ValueError(f'Empty or ineligible split {split}')
        eligible = [case for case in eligible if case in splits[split]]
    inputs = {}
    if layers and (not detailed or include_drafts):
        raise ValueError('B/C require reviewed cases and detailed scoring')
    rows, per_case = [], {}
    for case in eligible:
        folder = gold_dir/case
        gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
        cases.append(case)
        for item in gold['directives']:
            expected.append((case, item['operation'], item['target_locator']))
        # Mirror the demo after V1 confirmation. Never use the expected target
        # or the operation to filter predictions, including unresolved ones.
        number = None
        if not include_drafts or manifest_numbers:
            number = next(r['document_number'] for r in groups[case] if r['document_id'] == 'v1')
            if not number.strip():
                raise ValueError(f'Missing V1 number for {case}')
        found = list(predict(folder, verified_base_number=number))
        actual.extend((case, p['operation'], p['locator']) for p in found)
        records, extras = diagnose(gold, found)
        if detailed:
            items = classify(case, gold, found, records)
            rows.extend(items)
            if layers:
                inputs[case] = folder, gold, number, found, items
            matches = Counter(k for k in expected if k[0] == case) & Counter(k for k in actual if k[0] == case)
            per_case[case] = scores(items, sum(matches.values()))
        diagnostics.extend(dict(case=case, **r) for r in records)
        unmatched.extend(dict(case=case, **r) for r in extras)
    counts = Counter(e for r in diagnostics for e in r['errors'])
    categories = ('MISSED_INSTRUCTION', 'WRONG_OPERATION', 'WRONG_TARGET', 'UNRESOLVED_TARGET',
                  'MISSING_TARGET', 'WRONG_BEFORE', 'WRONG_AFTER')
    report = dict(main_sha=_commit_sha('refs/remotes/origin/main', optional=True),
                evaluated_sha=_commit_sha('HEAD'), include_drafts=include_drafts,
                official=not (include_drafts or reviewed_preview),
                base_number_source=("draft_v1_manifest" if manifest_numbers else None) if include_drafts else "reviewed_v1_manifest",
                mode='all_drafts_preview' if include_drafts else (
                    'reviewed_preview' if reviewed_preview else 'official'),
                cases=cases, **measure(expected, actual), content_by_operation=summarize(diagnostics),
                error_counts={key: counts[key] for key in categories},
                diagnostics=diagnostics, unmatched_predictions=unmatched)
    if detailed:
        total = sum(v['matches'] for v in report['by_operation'].values())
        report['A'] = dict(mode=report['mode'], split=split, overall=scores(rows, total),
                           by_case=per_case, items=rows,
                           ci95=bootstrap(per_case, aggregate, **config['bootstrap']))
    if layers:
        assess(report, inputs, config, layers, reports)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--include-drafts', action='store_true', help='Diagnostic preview; not an official baseline')
    mode.add_argument('--reviewed-preview', action='store_true',
                      help='Preview validated reviewed cases only, never an official baseline')
    mode.add_argument('--check-readiness', action='store_true', help='Check review/integrity without scoring')
    parser.add_argument('--gold-dir', type=Path, default=HERE)
    parser.add_argument('--report', '--output', dest='output', type=Path)
    parser.add_argument('--layers', default='A', help='A or A,B,C (A always runs)')
    parser.add_argument('--reports-dir', type=Path, help='Exported S reports named case_XXX.json')
    parser.add_argument('--split', choices=['dev', 'test'])
    parser.add_argument('--compare', type=Path)
    parser.add_argument('--manifest-numbers', action='store_true',
                        help='With --include-drafts: give the linker the V1 number of the manifest, as the app does with the catalogue')
    parser.add_argument('--legacy', action='store_true')
    args = parser.parse_args(argv)
    selected = [name.strip().upper() for name in args.layers.split(',')]
    if not set(selected) <= {'A', 'B', 'C'} or len(set(selected)) != len(selected):
        parser.error('Select distinct layers A,B,C')
    try:
        result = readiness(args.gold_dir) if args.check_readiness else evaluate(
            args.gold_dir, args.include_drafts, reviewed_preview=args.reviewed_preview,
            detailed=not args.legacy, split=args.split,
            layers=[k for k in selected if k != 'A'], reports=args.reports_dir,
            manifest_numbers=args.manifest_numbers)
        if 'A' in result:
            folder = args.output.parent if args.output else ROOT/'runtime/eval'
            folder.mkdir(parents=True, exist_ok=True)
            write_tables(folder, result['A'], args.compare, result)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(2, str(exc) + '\n')
    if args.check_readiness:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result['ready'] else 2)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload+'\n', encoding='utf8')
    print(payload)


if __name__ == '__main__':
    main()

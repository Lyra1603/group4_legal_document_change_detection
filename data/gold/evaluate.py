import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from data.gold.eval.loader import load_groups, readiness, predictions, MIN_REVIEWED_CASES
from data.gold.eval.match import diagnose
from data.gold.eval.metrics import measure, summarize


def evaluate(gold_dir=HERE, include_drafts=False, *, reviewed_preview=False, predict=predictions, check=readiness):
    if include_drafts and reviewed_preview:
        raise ValueError("Choose one preview mode")
    gold_dir = Path(gold_dir)
    sha = lambda ref: subprocess.check_output(['git','rev-parse',ref], cwd=ROOT, text=True).strip()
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
    for case in eligible:
        folder = gold_dir/case
        gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
        cases.append(case)
        for item in gold['directives']:
            expected.append((case, item['operation'], item['target_locator']))
        # Mirror the demo after V1 confirmation. Never use the expected target
        # or the operation to filter predictions, including unresolved ones.
        number = None
        if not include_drafts:
            number = next(r['document_number'] for r in groups[case] if r['document_id'] == 'v1')
            if not number.strip():
                raise ValueError(f'Missing reviewed V1 number for {case}')
        found = list(predict(folder, verified_base_number=number))
        actual.extend((case, p['operation'], p['locator']) for p in found)
        records, extras = diagnose(gold, found)
        diagnostics.extend(dict(case=case, **r) for r in records)
        unmatched.extend(dict(case=case, **r) for r in extras)
    counts = Counter(e for r in diagnostics for e in r['errors'])
    categories = ('MISSED_INSTRUCTION', 'WRONG_OPERATION', 'WRONG_TARGET', 'UNRESOLVED_TARGET',
                  'MISSING_TARGET', 'WRONG_BEFORE', 'WRONG_AFTER')
    return dict(main_sha=sha('origin/main'), evaluated_sha=sha('HEAD'), include_drafts=include_drafts,
                official=not (include_drafts or reviewed_preview),
                base_number_source=None if include_drafts else "reviewed_v1_manifest",
                mode='all_drafts_preview' if include_drafts else (
                    'reviewed_preview' if reviewed_preview else 'official'),
                cases=cases, **measure(expected, actual), content_by_operation=summarize(diagnostics),
                error_counts={key: counts[key] for key in categories},
                diagnostics=diagnostics, unmatched_predictions=unmatched)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--include-drafts', action='store_true', help='Diagnostic preview; not an official baseline')
    mode.add_argument('--reviewed-preview', action='store_true',
                      help='Preview validated reviewed cases only, never an official baseline')
    mode.add_argument('--check-readiness', action='store_true', help='Check review/integrity without scoring')
    parser.add_argument('--gold-dir', type=Path, default=HERE)
    parser.add_argument('--report', '--output', dest='output', type=Path)
    parser.add_argument('--layers', choices=['A'], default='A')
    args = parser.parse_args(argv)
    try:
        result = readiness(args.gold_dir) if args.check_readiness else evaluate(
            args.gold_dir, args.include_drafts, reviewed_preview=args.reviewed_preview)
    except (ValueError, KeyError, OSError) as exc:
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

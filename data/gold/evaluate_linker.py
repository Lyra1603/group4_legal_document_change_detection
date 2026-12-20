"""Score unmodified Amendment Linker by operation and exact legal locator."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


def predictions(folder):
    from backend.app.document_processing.parser.legal_structure_parser import parse_docx
    from backend.app.document_processing.document_adapter import adapt_documents
    from backend.app.document_processing.amendment_linker import link_amendments
    docs = [parse_docx(folder/f'{role}.docx', document_id=role) for role in ('v1', 's')]
    items, _ = link_amendments(adapt_documents(docs))
    for item in items:
        if item['applicability'] == 'OTHER_DOCUMENT':
            continue
        locator = item['target_locator'].split(' (')[0].split(' ·')[0]
        yield item['operation'], locator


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


def evaluate(gold_dir=HERE, include_drafts=False):
    sha = lambda ref: subprocess.check_output(['git','rev-parse',ref], cwd=ROOT, text=True).strip()
    expected, actual, cases = [], [], []
    groups = defaultdict(list)
    with (gold_dir/'manifest.csv').open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            groups[row['pair_id']].append(row)
    for case, rows in groups.items():
        if not re.fullmatch(r'case_\d+', case):
            raise ValueError(f'Invalid case ID: {case}')
        if not include_drafts and not all(r['review_status']=='REVIEWED' for r in rows):
            continue
        folder = gold_dir/case
        gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
        cases.append(case)
        for item in gold['directives']:
            expected.append((case, item['operation'], item['target_locator']))
        actual.extend((case, *p) for p in predictions(folder))
    return dict(main_sha=sha('origin/main'), evaluated_sha=sha('HEAD'), include_drafts=include_drafts,
                cases=cases, **measure(expected, actual))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--include-drafts', action='store_true')
    parser.add_argument('--gold-dir', type=Path, default=HERE)
    parser.add_argument('--report', '--output', dest='output', type=Path)
    args = parser.parse_args()
    result = evaluate(args.gold_dir, args.include_drafts)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload+'\n', encoding='utf8')
    print(payload)

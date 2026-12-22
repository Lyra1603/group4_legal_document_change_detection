"""Create unfilled annotation sheets outside the gold tree."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from data.gold.eval.loader import readiness


def prepare(annotator, output, split='dev'):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', annotator):
        raise ValueError('Invalid annotator ID')
    config = json.loads((HERE/'eval_config.json').read_bytes())
    cases = config['splits'][split]
    gate = readiness()
    if not cases or gate['invalid_cases'] or not set(cases) <= set(gate['reviewed_case_ids']):
        raise ValueError('Empty or unverified split')
    folder = output/annotator
    folder.mkdir(exist_ok=True, parents=True)
    if any((folder/f'{c}.json').exists() for c in cases):
        raise ValueError('Output exists. Choose another folder to preserve prior work.')
    count = 0
    for case in cases:
        gold = json.loads((HERE/case/'gold.json').read_bytes())
        items = [dict(amendment_id=d['amendment_id'], groups=[], significance=None,
                      critical=None, rationale='', evidence=dict(before=None, after=None))
                 for d in gold['directives']]
        doc = dict(case_id=case, annotator=annotator, taxonomy_version=config['taxonomy_version'],
                   items=items)
        with (folder/f'{case}.json').open('x', encoding='utf8') as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        count += len(items)
    print(f'{folder}: {len(cases)} cases, {count} items')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('annotator')
    parser.add_argument('--split', choices=['dev', 'test'], default='dev')
    parser.add_argument('--output', type=Path, default=HERE.parents[1]/'runtime/eval/sheets')
    args = parser.parse_args()
    prepare(args.annotator, args.output, args.split)

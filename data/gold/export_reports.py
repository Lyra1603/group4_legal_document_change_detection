"""Export the S-level report of each reviewed gold case for layers B and C.

The report comes from the same API flow as the demo: upload S, find the target
whose number is the reviewed V1 number, compare it with the case's own V1, then
read the whole S report. Nothing here scores. ``evaluate.py --layers A,B,C``
later checks each file against the case's S/V1 hashes and the exact
predictions of layer A, and refuses any mismatch.

Semantic groups and significance come from whatever model the app is
configured with (``POCS_PROVIDER_ENV_FILE`` or the environment). Run it with
the model you want to report on, and the same linker commit as the evaluator.

    python data/gold/export_reports.py --out runtime/eval/reports
    python data/gold/evaluate.py --reviewed-preview --layers A,B,C \
        --reports-dir runtime/eval/reports --report runtime/eval/abc/dev.json
"""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from data.gold.eval.loader import load_groups, readiness  # noqa: E402


class ExportError(RuntimeError):
    pass


def _number(rows):
    number = next((r['document_number'] for r in rows if r['document_id'] == 'v1'), '').strip()
    if not number:
        raise ExportError('missing reviewed V1 number')
    return number


def _post(client, url, files):
    response = client.post(url, files=files)
    if response.status_code != 200:
        raise ExportError(f'{url}: HTTP {response.status_code} {response.text[:300]}')
    return response.json()


def export_case(client, folder, number):
    """Return the S report and its target number, or raise ExportError saying why not."""
    from backend.app.document_processing.document_number import normalize_document_number

    s_bytes = (folder/'s.docx').read_bytes()
    v1_bytes = (folder/'v1.docx').read_bytes()
    started = _post(client, '/api/demo/analyses', {'doc_s': ('s.docx', s_bytes)})
    wanted = normalize_document_number(number)
    targets = [t for t in started['targets'] if normalize_document_number(t['document_number']) == wanted]
    if len(targets) != 1:
        found = ', '.join(t['document_number'] for t in started['targets']) or 'none'
        raise ExportError(f'S does not name {number} as exactly one target (found: {found})')
    target = targets[0]['document_number']
    report = _post(client, f"/api/demo/analyses/{started['analysis_id']}/targets/{target}",
                   {'doc_v1': ('v1.docx', v1_bytes), 'doc_s': ('s.docx', s_bytes)})
    row = next(t for t in report['targets'] if t['document_number'] == target)
    if not row['report']:
        error = row.get('error') or {}
        raise ExportError(f"comparison did not complete: {error.get('code')} {error.get('message')}")
    return report, target


def summarize(report, number):
    """Count what layers B and C will be able to read, per exported case."""
    row = next(t for t in report['targets'] if t['document_number'] == number)
    results = [r for r in row['report']['results'] if r['amendment']['applicability'] != 'OTHER_DOCUMENT']
    grouped = sum(any(a.get('field_group') for c in (r.get('semantic_diff') or {}).get('changes', [])
                      for a in c.get('aspects', [])) for r in results)
    scored = sum(any(s.get('significance') for s in r.get('scoring') or []) for r in results)
    return dict(results=len(results), with_semantic_group=grouped, with_significance=scored)


def export(gold_dir, out, client, cases=None, split=None):
    gold_dir, out = Path(gold_dir), Path(out)
    groups = load_groups(gold_dir)
    gate = readiness(gold_dir, groups)
    eligible = gate['reviewed_case_ids']
    if split:
        config = json.loads((gold_dir/'eval_config.json').read_bytes())
        eligible = [c for c in eligible if c in config['splits'][split]]
    if cases:
        unknown = set(cases) - set(eligible)
        if unknown:
            raise ExportError(f'not reviewed or not in split: {", ".join(sorted(unknown))}')
        eligible = [c for c in eligible if c in cases]
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for case in eligible:
        number = _number(groups[case])
        try:
            report, target = export_case(client, gold_dir/case, number)
        except ExportError as exc:
            summary[case] = dict(status='FAILED', reason=str(exc))
            if (out/f'{case}.json').is_file():
                summary[case]['previous_report_kept'] = True
            continue
        (out/f'{case}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        summary[case] = dict(status='EXPORTED', **summarize(report, target))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--gold-dir', type=Path, default=HERE)
    parser.add_argument('--out', type=Path, default=ROOT/'runtime/eval/reports')
    parser.add_argument('--case', action='append', dest='cases', help='Repeat to export only these cases')
    parser.add_argument('--split', choices=['dev', 'test'])
    args = parser.parse_args(argv)
    from fastapi.testclient import TestClient
    from backend.shared_demo import create_app

    with TestClient(create_app()) as client:
        try:
            summary = export(args.gold_dir, args.out, client, args.cases, args.split)
        except ExportError as exc:
            parser.exit(2, str(exc) + '\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    exported = [v for v in summary.values() if v['status'] == 'EXPORTED']
    if exported and not any(v['with_semantic_group'] or v['with_significance'] for v in exported):
        print('warning: no result has a semantic group or significance; layers B and C will score '
              'nothing. Run with POCS_SEMANTIC_MODE=live and a configured model.', file=sys.stderr)
    failed = [c for c, v in summary.items() if v['status'] != 'EXPORTED']
    raise SystemExit(1 if failed or not summary else 0)


if __name__ == '__main__':
    main()

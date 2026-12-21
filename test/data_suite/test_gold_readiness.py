import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from data.gold import evaluate_linker as gate


class GoldReadinessTests(TestCase):
    def test_incomplete_pack_cannot_emit_official_baseline(self):
        with TemporaryDirectory() as folder:
            fixture = Path(folder)
            target = fixture/'must-not-exist.json'
            (fixture/'manifest.csv').write_text(
                'pair_id,split,review_status\ncase_001,technical,UNREVIEWED\n', encoding='utf-8')
            entrypoint = [sys.executable, '-B', '-X', 'utf8',
                          str(gate.HERE/'evaluate_linker.py'), '--gold-dir', folder]
            result = subprocess.run([*entrypoint, '--check-readiness'],
                                    encoding='utf-8', capture_output=True)
            baseline = subprocess.run([*entrypoint, '--report', str(target)], capture_output=True)
            readiness = json.loads(result.stdout)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(baseline.returncode, 2)
            self.assertEqual(readiness['technical_cases'], 1)
            self.assertEqual(readiness['reviewed_cases'], 0)
            self.assertFalse(readiness['ready'])
            self.assertIn(b'Official baseline blocked', baseline.stderr)
            self.assertFalse(target.exists())

    def test_distinct_reviewed_count_is_required(self):
        groups = {f'case_{i:03}': [{'split': 'test', 'review_status': 'REVIEWED'}]
                  for i in range(gate.MIN_REVIEWED_CASES)}
        groups['case_900'] = [{'split': 'technical', 'review_status': 'REVIEWED'}]
        groups['case_901'] = [{'split': 'test', 'review_status': 'UNREVIEWED'}]
        def verified(case, *_):
            return ((case, 's', 'vbhn'), (case, 'digest_s', 'digest_vbhn'))
        with patch.object(gate, 'verify_reviewed_case', side_effect=verified):
            result = gate.readiness(groups=groups)
            self.assertTrue(result['ready'])
            self.assertEqual(result['reviewed_cases'], gate.MIN_REVIEWED_CASES)
            self.assertEqual(result['technical_cases'], 1)
            self.assertEqual(result['unreviewed_nontechnical_cases'], 1)
            del groups['case_000']
            self.assertFalse(gate.readiness(groups=groups)['ready'])
        with patch.object(gate, 'verify_reviewed_case', return_value=verified('same')):
            result = gate.readiness(groups=groups)
            self.assertEqual(result['reviewed_cases'], 1)
            self.assertEqual(len(result['invalid_cases']), gate.MIN_REVIEWED_CASES - 2)

    def test_reviewed_fixture_requires_two_people_hashes_and_resolved_labels(self):
        # Hypothetical fixture only: never write a review to the actual pack.
        example = 'case_001'
        with TemporaryDirectory() as folder:
            gold_dir = Path(folder)
            case = gold_dir/example
            shutil.copytree(gate.HERE/example, case)
            with (gate.HERE/'manifest.csv').open(encoding='utf-8-sig', newline='') as stream:
                source_rows = [r for r in csv.DictReader(stream) if r['pair_id'] == example]
            rows = [{**r, 'annotator': 'Fixture annotator', 'reviewer': 'Fixture reviewer',
                     'split': 'test', 'review_status': 'REVIEWED'} for r in source_rows]
            gold_path = case/'gold.json'
            content = json.loads(gold_path.read_bytes())
            for directive in content['directives']:
                directive.update(needs_review=False, review_reason='')
            label_record = next(r for r in rows if r['document_id'] == 'gold')
            def apply_fixture():
                gold_path.write_bytes(json.dumps(content, ensure_ascii=False).encode('utf-8'))
                label_record['sha256'] = sha256(gold_path.read_bytes()).hexdigest()
            apply_fixture()
            groups = {example: rows}
            result = gate.readiness(gold_dir, groups)
            self.assertEqual(result['invalid_cases'], {})
            self.assertEqual(result['reviewed_cases'], 1)

            content['after_review'][content['directives'][0]['amendment_id']] = {'basis': 'CONFLICT'}
            apply_fixture()
            self.assertIn('unresolved', gate.readiness(gold_dir, groups)['invalid_cases'][example])

            del content['after_review'][content['directives'][0]['amendment_id']]
            content['directives'][0]['instruction']['quote'] = 'Text not in the source DOCX'
            apply_fixture()
            self.assertIn('Evidence quote', gate.readiness(gold_dir, groups)['invalid_cases'][example])

            label_record['sha256'] = '0' * 64
            self.assertIn('SHA-256 mismatch', gate.readiness(gold_dir, groups)['invalid_cases'][example])
            for row in rows:
                row['reviewer'] = ' FIXTURE ANNOTATOR '
            self.assertIn('independent reviewer', gate.readiness(gold_dir, groups)['invalid_cases'][example])

    def test_reviewed_preview_is_separate_from_official_baseline(self):
        with patch.object(gate, 'predictions', return_value=[]) as predict, patch.object(
                gate.subprocess, 'check_output', return_value='test'):
            report = gate.evaluate(reviewed_preview=True)
        self.assertEqual(set(report['cases']), set(gate.readiness()['reviewed_case_ids']))
        groups = gate.load_groups(gate.HERE)
        for case in report['cases']:
            number = next(r['document_number'] for r in groups[case] if r['document_id'] == 'v1')
            predict.assert_any_call(gate.HERE/case, verified_base_number=number)
        self.assertFalse(report['official'])
        self.assertEqual(report['mode'], 'reviewed_preview')
        with self.assertRaises(ValueError):
            gate.evaluate(include_drafts=True, reviewed_preview=True)

    def test_reviewed_preview_rejects_missing_or_invalid_cases(self):
        for ids, errors in [([], {}), (['case_006'], {'case_007': 'bad hash'})]:
            with patch.object(gate, 'readiness', return_value={
                    'reviewed_case_ids': ids, 'invalid_cases': errors}):
                with self.assertRaisesRegex(ValueError, 'valid reviewed cases'):
                    gate.evaluate(reviewed_preview=True)

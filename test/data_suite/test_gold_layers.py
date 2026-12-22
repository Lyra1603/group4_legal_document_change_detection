"""Synthetic cases with known answers. No live LLM or real annotations."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from data.gold.eval.assessment import assess, measure_layers, report_outputs
from data.gold.eval.labels import agreement, read_labels
from data.gold.eval.loader import HERE
from data.gold.eval.metrics import kappa
from data.gold.eval.report import add_layers

TIME = 'TIME_QUANTITY'
RULE = 'RIGHTS_DUTIES_ACTIONS'


def example():
    # Four gold items. Three MATCH, one MISSED. Two critical on MATCH, one missed.
    return [
        dict(group='MATCH', gold_groups=[TIME, RULE], system_groups=[RULE, TIME],
             gold_critical=True, system_level='HIGH'),
        dict(group='MATCH', gold_groups=[TIME], system_groups=[RULE],
             gold_critical=True, system_level=None),
        dict(group='MATCH', gold_groups=[RULE], system_groups=[RULE],
             gold_critical=False, system_level='LOW'),
        dict(group='MISSED', gold_groups=[TIME], system_groups=None,
             gold_critical=True, system_level=None),
    ]


def config():
    cfg = json.loads((HERE/'eval_config.json').read_bytes())
    cfg['bootstrap']['samples'] = 40
    return cfg


class MetricsTests(unittest.TestCase):
    def test_over_alerting_keeps_recall_but_loses_precision(self):
        rows = [dict(r, system_level='HIGH') for r in example()[:3]]
        c = measure_layers({'a': rows}, config(), ['C'])['C']['overall']['conditional']
        self.assertEqual(c['recall'], 1)
        self.assertAlmostEqual(c['precision'], 2/3)
        self.assertEqual(c['false_alarms'], 1)

    def test_expected_values(self):
        rows = example()
        result = measure_layers({'a': rows[:2], 'b': rows[2:]}, config(), ['B', 'C'])
        b = result['B']['overall']
        self.assertAlmostEqual(b['conditional']['accuracy'], 2/3)
        self.assertAlmostEqual(b['conditional']['micro_f1'], 6/8)
        self.assertAlmostEqual(b['conditional']['macro_f1'], (2/3 + 4/5)/2)
        self.assertEqual(b['end_to_end']['accuracy'], .5)
        self.assertAlmostEqual(b['end_to_end']['micro_f1'], 6/9)
        self.assertAlmostEqual(b['end_to_end']['macro_f1'], (.5 + .8)/2)
        self.assertEqual(b['end_to_end']['active_groups'], 2)
        c = result['C']['overall']
        self.assertEqual(c['conditional']['recall'], .5)
        self.assertAlmostEqual(c['end_to_end']['recall'], 1/3)
        self.assertEqual(result['C']['by_case']['b']['conditional']['recall'], None)
        self.assertIn('conditional.recall', result['C']['ci95']['intervals'])
        self.assertIn('conditional.precision', result['C']['ci95']['intervals'])
        self.assertEqual((c['end_to_end']['alerts'], c['end_to_end']['false_alarms']), (1, 0))
        self.assertEqual(c['end_to_end']['precision'], 1)
        lines = []
        add_layers(lines, dict(result, agreement=[], annotation_status=dict(
            complete_cases=2, total_cases=2, missing_labels=[], missing_reports=[])))
        self.assertIn('33.33%', ' '.join(lines))

    def test_kappa(self):
        self.assertEqual(kappa([(1, 1), (0, 0)]), 1)
        self.assertEqual(kappa([(1, 0), (0, 1)]), -1)
        self.assertIsNone(kappa([(1, 1)]))
        self.assertIsNone(kappa([]))

    def test_no_output_is_not_an_exact_match(self):
        rows = [dict(example()[0], system_groups=None, system_level=None)]
        r = measure_layers({'a': rows}, config(), ['B', 'C'])
        self.assertEqual(r['B']['overall']['conditional']['accuracy'], 0)
        self.assertEqual(r['C']['overall']['conditional']['recall'], 0)


class AnnotationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.folder = self.base/'case_901'
        self.labels = self.folder/'labels'
        self.labels.mkdir(parents=True)
        self.gold = dict(directives=[dict(amendment_id='case_901:1', operation='AMEND',
                                         before_text='30 days', after_text='15 days')])
        self.cfg = config()
        self.label('a1')
        self.label('a2', groups=[RULE])
        self.label('adjudicated', adjudication_reason='Deadline changed')

    def label(self, name, **kw):
        item = dict(amendment_id='case_901:1', groups=[TIME], significance='HIGH',
                    critical=True, rationale='Shorter deadline',
                    evidence=dict(before='30 days', after='15 days'))
        item.update(kw)
        doc = dict(case_id=self.folder.name, annotator='a3' if name == 'adjudicated' else name,
                   taxonomy_version='groups-v1', items=[item])
        (self.labels/f'{name}.json').write_text(json.dumps(doc))

    def test_all_pairs(self):
        self.label('a4')
        raters, final = read_labels(self.folder, self.gold, self.cfg)
        self.assertEqual(len(agreement({'a': raters}, self.cfg['groups'])), 3)
        self.assertTrue(final['case_901:1']['critical'])

    def test_invalid_labels(self):
        for kw in [{}, {'groups': ['OTHER']}, {'critical': False}, {'groups': [TIME, TIME]},
                   {'evidence': dict(before='invented', after='15 days')},
                   {'amendment_id': 'missing'}]:
            self.label('adjudicated', **kw)
            with self.assertRaises(ValueError):
                read_labels(self.folder, self.gold, self.cfg)

    def test_missing_reports(self):
        result = {}
        inputs = {self.folder.name: (self.folder, self.gold, 'V', [], [])}
        assess(result, inputs, self.cfg, ['B', 'C'], self.base)
        self.assertEqual(result['B']['status'], 'NOT_READY')
        self.assertEqual(result['C']['status'], 'NOT_READY')
        self.assertEqual(result['C_PROPOSED']['status'], 'NOT_READY')

    @patch('backend.app.schemas.s_report_validation.validate_s_report')
    def test_target_join_and_proposal_exclusion(self, validate):
        # Only envelope validation is stubbed for this minimal synthetic report.
        for role in ['v1', 's']:
            (self.folder/f'{role}.docx').write_bytes(role.encode())
        bindings = {role: dict(content_sha256=sha256(role.encode()).hexdigest()) for role in ['v1', 's']}
        pred = dict(amendment_id='s:1', applicability='APPLIES', operation='AMEND',
                    target_locator='a', before_text='30 days', after_text='15 days', instruction={})
        row = dict(amendment=pred, semantic_diff=dict(changes=[dict(aspects=[
            dict(field_group=TIME), dict(field_group=TIME)])]),
            scoring=[dict(significance=None, proposed_significance='CRITICAL')])
        target = dict(document_number='V', report=dict(results=[row]), source_bindings=bindings)
        report = dict(targets=[dict(document_number='other', report=None), target])
        path = self.base/'case_901.json'
        path.write_text(json.dumps(report))
        items = [dict(group='MATCH', gold_id='case_901:1', prediction='s:1')]
        inputs = {'case_901': (self.folder, self.gold, 'V', [pred], items)}
        result = {}
        assess(result, inputs, self.cfg, ['B', 'C'], self.base)
        validate.assert_called_once()
        self.assertEqual(result['B']['overall']['conditional']['accuracy'], 1)
        self.assertEqual(result['C']['overall']['conditional']['recall'], 0)
        self.assertEqual(result['C_PROPOSED']['overall']['conditional']['recall'], 1)
        self.assertEqual(items[0]['system_proposed_level'], 'CRITICAL')
        self.assertNotIn('status', result['B'])
        # A second case without a report is named, not silently dropped.
        both = dict(inputs, case_902=(self.folder, self.gold, 'V', [], []))
        partial = {}
        assess(partial, both, self.cfg, ['B', 'C'], self.base)
        self.assertEqual((partial['B']['status'], partial['B']['cases']), ('PARTIAL', ['case_901']))
        self.assertEqual(partial['annotation_status']['missing_reports'], ['case_902'])
        lines = []
        add_layers(lines, partial)
        self.assertIn('Tạm tính trên 1/2 ca', ' '.join(lines))
        official = dict(mode='official')
        assess(official, both, self.cfg, ['B', 'C'], self.base)
        self.assertEqual(official['B'], {'status': 'NOT_READY'})
        strict_cfg = dict(self.cfg, critical_levels=['CRITICAL'])
        assess(result, inputs, strict_cfg, ['C'], self.base)
        self.assertIsNone(result['C']['overall']['conditional']['recall'])
        with self.assertRaises(ValueError):
            report_outputs(path, self.folder, 'V', [dict(pred, after_text='old')], self.cfg)
        (self.folder/'v1.docx').write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            report_outputs(path, self.folder, 'V', [pred], self.cfg)

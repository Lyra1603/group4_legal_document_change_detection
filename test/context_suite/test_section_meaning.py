from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.app.demo_runner import run_demo_analysis
from backend.app.context.semantic_bridge import run_semantic_stage
from backend.app.pipeline import DocumentInput, run_comparison
from backend.app.context.related_provisions import meaning_change
from backend.shared_demo import ROOT


class MeaningEvidenceTests(unittest.TestCase):
    def test_runner_prioritizes_candidate_articles_without_reordering_the_report(self):
        folder = ROOT / 'data/raw/case_10'
        base, amendment = folder / '05_2011_TT-BTP.docx', folder / '08_2014_TT-BTP.docx'
        documents = [DocumentInput('v1', 'BASE', base.name, base),
                     DocumentInput('s', 'AMENDMENT', amendment.name, amendment)]

        def run(priority):
            with patch('backend.app.demo_runner.run_semantic_stage', wraps=run_semantic_stage) as semantic:
                report = run_comparison(documents, 'scheduling-test', analysis_runner=lambda parsed, cid, deadline:
                    run_demo_analysis(parsed, cid, deadline, verified_base_number='05/2011/TT-BTP',
                                      priority_articles=priority))
            return report['results'], [args.args[0]['target_locator'] for args in semantic.call_args_list]

        default_rows, default_order = run(())
        priority_rows, priority_order = run({'23'})
        self.assertEqual(default_order[0], 'Điều 2 / khoản 2')
        self.assertEqual(priority_order[0], 'Điều 23 / khoản 2')
        self.assertEqual(default_rows, priority_rows)

    def test_requires_quoted_and_bound_text_from_both_documents(self):
        sources = [
            dict(document_id='v1', source_refs=['block:10'], quote='trong 30 ngày'),
            dict(document_id='s', source_refs=['block:4'], quote='trong 15 ngày'),
        ]
        result = {
            'amendment': dict(after_basis='QUOTED', before_text='Nộp trong 30 ngày.',
                              after_text='Nộp trong 15 ngày.', evidence=sources),
            'text_diff': {'changes': [dict(old_start=10, old_end=12, new_start=10, new_end=12)]},
            'semantic_diff': {'changes': [
                dict(change_id='c1', is_meaningful_change=True,
                     aspects=[dict(field_group='TIME_QUANTITY', evidence=deepcopy(sources))]),
            ]},
        }
        self.assertEqual(meaning_change(result), {'change_ids': ['c1'], 'field_groups': ['TIME_QUANTITY']})
        for mutation in ('source_ref', 'derived', 'missing_side', 'outside_diff'):
            with self.subTest(mutation=mutation):
                candidate = deepcopy(result)
                evidence = candidate['semantic_diff']['changes'][0]['aspects'][0]['evidence']
                if mutation == 'source_ref':
                    evidence[1]['source_refs'] = ['block:999']
                elif mutation == 'derived':
                    candidate['amendment']['after_basis'] = 'DERIVED'
                elif mutation == 'missing_side':
                    evidence.pop()
                else:
                    candidate['text_diff']['changes'] = [dict(old_start=0, old_end=1, new_start=0, new_end=1)]
                self.assertIsNone(meaning_change(candidate))

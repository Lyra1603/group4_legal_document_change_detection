"""Integrity of the unreviewed draft cases in data/gold/drafts."""
import csv
import hashlib
import json
from pathlib import Path
import unittest

from backend.app.document_processing.parser.legal_structure_parser import parse_docx
from backend.app.document_processing.document_adapter import adapt_documents
from backend.app.schemas.report_validation import validate_amendment

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT/'data/gold'
DRAFTS = GOLD/'drafts'


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DraftCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = read_csv(DRAFTS/'manifest.csv')
        cls.config = json.loads((DRAFTS/'eval_config.json').read_bytes())
        cls.usage = {r['case_id']: r for r in read_csv(DRAFTS/'case_usage.csv')}
        cls.cases = sorted({r['pair_id'] for r in cls.manifest})

    def test_every_listed_file_matches_its_hash(self):
        for row in self.manifest:
            with self.subTest(case=row['pair_id'], role=row['document_id']):
                self.assertEqual(digest(ROOT/row['local_path']), row['sha256'])

    def test_every_case_is_marked_unreviewed_draft(self):
        for row in self.manifest:
            with self.subTest(case=row['pair_id'], role=row['document_id']):
                self.assertEqual(row['review_status'], 'UNREVIEWED')
                self.assertFalse(row['reviewer'])
                self.assertIn('draft', row['annotator'].lower())

    def test_gold_ids_are_unique_and_quotes_exist_in_the_sources(self):
        for case in self.cases:
            with self.subTest(case=case):
                folder = DRAFTS/case
                gold = json.loads((folder/'gold.json').read_bytes())
                ids = [d['amendment_id'] for d in gold['directives']]
                self.assertTrue(ids)
                self.assertEqual(len(ids), len(set(ids)))
                self.assertTrue(all(i.startswith(f'{case}:') for i in ids))
                boundary = adapt_documents([parse_docx(folder/f'{r}.docx', document_id=r) for r in ('v1', 's')])
                for item in gold['directives']:
                    validate_amendment(item, boundary.documents, boundary.clauses)

    def test_splits_are_disjoint_and_every_case_has_a_usage_record(self):
        dev, test = (set(self.config['splits'][k]) for k in ('dev', 'test'))
        self.assertFalse(dev & test)
        self.assertEqual(dev | test, set(self.cases))
        self.assertEqual(set(self.usage), set(self.cases))
        for case in self.cases:
            with self.subTest(case=case):
                row = self.usage[case]
                self.assertEqual(row['split'], 'dev' if case in dev else 'test')
                # A case that shaped the linker can no longer measure it.
                if row['used_for_linker_development'] == 'yes':
                    self.assertIn(case, dev)
                splits = {r['split'] for r in self.manifest if r['pair_id'] == case and r['split']}
                self.assertEqual(splits, {row['split']})

    def test_drafts_share_no_source_with_the_main_gold_set(self):
        main = {r['sha256'] for r in read_csv(GOLD/'manifest.csv') if r['document_id'] in ('v1', 's')}
        drafts = {r['sha256'] for r in self.manifest if r['document_id'] in ('v1', 's')}
        self.assertFalse(main & drafts)

    def test_official_evaluation_never_reads_drafts(self):
        config = json.loads((GOLD/'eval_config.json').read_bytes())
        official = {c for split in config['splits'].values() for c in split}
        self.assertFalse(official & set(self.cases))
        self.assertFalse({r['pair_id'] for r in read_csv(GOLD/'manifest.csv')} & set(self.cases))


if __name__ == '__main__':
    unittest.main()

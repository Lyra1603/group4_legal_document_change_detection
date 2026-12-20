"""Real DOCX inputs with an explicitly simulated HTTP client."""
from time import monotonic
from types import SimpleNamespace
from unittest import TestCase

from backend.app.context.chunk_builder import build_chunks, split_long_chunks
from backend.app.context.lightrag_client import RetrievalError
from backend.app.context.source_registry import SourceRegistry
from backend.app.demo_runner import run_demo_analysis
from backend.app.pipeline import DocumentInput, parse_documents
from backend.shared_demo import ROOT


class BatchTests(TestCase):
    def test_long_compare_keeps_verified_earlier_item_after_429(self):
        class Probe:
            config = SimpleNamespace(max_chunks=12, max_chunk_chars=2500)
            def __init__(self):
                self.chunks = {}
                self.calls = []
                self.queried = False

            def index_batch(self, chunks):
                self.calls.append(chunks)
                if self.queried:
                    raise RetrievalError('INDEX_PROVIDER_RATE_LIMITED', retry_after=10)
                self.chunks.update((c.file_source, c) for c in chunks)

            def query(self, _):
                self.queried = True
                chunk = next(iter(self.chunks.values()))
                return {'chunks': [dict(file_path=chunk.file_source, content=chunk.indexed_text)]}

        root = ROOT / 'data/raw/case_10'
        base, s = root / '05_2011_TT-BTP.docx', root / '08_2014_TT-BTP.docx'
        deadline = monotonic() + 30
        parsed = parse_documents([DocumentInput('v1', 'BASE', base.name, base),
                                  DocumentInput('s', 'AMENDMENT', s.name, s)], root, deadline)
        probe = Probe()
        captured = []
        outcome = run_demo_analysis(parsed, 'batch-test', deadline, context_client=probe,
            pack_context_blocks=True, verified_base_number='05/2011/TT-BTP',
            context_sink=lambda context, *_: captured.append(context))
        comparable = [item['amendment'] for item in outcome.results if item['text_diff'] is not None]
        article_adds = [item for item in comparable
                        if item['operation'] == 'ADD' and ' (sau Điều ' in item['target_locator']]
        self.assertCountEqual(
            [(item['operation'], item['target_locator']) for item in comparable if item not in article_adds],
            [('AMEND', 'Điều 2 / khoản 2'), ('AMEND', 'Điều 3 / khoản 6'),
             ('ADD', 'Điều 3 / khoản 6a'), ('ADD', 'Điều 3 / khoản 6b'),
             ('AMEND', 'Điều 4 / khoản 1'), ('REPEAL', 'Điều 4 / khoản 2'),
             # Explicit point lists replace the old, over-broad whole-clause diffs.
             *(('AMEND', f'Điều 5 / khoản 1 / điểm 1.{point}') for point in (1, 2, 3, 6)),
             ('AMEND', 'Điều 7 / khoản 2 / điểm 2.1'), ('ADD', 'Điều 9 / khoản 3'),
             ('REPEAL', 'Điều 12 / khoản 1 / điểm 1.2'), ('AMEND', 'Điều 12 / khoản 1 / điểm 1.3'),
             ('AMEND', 'Điều 12 / khoản 2'), ('REPEAL', 'Điều 12 / khoản 3'),
             ('AMEND', 'Điều 13 / khoản 2 / điểm 2.1'), ('AMEND', 'Điều 13 / khoản 2 / điểm 2.3'),
             ('AMEND', 'Điều 13 / khoản 4'),
             ('AMEND', 'Điều 14 / khoản 2'), ('REPEAL', 'Điều 15 / khoản 1 / điểm 1.3'),
             ('AMEND', 'Điều 15 / khoản 4'), ('ADD', 'Điều 15 / khoản 5'),
             ('AMEND', 'Điều 17 / khoản 3'), ('ADD', 'Điều 17 / khoản 4'), ('ADD', 'Điều 17 / khoản 5'),
             ('AMEND', 'Điều 18 / khoản 1'), ('REPEAL', 'Điều 18 / khoản 3 / điểm 3.1'),
             ('AMEND', 'Điều 18 / khoản 3 / điểm 3.2'), ('AMEND', 'Điều 19 / khoản 1'), ('AMEND', 'Điều 19 / khoản 2'),
             ('AMEND', 'Điều 23 / khoản 2')])
        self.assertEqual(
            [item['target_locator'] for item in article_adds],
            ['Điều 8a (sau Điều 8)', 'Điều 10a (sau Điều 10)',
             *(f'Điều 12{suffix} (sau Điều 12)' for suffix in 'abcdđef'),
             'Điều 15a (sau Điều 15)', 'Điều 17a (sau Điều 17)', 'Điều 18a (sau Điều 18)'])
        for item in article_adds:
            self.assertIsNone(item['before_text'])
            self.assertEqual(item['target_unit_ids'], [])
            self.assertEqual(item['after_basis'], 'QUOTED')
            self.assertTrue(item['needs_review'])
            self.assertTrue(any(e['document_id'] == 's' and e['source_refs'] and e['quote'] == item['after_text']
                                for e in item['evidence']))
            anchor = item['target_locator'].split(' (sau ', 1)[1][:-1]
            self.assertTrue(any(e['document_id'] == 'v1' and e['source_refs'] and e['quote'].startswith(anchor + '.')
                                for e in item['evidence']))
        self.assertGreater(len(probe.calls), 1)
        sent = [c for batch in probe.calls for c in batch]
        self.assertTrue(all(len(batch) <= 12 for batch in probe.calls))
        self.assertEqual(len({c.file_source for c in sent}), len(sent))
        self.assertTrue(all(len(c.text) <= 2500 and c.comparison_id == 'batch-test' for c in sent))
        self.assertTrue(any(context.verified_evidence for context in captured))
        self.assertTrue(any(issue['code'] == 'INDEX_PROVIDER_RATE_LIMITED'
                            for context in captured for issue in context.issues))

    def test_split_keeps_literal_text_and_locator(self):
        document = {'document_id': 's', 'role': 'AMENDMENT', 'filename': 's.docx',
                    'file_type': 'DOCX', 'blocks': [{'source_ref': 'block:7', 'text': 'Một câu ví dụ. ' * 10}]}
        chunks = split_long_chunks(build_chunks('split', [document], {'s': 'v'}), 28)
        registry = SourceRegistry(chunks, [document])
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            ref = registry.evidence(dict(file_path=chunk.file_source, content=chunk.indexed_text))
            self.assertLessEqual(len(ref['quote']), 28)
            self.assertEqual(ref['source_refs'], ['block:7'])
            self.assertIn(ref['quote'], document['blocks'][0]['text'])

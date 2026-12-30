"""Direct graph grounding and reproducibility on small real DOCX packages."""
from copy import deepcopy
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import document_graph_cli
from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR, _relations
from backend.app.context.document_graph_diff import compare_corpus_graphs
from test.demo_suite.test_web_demo import docx


def extract(*lines):
    return list(_relations('dataset:A', '01/2024/NĐ-CP', [
        dict(source_ref=f'block:{i}', text=text) for i, text in enumerate(lines, 1)
    ]))


class GroundingTests(unittest.TestCase):
    def test_restore_location_after_inline_quotation_but_ignore_quoted_directive(self):
        raw = '1.Bãi bỏ cụm từ “Sửa đổi Điều 5 Thông tư số 09/2021/TT-BTP” tại điểm đ khoản 3 Điều 2.'
        heading, edge = extract('Điều 1. Sửa đổi, bổ sung Nghị định số 03/2023/NĐ-CP', raw)
        self.assertEqual(heading['reason'], 'COLLECTIVE_AMENDMENT_HEADING')
        self.assertEqual(edge['scope'], ['điểm đ', 'khoản 3', 'Điều 2'])
        self.assertEqual(edge['target_number'], '03/2023/NĐ-CP')
        self.assertEqual(edge['relation'], 'REPEALS')
        self.assertEqual(edge['evidence'][0]['quote'], raw)
        self.assertEqual(edge['evidence'][1]['source_refs'], ['block:1'])

    def test_unresolved_target_and_new_section_block_inheritance(self):
        rows = extract('Điều 1. Sửa đổi, bổ sung Nghị định số 03/2023/NĐ-CP',
                       '1. Bãi bỏ Điều 5 của Luật Đất đai.',
                       '2. Bổ sung khoản 3 Điều 8 Nghị định số 12/2020/NĐ-CP/123.',
                       'PHỤ LỤC I',
                       '1. Sửa đổi khoản 3 Điều 4.',
                       'BỔ SUNG DỰ ÁN\n(Kèm theo Nghị quyết số 14/2018/NQ-HĐND)')
        self.assertEqual(len(rows), 5)
        self.assertTrue(all('reason' in row for row in rows))

    def test_quoted_target_and_subsequent_sentence_do_not_redirect_repeal(self):
        for child in [
            '1. Bãi bỏ khoản 1 Điều 2 của “Nghị định số 01/2020/NĐ-CP”.',
            '1. Bãi bỏ cụm từ “và” tại khoản 1 Điều 2. Thực hiện theo Nghị định số 05/2020/NĐ-CP.',
        ]:
            _, review = extract('Điều 1. Sửa đổi, bổ sung Nghị định số 03/2023/NĐ-CP', child)
            self.assertEqual(review['reason'], 'RELATION_OR_TARGET_UNRESOLVED')
            self.assertEqual(review['evidence'][0]['quote'], child)

    def test_semicolon_in_scope_list_and_letter_digit_point(self):
        row, = extract('3. Bãi bỏ điểm d khoản 4 Điều 5; điểm c khoản 4 Điều 6 của Thông tư số 03/2017/TT-BTP.')
        self.assertEqual(row['target_number'], '03/2017/TT-BTP')
        self.assertIn('điểm c', row['scope'])
        _, child = extract('Điều 1. Sửa đổi, bổ sung Nghị định số 03/2023/NĐ-CP',
                           'b) Bổ sung điểm d1 vào sau điểm d như sau:')
        self.assertEqual(child['scope'], ['điểm d1', 'điểm d'])

    def test_tables_never_join_cues_and_targets_across_cells(self):
        row, = _relations('dataset:A', None, [
            dict(kind='TABLE', source_ref='block:1', text='Bổ sung Điều 3\tLuật số 01/2023/QH15')
        ])
        self.assertEqual(row['reason'], 'NON_PARAGRAPH_REFERENCE')
        self.assertEqual(row['mentioned_numbers'], ['01/2023/QH15'])

    def test_number_and_symbol_punctuation_and_mixed_spaces(self):
        row, = extract('Căn\u00a0 cứ  Công văn số 123A/TTLT–BĐT&ĐT.')
        self.assertEqual(row['target_number'], '123A/TTLT-BĐT&ĐT')

    def test_nested_quotes_do_not_create_extra_directives(self):
        edges = extract('Sửa đổi Điều 1 Luật số 12/2020/QH14 như sau: «Điều 1.',
                        'Bãi bỏ Điều 2 Luật số 03/2018/QH14 “về đăng ký”.',
                        'Nội dung mới.»',
                        'Căn cứ Luật số 05/2017/QH14.')
        self.assertEqual([edge['target_number'] for edge in edges], ['12/2020/QH14', '05/2017/QH14'])


class GraphDiffTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / CORPUS_DIR).mkdir(parents=True)
        self.source = self.root / CORPUS_DIR / 'source.docx'
        self.line = 'Thực hiện theo Điều 1 Nghị định số 05/2020/NĐ-CP.'
        self.source.write_bytes(docx('Điều 1. Hồ sơ', self.line, self.line))
        row = dict(id='A', so_ky_hieu='02/2023/NĐ-CP', title='Nguồn', nguon_thu_thap='',
                   ngay_ban_hanh='', ngay_co_hieu_luc='', download_status='success',
                   download_path=self.source.relative_to(self.root).as_posix())
        with (self.root / CATALOG_PATH).open('w', newline='', encoding='utf8') as stream:
            writer = csv.DictWriter(stream, fieldnames=row.keys())
            writer.writeheader()
            writer.writerow(row)
        self.graph, _ = build_corpus_graph(self.root)

    def test_edge_ids_order_and_elapsed_do_not_change_output(self):
        other = deepcopy(self.graph)
        other['nodes'].reverse()
        other['edges'].reverse()
        other['edges'][0]['id'] = 'edge:999'
        other['summary']['elapsed_seconds'] = 9000
        original = compare_corpus_graphs(self.graph, self.graph)
        self.assertEqual(compare_corpus_graphs(self.graph, other), original)
        self.assertFalse(any(original['summary']['relations'].values()))

    def test_changed_occurrence_count_and_new_target_with_provenance(self):
        self.source.write_bytes(docx('Điều 1. Hồ sơ', self.line, 'Căn cứ Luật số 01/2020/QH14.'))
        updated, _ = build_corpus_graph(self.root)
        result = compare_corpus_graphs(self.graph, updated)
        self.assertFalse(result['summary']['same_snapshot'])
        self.assertTrue(result['summary']['same_extractor'])
        self.assertEqual(result['summary']['nodes'], dict(changed=1, added=1, removed=0))
        self.assertEqual(result['nodes']['changed'][0]['fields'], ['version'])
        change, = result['relations']['evidence_changed']
        self.assertEqual((len(change['before']), len(change['after'])), (2, 1))
        self.assertEqual(change['before'][1]['evidence'][0]['quote'], self.line)
        self.assertNotEqual(change['before_sha256']['dataset:A'], change['after_sha256']['dataset:A'])
        self.assertFalse(result['source_files_reopened'])
        self.assertEqual(result['relations']['added'][0]['relation'], 'BASIS')
        self.assertFalse(result['legal_effect_verified'])
        reverse = compare_corpus_graphs(updated, self.graph)
        self.assertEqual(reverse['relations']['removed'][0]['relation'], 'BASIS')

    def test_malformed_snapshot_and_cross_document_evidence_rejected(self):
        for section in ('snapshot', 'source', 'evidence', 'dataset'):
            with self.subTest(section=section), self.assertRaises(ValueError):
                invalid = deepcopy(self.graph)
                if section == 'snapshot':
                    invalid['corpus_binding']['snapshot_id'] = 'wrong'
                elif section == 'source':
                    invalid['nodes'][0]['version']['snapshot_sha256'] = 'wrong'
                elif section == 'evidence':
                    invalid['edges'][0]['evidence'][0]['document_id'] = 'dataset:other'
                else:
                    invalid['dataset'] = 'other'
                compare_corpus_graphs(self.graph, invalid)

    def test_same_bytes_with_conflicting_reported_dates_are_distinct(self):
        catalog = self.root / CATALOG_PATH
        with catalog.open(encoding='utf8', newline='') as stream:
            row, = list(csv.DictReader(stream))
        second = self.source.with_name('second.docx')
        second.write_bytes(self.source.read_bytes())
        with catalog.open('a', encoding='utf8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=row.keys())
            writer.writerow(dict(row, id='B', ngay_co_hieu_luc='2024-05-01',
                                 download_path=second.relative_to(self.root).as_posix()))
        graph, report = build_corpus_graph(self.root)
        self.assertEqual({node['id'] for node in graph['nodes'] if node['full_text_status'] == 'AVAILABLE'},
                         {'dataset:A', 'dataset:B'})
        self.assertIn('02/2023/NĐ-CP', report['ambiguous_catalog_numbers'])

    def test_invalid_heading_or_resolution_rejected(self):
        other = deepcopy(self.graph)
        edge = other['edges'][0]
        edge['basis'] = 'SCOPED_BY_HEADING'
        edge['evidence'] *= 2
        with self.assertRaisesRegex(ValueError, 'Heading'):
            compare_corpus_graphs(self.graph, other)
        other = deepcopy(self.graph)
        other['edges'][0]['target_resolution'] = 'MATCHED_CATALOG_NUMBER'
        with self.assertRaisesRegex(ValueError, 'Resolution'):
            compare_corpus_graphs(self.graph, other)

    def test_scope_is_part_of_relation_identity(self):
        other = deepcopy(self.graph)
        for edge in other['edges']:
            edge['scope'] = ['Điều 2']
        result = compare_corpus_graphs(self.graph, other)
        self.assertEqual(result['summary']['relations'], {'added': 1, 'removed': 1, 'evidence_changed': 0})

    def test_offline_cli_writes_delta(self):
        path = self.root / 'graph.json'
        path.write_text(json.dumps(self.graph), encoding='utf8')
        output = self.root / 'out'
        with patch('sys.argv', ['cli', '--mode', 'diff', '--before', str(path),
                                '--after', str(path), '--output-dir', str(output)]):
            self.assertEqual(document_graph_cli.main(), 0)
        result = json.loads((output / 'document-graph-diff.json').read_text(encoding='utf8'))
        self.assertTrue(result['summary']['same_snapshot'])

"""Exercise S upload, V1 comparison and source-bound indirect review without a provider."""
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import quote
from zipfile import ZipFile, ZipInfo

from fastapi.testclient import TestClient

from backend.app.change_analysis.indirect_explanation import rule_source_windows
from backend.app.change_analysis.semantic_provider import SemanticModel
from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from backend.app.document_processing.parser.legal_structure_parser import parse_docx
from backend.civil_semantic_cli import run
from backend.shared_demo import ROOT, create_app
from test.ci.snapshot_pilot import prepare, write
from test.demo_suite.test_web_demo import docx


CASES = ROOT / 'data/semantic-relation-cases/impact-report-cases.json'
RG07 = json.loads(CASES.read_text(encoding='utf-8'))['cases'][1]
V1 = ROOT / RG07['base']['path']
V1_NUMBER = RG07['base']['number']
B_ID = RG07['related_document']['document_id']
AMENDMENT_HEADING = f'Điều 11. Sửa đổi, bổ sung một số điều của Nghị định số {V1_NUMBER}'


def deterministic_docx(*paragraphs):
    with ZipFile(BytesIO(docx(*paragraphs))) as original:
        body = original.read('word/document.xml')
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        archive.writestr(ZipInfo('word/document.xml'), body)
    return output.getvalue()


def amendment_fixture(case, *, article_text=None):
    """Construct scoped test DOCX from the checked-in RG cases.

    RG-07 changes only the labelled clause fragment in the real V1. These test
    documents deliberately represent selected instructions, never the full decree.
    """
    if case == 'RG-07':
        if article_text is None:
            before = RG07['base']['before']['quote']
            after = RG07['base']['after']['quote']
            source_ref, = RG07['base']['before']['source_refs']
            tree = parse_docx(V1)
            original, = [block['text'] for block in tree['source_blocks'] if block['source_ref'] == source_ref]
            assert original.count(before) == 1
            article_text = original.replace(before, after)
        paragraphs = ('3. ' + RG07['amendment']['instruction_quote'], '“' + article_text + '”.')
    elif case == 'RG-06':
        article = next(row for row in parse_docx(V1)['articles'] if row['label'] == '10')
        clause = next(row for row in article['children'] if row['label'] == '1')
        replacement = clause['full_text'].replace('Sở Tài nguyên và Môi trường',
                                                  'Sở Nông nghiệp và Môi trường', 1)
        assert replacement != clause['full_text']
        paragraphs = ('1. Sửa đổi khoản 1 Điều 10 như sau:', '“' + replacement + '”.')
    else:
        raise ValueError(case)
    return deterministic_docx('Tài liệu kiểm thử theo phạm vi của ' + case,
                              'CHÍNH PHỦ', 'Số: 18/2026/NĐ-CP', 'Hà Nội, ngày 14 tháng 1 năm 2026',
                              'NGHỊ ĐỊNH', AMENDMENT_HEADING, *paragraphs)


def compare(client, amendment, *, number=V1_NUMBER, base=None):
    base = V1.read_bytes() if base is None else base
    payload = {'doc_s': ('test-s.docx', amendment)}
    response = client.post('/api/demo/analyses', files=payload)
    assert response.status_code == 200, response.text
    opened = response.json()
    assert opened['indirect_impacts'] is None
    response = client.post(
        f"/api/demo/analyses/{opened['analysis_id']}/targets/{quote(number, safe='')}",
        files={**payload, 'doc_v1': ('v1.docx', base)},
    )
    assert response.status_code == 200, response.text
    return response.json()


class IndirectReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.output = Path(temporary.name).resolve() / 'pilot'
        prepare(cls.output)
        cls.root = cls.output / 'sample-repo'
        cls.add_explicit_citations()
        cls.graph_file = cls.output / 'document-graph.json'
        graph, _ = build_corpus_graph(cls.root)
        write(cls.graph_file, graph)
        cls.knowledge = cls.output / 'knowledge'
        run(cls.root / CORPUS_DIR, cls.root / CATALOG_PATH, cls.knowledge)

    @classmethod
    def add_explicit_citations(cls):
        """Add known direct links, including a sibling point and a broad reference."""
        path = cls.root / CATALOG_PATH
        with path.open(encoding='utf-8', newline='') as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames
            template = next(reader)
        for number, locator in [('641/2026/NĐ-CP', 'điểm a khoản 1 Điều 6'),
                                ('642/2026/NĐ-CP', 'điểm b khoản 1 Điều 6'),
                                ('643/2026/NĐ-CP', 'Điều 6'),
                                ('644/2026/NĐ-CP', 'khoản 2 Điều 6')]:
            identifier = number.split('/')[0]
            local_path = Path(CORPUS_DIR) / f'test-{identifier}.docx'
            (cls.root / local_path).write_bytes(deterministic_docx(
                f'Số: {number}', 'Điều 1. Trình tự',
                f'1. Việc xác định mốc thực hiện theo quy định tại {locator} Nghị định số {V1_NUMBER}.'))
            row = dict(template, id=identifier, so_ky_hieu=number, title='Văn bản dẫn chiếu giả lập',
                       download_status='success', download_path=local_path.as_posix())
            with path.open('a', encoding='utf-8', newline='') as stream:
                csv.DictWriter(stream, fieldnames=fields).writerow(row)

    def setUp(self):
        app = create_app(settings={}, runtime=self.output / 'runtime', document_graph_path=self.graph_file,
                         snapshot_root=self.root, knowledge_results=self.knowledge)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_rg07_semantic_and_exact_citation_with_evidence_for_each_hop(self):
        source = amendment_fixture('RG-07')
        report = compare(self.client, source)
        self.assertEqual(report['amendment_document']['content_sha256'], sha256(source).hexdigest())
        review = report['targets'][0]['related_review']
        items = review['items']
        self.assertEqual({(item['relation_type'], item['related_provision']['document_id']) for item in items},
                         {('SEMANTIC', B_ID), ('CITES', 'dataset:641')})
        self.assertEqual({item['relation_type']: (item['impact_status'], item['impact_basis']) for item in items},
                         {'SEMANTIC': ('POTENTIALLY_AFFECTED', 'RULE_VERIFIED'),
                          'CITES': ('NOT_ASSESSED', 'NO_RULE_FOR_RELATION')})
        for item in items:
            self.assertEqual(item['review_status'], 'NEEDS_REVIEW')
            self.assertEqual(item['relation_status'], 'SUPPORTED')
            self.assertEqual(item['target_locator'], 'Điều 6 / khoản 1 / điểm a')
            self.assertIn(V1_NUMBER, item['instruction']['scope_quote'])
            self.assertTrue(item['instruction']['scope_ref'].startswith('block:'))
            self.assertEqual(item['changed_provision']['source_refs'], ['block:60'])
            self.assertEqual(item['changed_provision']['version_sha256'], RG07['base']['version_sha256'])
            self.assertIn(RG07['base']['after']['quote'], item['after_evidence'][0]['quote'])
            self.assertEqual(item['amendment_id'], item['text_diff']['amendment_id'])
        semantic = next(item for item in items if item['relation_type'] == 'SEMANTIC')
        related = semantic['related_provision']
        self.assertEqual((related['article'], related['clause'], related['source_refs']), ('23', '2', ['block:121']))
        self.assertEqual(related['version_sha256'], RG07['related_document']['version_sha256'])
        self.assertIn(RG07['related_document']['quote'], related['quote'])
        self.assertTrue(semantic['context_evidence'])

    def test_rg06_another_article_excluded_even_though_semantic_edge_exists(self):
        report = compare(self.client, amendment_fixture('RG-06'))
        target, = report['targets']
        diffs = [item['amendment']['target_locator'] for item in target['report']['results'] if item['text_diff']]
        self.assertIn('Điều 10 / khoản 1', diffs)
        self.assertNotIn('Điều 6 / khoản 1 / điểm a', diffs)
        review = report['targets'][0]['related_review']
        self.assertEqual(review['items'], [])

    def test_same_point_but_only_another_substantive_case_changed(self):
        old = parse_docx(V1)['source_blocks']
        paragraph, = [block['text'] for block in old if block['source_ref'] == 'block:60']
        after = paragraph.replace('Sổ đăng bạ tàu bay Việt Nam', 'sổ đăng bạ tàu bay mới', 1)
        self.assertNotEqual(after, paragraph)
        report = compare(self.client, amendment_fixture('RG-07', article_text=after))
        citation, = report['targets'][0]['related_review']['items']
        self.assertEqual(citation['relation_type'], 'CITES')
        self.assertEqual((citation['impact_status'], citation['impact_basis']),
                         ('NOT_ASSESSED', 'NO_RULE_FOR_RELATION'))
        self.assertIn('chưa có quy tắc đánh giá tác động', citation['reason'])

    def test_amending_the_provision_using_a_moment_does_not_flag_the_provision_that_sets_it(self):
        base = ROOT / RG07['related_document']['path']
        number = RG07['related_document']['number']
        amendment = deterministic_docx(
            'Số: 18/2026/NĐ-CP',
            f'Điều 11. Sửa đổi một số điều của Nghị định số {number}',
            '1. Thay cụm từ “theo quy định của pháp luật liên quan” '
            'bằng “theo quy định của pháp luật” tại khoản 2 Điều 23.',
        )
        report = compare(self.client, amendment, number=number, base=base.read_bytes())
        self.assertEqual(report['coverage']['targets_with_diff'], 1)
        review = report['targets'][0]['related_review']
        self.assertEqual(review['items'], [])
        reference, = review['references']
        self.assertTrue(reference['reference_only'])
        self.assertEqual(reference['related_provision']['number'], V1_NUMBER)
        self.assertEqual(reference['impact_basis'], 'REFERENCE_ONLY')
        self.assertEqual(reference['review_status'], 'NEEDS_REVIEW')

    def test_valid_new_bytes_do_not_inherit_edges_of_the_other_version(self):
        tree = parse_docx(V1)
        paragraphs = [block['text'] for block in tree['source_blocks']]
        changed_base = deterministic_docx(*paragraphs, 'Điều 999. Dữ liệu kiểm thử.')
        report = compare(self.client, amendment_fixture('RG-07'), base=changed_base)
        self.assertEqual(report['coverage']['targets_with_diff'], 1)
        review = report['targets'][0]['related_review']
        self.assertEqual(review['items'], [])
        self.assertEqual(review['state'], 'PARTIAL')
        self.assertTrue(any('khớp số hiệu và bản chụp' in issue for issue in review['issues']))

    def test_mock_explains_only_the_source_bound_rule_and_keeps_review_open(self):
        app = create_app(settings={}, runtime=self.output / 'runtime', document_graph_path=self.graph_file,
                         snapshot_root=self.root, knowledge_results=self.knowledge,
                         impact_model=SemanticModel(mode='LLM_MOCK'))
        with TestClient(app) as client:
            report = compare(client, amendment_fixture('RG-07'))
        reviewed = report['targets'][0]['related_review']['items']
        semantic = next(item for item in reviewed if item['relation_type'] == 'SEMANTIC')
        citation = next(item for item in reviewed if item['relation_type'] == 'CITES')
        self.assertEqual(semantic['review_status'], 'NEEDS_REVIEW')
        self.assertEqual(semantic['verification']['status'], semantic['impact_status'])
        self.assertEqual(semantic['explanation']['state'], 'EXPLAINED')
        self.assertEqual(citation['verification']['state'], 'NEEDS_REVIEW')
        conclusion = report['related_conclusion']
        self.assertEqual((conclusion['state'], conclusion['mode']), ('SUMMARIZED', 'LLM_MOCK'))
        statement, = conclusion['statements']
        self.assertEqual(statement['amendment_id'], semantic['amendment_id'])
        self.assertEqual(statement['evidence_ids'], [source['id'] for source in statement['evidence']])
        self.assertEqual({source['document_id'] for source in statement['evidence']}, {'s', 'v1', B_ID})

    def test_section_signal_uses_the_citation_and_the_changed_unit_as_source_windows(self):
        before, after = 'Thời hạn 30 ngày.', 'Thời hạn 15 ngày.'
        instruction = dict(document_id='s', source_refs=['block:1'], quote='Sửa khoản 1 Điều 14.')
        amendment = dict(instruction=instruction, before_text=before, after_text=after,
                         target_locator='Điều 14 / khoản 1', evidence=[
                             dict(document_id='v1', source_refs=['block:2'], quote=before),
                             dict(document_id='s', source_refs=['block:4'], quote=after),
                         ])
        citation = 'theo quy định tại Mục 1 Chương II'
        impact = dict(impact_basis='CITATION_SECTION_MEANING_CHANGED', related_provision=dict(
            document_id=B_ID, article='23', source_ref='block:10', quote=citation,
            source_text='Thực hiện ' + citation + '.', version_sha256='c' * 64))
        blocks = {'v1': {'block:2': before}, 's': {'block:1': instruction['quote'], 'block:4': after}}
        bindings = {'v1': {'content_sha256': 'a' * 64}, 's': {'content_sha256': 'b' * 64}}
        sources = rule_source_windows(impact, amendment, blocks, bindings, {})
        self.assertEqual([source.purpose for source in sources],
                         ['S_INSTRUCTION', 'V1_BEFORE', 'S_AFTER', 'B_USAGE'])
        self.assertEqual(sources[-1].quote, citation)

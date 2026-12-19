"""Exercise S upload, V1 comparison and source-bound indirect review without a provider."""
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import quote
from zipfile import ZipFile, ZipInfo

from fastapi.testclient import TestClient

from backend.app.change_analysis.indirect_explanation import rule_source_windows
from backend.app.change_analysis.semantic_provider import SemanticModel
from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from backend.app.demo_runner import analysis_order
from backend.app.context.related_provisions import (
    _LINKED_UNIT, _citation_span, _section_articles, _section_index, dependent_articles, meaning_change)
from backend.app.context.document_graph_view import DocumentGraphView
from backend.app.context.related_provisions import _section_articles, _section_index, dependent_articles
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
        sentences = [
            *((number, f'1. Việc xác định mốc thực hiện theo quy định tại {locator} '
                       f'Nghị định số {V1_NUMBER}.')
              for number, locator in [('641/2026/NĐ-CP', 'điểm a khoản 1 Điều 6'),
                                      ('642/2026/NĐ-CP', 'điểm b khoản 1 Điều 6'),
                                      ('643/2026/NĐ-CP', 'Điều 6'),
                                      ('644/2026/NĐ-CP', 'khoản 2 Điều 6'),
                                      ('645/2026/NĐ-CP', 'Mục 1 Chương II'),
                                      ('646/2026/NĐ-CP', 'Chương V'),
                                      ('647/2026/NĐ-CP', 'Chương II và Chương III'),
                                      ('648/2026/NĐ-CP', 'Chương II và các quy định khác'),
                                      ('651/2026/NĐ-CP', 'Mục 1 Chương II và Chương II'),
                                      ('652/2026/NĐ-CP', 'Chương 99')]),
            # A negation sitting right before the comma that introduces the citation.
            ('649/2026/NĐ-CP', f'1. Không thực hiện, theo quy định tại Chương II '
                               f'Nghị định số {V1_NUMBER}.'),
            # A negation two clauses back, the shape the real corpus citation has.
            ('650/2026/NĐ-CP', f'1. Nếu không thuộc trường hợp từ chối tiếp nhận thì cơ quan '
                               f'đăng ký, tài sản thực hiện các công việc theo hướng dẫn tại '
                               f'Mục 1 Chương II Nghị định số {V1_NUMBER}.'),
        ]
        for number, sentence in sentences:
            identifier = number.split('/')[0]
            local_path = Path(CORPUS_DIR) / f'test-{identifier}.docx'
            (cls.root / local_path).write_bytes(deterministic_docx(
                f'Số: {number}', 'Điều 1. Trình tự', sentence))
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

    def amend_article_14(self):
        """Amend khoản 1 Điều 14 of V1, an article Chương II holds."""
        block, = [row['text'] for row in parse_docx(V1)['source_blocks']
                  if row['source_ref'] == 'block:154']
        after = block.replace('bằng bản giấy', 'bằng bản giấy hoặc bản điện tử', 1)
        self.assertNotEqual(after, block)
        return compare(self.client, deterministic_docx(
            'Số: 18/2026/NĐ-CP', 'NGHỊ ĐỊNH', AMENDMENT_HEADING,
            '3. Sửa đổi, bổ sung khoản 1 Điều 14 như sau:', '“' + after + '”.'))

    def test_a_chapter_citation_is_reported_for_review_with_the_articles_it_holds(self):
        """A citation that stops at Mục or Chương is shown, with the articles it covers."""
        report = self.amend_article_14()
        item = next(row for row in report['targets'][0]['related_review']['items']
                    if row['related_provision']['document_id'] == 'dataset:645')
        self.assertEqual((item['relation_type'], item['citation_scope']), ('CITES', 'SECTION'))
        self.assertEqual(item['cited_section'], 'Mục 1 Chương 2')
        self.assertEqual(item['target_locator'], 'Điều 14 / khoản 1')
        self.assertEqual((item['impact_status'], item['impact_basis']),
                         ('NOT_ASSESSED', 'NO_RULE_FOR_RELATION'))
        self.assertEqual(item['review_status'], 'NEEDS_REVIEW')
        self.assertIn('Mục 1 Chương 2', item['reason'])
        self.assertIn('Điều 12, 13, 14', item['reason'])
        self.assertIn('chưa chỉ tới điều khoản', item['reason'])
        self.assertEqual(item['dependency']['article'], '14')

    def test_supported_meaning_change_prioritizes_section_citation_but_keeps_review(self):
        signal = {'change_ids': ['change-14'], 'field_groups': ['PROCEDURE_AUTHORITY']}
        with patch('backend.app.context.related_provisions.meaning_change', return_value=signal):
            report = self.amend_article_14()
        item = next(row for row in report['targets'][0]['related_review']['items']
                    if row['related_provision']['document_id'] == 'dataset:645')
        self.assertEqual(item['meaning_change'], signal)
        self.assertEqual(item['impact_basis'], 'CITATION_SECTION_MEANING_CHANGED')
        self.assertEqual(item['impact_status'], 'POTENTIALLY_AFFECTED')
        self.assertEqual(item['review_status'], 'NEEDS_REVIEW')
        self.assertEqual(item['limits'], ['CITATION_SECTION_SCOPE'])

    def test_a_citation_naming_two_chapters_resolves_both_not_only_the_last(self):
        """Chương II và Chương IV must reach a change in Chương II, not only in Chương IV."""
        report = self.amend_article_14()
        item = next(row for row in report['targets'][0]['related_review']['items']
                    if row['related_provision']['document_id'] == 'dataset:647')
        self.assertEqual((item['citation_scope'], item['cited_section']), ('SECTION', 'Chương 2'))
        self.assertIn('Điều 12, 13, 14', item['reason'])
        self.assertEqual((item['impact_status'], item['review_status']),
                         ('NOT_ASSESSED', 'NEEDS_REVIEW'))

    def test_a_chapter_list_this_reader_cannot_take_apart_is_reported_not_narrowed(self):
        """A citation trailing free text is left unresolved and said so, never read as one chapter."""
        report = self.amend_article_14()
        cited = {row['related_provision']['document_id'] for row in report['targets'][0]['related_review']['items']}
        self.assertNotIn('dataset:648', cited)
        limits = report['targets'][0]['related_review']['issues']
        self.assertTrue([message for message in limits if 'chưa phân giải được đầy đủ' in message], limits)

    def test_overlapping_section_citations_have_distinct_ids(self):
        report = self.amend_article_14()
        rows = [row for row in report['targets'][0]['related_review']['items']
                if row['related_provision']['document_id'] == 'dataset:651']
        self.assertEqual([row['cited_section'] for row in rows], ['Mục 1 Chương 2', 'Chương 2'])
        self.assertEqual(len({row['id'] for row in rows}), 2)
        self.assertTrue(all(row['review_status'] == 'NEEDS_REVIEW' for row in rows))

    def test_missing_chapter_in_v1_has_a_coverage_warning(self):
        report = self.amend_article_14()
        self.assertEqual(report['targets'][0]['related_review']['state'], 'PARTIAL')
        self.assertNotIn('dataset:652', {row['related_provision']['document_id']
                                         for row in report['targets'][0]['related_review']['items']})
        limits = report['targets'][0]['related_review']['issues']
        self.assertTrue(any('Chương 99' in message and '652/2026/NĐ-CP' in message for message in limits), limits)
        self.assertFalse(any('646/2026/NĐ-CP' in message for message in limits), limits)

    def test_a_negation_just_before_the_comma_is_kept_uncertain_and_a_distant_one_is_not(self):
        """The comma alone cannot settle the negation, so the adjacent case stays unresolved."""
        report = self.amend_article_14()
        cited = {row['related_provision']['document_id'] for row in report['targets'][0]['related_review']['items']}
        self.assertNotIn('dataset:649', cited)
        self.assertIn('dataset:650', cited)
        limits = report['targets'][0]['related_review']['issues']
        self.assertTrue([message for message in limits if 'phủ định' in message], limits)

    def test_a_chapter_heading_inside_a_quotation_does_not_move_the_articles_after_it(self):
        """A heading quoted inside a provision belongs to that provision, not to the structure."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'quoted-heading.docx'
        path.write_bytes(deterministic_docx(
            'Số: 700/2026/NĐ-CP', 'Chương I', 'QUY ĐỊNH CHUNG', 'Điều 1. Phạm vi',
            '1. Trích dẫn nguyên văn như sau:', '“Quy định được dẫn lại', 'Chương II',
            'Điều 50. Quy định dẫn lại”.', 'Điều 2. Giải thích', 'Chương II', 'TRÌNH TỰ',
            'Điều 3. Trình tự'))
        index = _section_index(parse_docx(path))
        self.assertEqual(index.articles, {(1, None): ['1', '2'], (2, None): ['3']})
        self.assertEqual(index.ambiguous, frozenset())
        self.assertEqual(_section_articles(index, (1, None)), ['1', '2'])

    def test_a_chapter_citation_outside_the_changed_article_is_not_reported(self):
        """Chương V holds Điều 56 to 58, so a change in Điều 6 must not reach it."""
        report = compare(self.client, amendment_fixture('RG-07'))
        cited = {item['related_provision']['document_id'] for item in report['targets'][0]['related_review']['items']}
        self.assertNotIn('dataset:646', cited)
        self.assertNotIn('dataset:645', cited)

    def test_scheduling_hint_requires_v1_identity_and_byte_snapshot(self):
        graph = DocumentGraphView(self.graph_file, root=self.root, knowledge_results=self.knowledge)
        digest = sha256(V1.read_bytes()).hexdigest()
        self.assertIn('14', dependent_articles(graph, self.root, V1_NUMBER, digest))
        self.assertIn('6', dependent_articles(graph, self.root, V1_NUMBER, digest))
        self.assertEqual(dependent_articles(graph, self.root, V1_NUMBER, '0' * 64), set())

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

    def test_scope_inherits_from_parent_and_resets_for_siblings(self):
        s = deterministic_docx('Số: 18/2026/NĐ-CP',
            'Điều 11. Sửa đổi, bổ sung một số điều của Nghị định số 1/2023/NĐ-CP',
            f'1. Sửa đổi các khoản của Nghị định số {V1_NUMBER} như sau:',
            'a) Sửa đổi điểm a khoản 1 Điều 6 như sau:', '“a) Nội dung kiểm thử.”.',
            '2. Sửa đổi khoản 1 Điều 9 như sau:', '“1. Nội dung kiểm thử.”.',
            'Điều 12. Điều khoản thi hành', '1. Sửa đổi khoản 1 Điều 9 như sau:',
            '“1. Nội dung kiểm thử.”.')
        response = self.client.post('/api/demo/analyses', files={'doc_s': ('test.docx', s)})
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        targets = {item['document_number']: item for item in report['targets']}
        point, = [src for src in targets[V1_NUMBER]['instructions'] if src['quote'].startswith('a)')]
        self.assertIn('1. Sửa đổi các khoản', point['scope_quote'])
        self.assertTrue(any('2. Sửa đổi' in src['quote'] for src in targets['1/2023/NĐ-CP']['instructions']))
        self.assertTrue(any(item['reason'] == 'TARGET_NUMBER_UNKNOWN' for item in report['unresolved_amendments']))

    def test_ambiguous_heading_and_missing_provision_remain_reviewable(self):
        s = deterministic_docx('Số: 18/2026/NĐ-CP',
            f'Điều 11. Sửa đổi một số điều của Nghị định số {V1_NUMBER} và Nghị định số 1/2023/NĐ-CP',
            '1. Sửa đổi khoản 1 Điều 9 như sau:', '“1. Nội dung kiểm thử.”.',
            'Điều 12. Sửa đổi một số điều của Nghị định số ' + V1_NUMBER,
            '1. Sửa đổi khoản 1 Điều 999 như sau:', '“1. Nội dung kiểm thử.”.',
            '2. Sửa đổi điểm a và b khoản 1 Điều 6 như sau:', '“a) Nội dung kiểm thử.”.')
        report = compare(self.client, s)
        unresolved = {item['reason']: item for item in report['unresolved_amendments']}
        ambiguous = unresolved['AMBIGUOUS_TARGET']
        self.assertEqual(ambiguous['review_status'], 'NEEDS_REVIEW')
        self.assertEqual(ambiguous['mentioned_numbers'], [V1_NUMBER, '1/2023/NĐ-CP'])
        self.assertIn('1/2023/NĐ-CP', ambiguous['instruction']['scope_quote'])
        missing = unresolved['TARGET_NOT_UNIQUE']
        self.assertIn('Không tìm thấy', missing['detail'])
        self.assertIn('999', missing['target_locator'])
        self.assertEqual(unresolved['ATOMIC_PAYLOAD_MISSING']['target_locator'], 'Điều 6 / khoản 1 / điểm b')
        rows = report['targets'][0]['report']['results']
        matched = [row for row in rows if row['amendment']['target_locator'] == 'Điều 6 / khoản 1 / điểm a']
        self.assertEqual(len(matched), 1)
        self.assertIsNotNone(matched[0]['text_diff'])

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


class MeaningChangeTests(unittest.TestCase):
    def row(self, **semantic):
        before, after = 'trong 30 ngày', 'trong 15 ngày'
        return {'amendment': {'amendment_id': 's:amendment_1', 'operation': 'AMEND',
                              'after_basis': 'QUOTED', 'target_document': 'v1',
                              'before_text': before, 'after_text': after,
                              'evidence': [
                                  {'document_id': 'v1', 'source_refs': ['block:1'], 'quote': before},
                                  {'document_id': 's', 'source_refs': ['block:2'], 'quote': after},
                              ],
                              'instruction': {'document_id': 's'}},
                'text_diff': {'changes': [{'old_start': 6, 'old_end': 8, 'new_start': 6, 'new_end': 8}]},
                'semantic_diff': {'amendment_id': 's:amendment_1', 'needs_review': False,
                                  'changes': [], **semantic}}

    def change(self, **fields):
        return {'change_id': 's:amendment_1:change_1', 'is_meaningful_change': True,
                'needs_review': True,
                'aspects': [{'field_group': 'TIME_QUANTITY',
                             'old_quote': '30 ngày', 'new_quote': '15 ngày',
                             'evidence': [
                                 {'document_id': 'v1', 'source_refs': ['block:1'], 'quote': 'trong 30 ngày'},
                                 {'document_id': 's', 'source_refs': ['block:2'], 'quote': 'trong 15 ngày'},
                             ]}],
                **fields}

    def test_a_settled_meaningful_change_is_reported_with_its_field_groups(self):
        found = meaning_change(self.row(changes=[self.change()]))
        self.assertEqual(found, {'change_ids': ['s:amendment_1:change_1'],
                                 'field_groups': ['TIME_QUANTITY']})

    def test_an_unknown_or_wording_only_change_carries_no_conclusion(self):
        for changes in ([], [self.change(is_meaningful_change=None, aspects=[])],
                        [self.change(is_meaningful_change=False, aspects=[])]):
            with self.subTest(changes=changes):
                self.assertIsNone(meaning_change(self.row(changes=changes)))

    def test_an_aspect_without_source_evidence_carries_no_conclusion(self):
        changes = [self.change(aspects=[{'field_group': 'TIME_QUANTITY', 'evidence': []}])]
        self.assertIsNone(meaning_change(self.row(changes=changes)))

    def test_the_standing_review_note_on_a_model_finding_is_not_a_doubt(self):
        found = meaning_change(self.row(needs_review=True, changes=[self.change()]))
        self.assertEqual(found['change_ids'], ['s:amendment_1:change_1'])

    def test_a_single_sided_aspect_carries_no_conclusion(self):
        change = self.change()
        change['aspects'][0]['evidence'].pop()
        self.assertIsNone(meaning_change(self.row(changes=[change])))

    def test_a_quote_on_the_wrong_side_carries_no_conclusion(self):
        change = self.change()
        change['aspects'][0]['evidence'][1]['quote'] = 'trong 45 ngày'
        self.assertIsNone(meaning_change(self.row(changes=[change])))

    def test_incomplete_coverage_carries_no_conclusion(self):
        self.assertIsNone(meaning_change(self.row(
            changes=[self.change()], coverage={'points': [], 'unexplained_indices': [1]})))

    def test_a_missing_semantic_result_carries_no_conclusion(self):
        self.assertIsNone(meaning_change({'amendment': {}, 'semantic_diff': None}))


class ExtendedPointLocatorTests(unittest.TestCase):
    def test_linked_and_cited_addresses_keep_the_full_point_label(self):
        for point in ('1.1', 'e1', 'a'):
            with self.subTest(point=point):
                linked = _LINKED_UNIT.fullmatch(f'Điều 6 / khoản 1 / điểm {point}')
                self.assertEqual(linked['point'], point)
                cited = _citation_span(
                    f'theo điểm {point} khoản 1 Điều 6 của Nghị định số 99/2022/NĐ-CP',
                    '99/2022/NĐ-CP')
                self.assertIsNotNone(cited)
                self.assertEqual(cited[0], ('6', '1', point))


class AnalysisOrderTests(unittest.TestCase):
    ITEMS = [{'target_locator': 'Điều 6 / khoản 1 / điểm a'},
             {'target_locator': 'Điều 18 / khoản 2'},
             {'target_locator': 'Điều 55 / khoản 8'}]

    def test_operations_on_a_depended_article_are_analysed_first(self):
        self.assertEqual(analysis_order(self.ITEMS, frozenset({'18'})), [1, 0, 2])

    def test_report_order_is_kept_when_nothing_depends_on_the_target(self):
        for articles in (None, frozenset(), frozenset({'99'})):
            with self.subTest(articles=articles):
                self.assertEqual(analysis_order(self.ITEMS, articles), [0, 1, 2])

    def test_several_depended_articles_keep_their_relative_order(self):
        self.assertEqual(analysis_order(self.ITEMS, frozenset({'18', '55'})), [1, 2, 0])


if __name__ == '__main__':
    unittest.main()

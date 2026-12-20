import copy
import csv
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from docx import Document

from backend.app.context.corpus_document_graph import build_corpus_graph
from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR, _relations
from backend.civil_semantic_cli import run
from backend.shared_demo import create_app
from backend.app.context.provision_dependency import RULE_ID, build_provision_dependencies, reference
from backend.app.document_processing.document_number import normalize_document_number
from backend.app.document_processing.parser.legal_structure_parser import parse_docx


CITATION = "Khoản 1 Điều 3 Nghị định số 12/2020/NĐ-CP"
OPERATIVE = f"1. Thủ tục được thực hiện theo quy định tại {CITATION}."
TARGET = "1. Cơ quan tiếp nhận kiểm tra và ghi nhận hồ sơ theo nội dung quy định."


class ProvisionDependencyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / CORPUS_DIR).mkdir(parents=True)
        self.nodes = {}

    def document(self, role, number, paragraphs):
        path = self.root / CORPUS_DIR / f"{role}.docx"
        file = Document()
        for text in paragraphs:
            file.add_paragraph(text)
        file.save(path)
        self.nodes[role] = dict(
            id=role, number=normalize_document_number(number.replace("ND", "NĐ")), full_text_status="AVAILABLE",
            source=dict(path=path.relative_to(self.root).as_posix()),
            version=dict(snapshot_sha256=sha256(path.read_bytes()).hexdigest()),
        )
        return path

    def candidates(self, source):
        file = self.document("a", "11/2020/ND-CP", ["Điều 1. Trình tự", source])
        tree = parse_docx(file, "a")
        return [dict(row, id="edge:1", source_id="a", target_id="b")
                for row in _relations("a", "11/2020/ND-CP", tree["source_blocks"], track_inline_quotes=True)
                if row.get("relation") == "CITES"]

    def build(self, candidates):
        return build_provision_dependencies(candidates, self.nodes, self.root)

    def test_emits_one_typed_edge_with_two_exact_source_excerpts(self):
        rows = self.candidates(OPERATIVE)
        self.document("b", "12/2020/ND-CP", ["Điều 3. Tiếp nhận", TARGET])
        edges, counts = self.build(rows + rows)
        self.assertEqual(len(edges), 1)
        self.assertEqual(counts["review_candidates"], 0)
        edge = edges[0]
        self.assertEqual((edge["rule_id"], edge["impact_status"], edge["directed"]),
                         (RULE_ID, "NOT_ASSESSED", True))
        self.assertEqual(edge["target_locator"], dict(article="3", clause="1", point=None))
        self.assertEqual([row["quote"] for row in edge["evidence"]], [OPERATIVE, TARGET])

    def test_similarity_generic_citation_negation_or_many_locators_never_promoted(self):
        for source in (f"1. Quy định xem theo {CITATION}.", f"1. Không áp dụng theo {CITATION}.",
                       f"1. Thực hiện theo Điều 2 và {CITATION}.", f'1. “Áp dụng theo {CITATION}.”',
                       "1. Hai quy định có cùng nội dung về thủ tục."):
            with self.subTest(source=source):
                self.assertIsNone(reference(source))

    def test_rejects_duplicate_targets_missing_locator_and_altered_quote(self):
        rows = self.candidates(OPERATIVE)
        for paragraphs in (["Điều 3. Tiếp nhận", TARGET, "Điều 3. Hồ sơ khác", TARGET],
                           ["Điều 3. Tiếp nhận", TARGET, "Điều 3. Hồ sơ khác", "2. Điều kiện khác."],
                           ["Điều 4. Nhầm điều", TARGET]):
            self.document("b", "12/2020/ND-CP", paragraphs)
            edges, counts = self.build(rows)
            self.assertFalse(edges)
            self.assertEqual(counts["review_candidates"], 1)
        self.document("b", "12/2020/ND-CP", ["Điều 3. Tiếp nhận", TARGET])
        altered = copy.deepcopy(rows)
        altered[0]["evidence"][0]["quote"] += " Nội dung không có trong bản gốc."
        self.assertFalse(self.build(altered)[0])
        self.document("other_version", "12/2020/ND-CP", ["Điều 3. Tiếp nhận", TARGET])
        self.assertFalse(self.build(rows)[0])

    def test_document_change_invalidates_admission(self):
        rows = self.candidates(OPERATIVE)
        path = self.document("b", "12/2020/ND-CP", ["Điều 3. Tiếp nhận", TARGET])
        path.write_bytes(path.read_bytes() + b"changed")
        self.assertFalse(self.build(rows)[0])


    def test_full_graph_artifacts_and_api_show_verified_edges_only(self):
        self.candidates(OPERATIVE)
        self.document("b", "12/2020/ND-CP", ["Điều 3. Tiếp nhận", TARGET])
        self.document("c", "13/2020/ND-CP", ["Điều 1. Tham khảo", f"1. Xem theo {CITATION}."])
        fields = ("id", "so_ky_hieu", "download_status", "download_path", "title",
                  "nguon_thu_thap", "ngay_ban_hanh", "ngay_co_hieu_luc")
        catalog = self.root / CATALOG_PATH
        with catalog.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for key, node in self.nodes.items():
                writer.writerow(dict(id=key, so_ky_hieu=node["number"],
                                     download_status="success", download_path=node["source"]["path"]))
        graph, _ = build_corpus_graph(self.root)
        graph_path = self.root / "document-graph.json"
        graph_path.write_text(json.dumps(graph), encoding="utf-8")
        without_attributes = create_app(settings={}, runtime=self.root / "runtime-direct",
                                        snapshot_root=self.root, document_graph_path=graph_path)
        with TestClient(without_attributes) as client:
            data = client.get("/api/demo/document-graph/overview").json()
            self.assertEqual(data["semantic_data_status"], "CORPUS_DIRECT_RULES")
            self.assertEqual(data["semantic_edge_count"], 1)
            self.assertIsNone(data["semantic_coverage"]["files_matched"])
        knowledge = self.root / "knowledge"
        run(self.root / CORPUS_DIR, catalog, knowledge)
        app = create_app(settings={}, runtime=self.root / "runtime", snapshot_root=self.root,
                         document_graph_path=graph_path, knowledge_results=knowledge)
        with TestClient(app) as client:
            overview = client.get("/api/demo/document-graph/overview")
            self.assertEqual(overview.status_code, 200, overview.text)
            data = overview.json()
            self.assertEqual(data["semantic_data_status"], "CORPUS_RULES")
            self.assertEqual(data["semantic_edge_count"], 1)
            coverage = data["semantic_coverage"]
            self.assertEqual(coverage["files_matched"], 3)
            self.assertEqual(coverage["docs_with_verified_edge"], 2)
            self.assertEqual(coverage["edges_by_rule"], {RULE_ID: 1})
            def edges(doc):
                response = client.get("/api/demo/document-graph", params={"node_id": doc})
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()["edges"]

            semantic, = [e for e in edges("dataset:a") if e["relation"] == "SEMANTIC"]
            self.assertEqual([row["quote"] for row in semantic["evidence"]], [OPERATIVE, TARGET])
            self.assertEqual([row["relation"] for row in edges("dataset:c")], ["CITES"])

    def test_incoming_dependency_review_requires_changed_locator_and_snapshot(self):
        from types import SimpleNamespace
        from backend.app.context.indirect_impact import dependency_reviews
        rows = self.candidates(OPERATIVE)
        self.document("b", "12/2020/ND-CP", ["Điều 3. Tiếp nhận", TARGET])
        edges, _ = self.build(rows)
        graph = SimpleNamespace(nodes=self.nodes, incident={'b': edges})
        digest = self.nodes['b']['version']['snapshot_sha256']
        bindings = {'v1': {'content_sha256': digest}}
        item = dict(amendment_id='a1', applicability='APPLIES', target_locator='Điều 3 / khoản 1',
                    instruction=dict(document_id='s', source_refs=['block:1'], quote='Sửa khoản 1'), evidence=[])
        report = {'results': [dict(amendment=item, text_diff={'changes':[{'old_text':TARGET}]})]}
        reviews = dependency_reviews(graph, self.nodes['b']['number'], report, bindings)
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0]['status'], 'NEEDS_REVIEW')
        self.assertEqual(reviews[0]['related_document_id'], 'a')
        item['target_locator'] = 'Điều 4 / khoản 1'
        self.assertEqual(dependency_reviews(graph, self.nodes['b']['number'], report, bindings), [])
        item['target_locator'] = 'Điều 3 / khoản 1'
        bindings['v1']['content_sha256'] = 'different'
        self.assertEqual(dependency_reviews(graph, self.nodes['b']['number'], report, bindings), [])

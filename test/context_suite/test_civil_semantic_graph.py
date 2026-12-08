import unittest

from backend.app.context.civil_semantic_graph import classify_provision, extract_block, extract_attributes, relate, verify_change


class CivilSemanticGraphTests(unittest.TestCase):
    def test_semantic_labels_keep_offsets_and_handle_negation(self):
        text = "Không phải nộp hồ sơ, không có quyền chuyển nhượng. Người yêu cầu phải đăng ký nếu thay đổi, trừ trường hợp luật có quy định khác."
        labels = {r['code']: r for r in classify_provision(text, 7)}
        self.assertEqual(set(labels), {'DUTY', 'CONDITION', 'EXCEPTION'})
        self.assertEqual(labels['DUTY']['start'], 7 + text.index('phải đăng ký'))
        for label in labels.values():
            self.assertEqual(text[label['start']-7:label['end']-7], label['value'])
        self.assertEqual(classify_provision("Trừ trường hợp luật khác quy định.")[0]['code'], 'EXCEPTION')
        self.assertEqual(classify_provision("Nội dung chưa được xác định."), [])

    def test_semantic_only_provision_is_retained(self):
        text = "Nghiêm cấm chuyển giao."
        tree = {"source_blocks": [{"source_ref":"block:1", "kind":"PARAGRAPH", "text":text}],
                "articles": [{"kind":"ARTICLE", "label":"1", "segments":[], "children":[
                    {"kind":"CLAUSE", "label":"1", "children":[], "segments":[
                        {"source_ref":"block:1", "start":0, "end":len(text)}]}]}]}
        row, = extract_attributes(tree, 'doc')
        self.assertTrue(all(v['status']=='NOT_FOUND' for v in row['values'].values()))
        self.assertEqual(row['semantic_labels'][0]['code'], 'PROHIBITION')

    def test_extended_civil_vocabulary_keeps_source_offsets(self):
        cases = [
            ("Người thừa kế có quyền phân chia di sản.", "Người thừa kế", "di sản", "phân chia di sản"),
            ("Bên thuê phải thực hiện hợp đồng thuê.", "Bên thuê", "hợp đồng thuê", "thực hiện hợp đồng"),
            ("Người tiêu dùng có quyền yêu cầu bồi thường thiệt hại.", "Người tiêu dùng", None, "bồi thường thiệt hại"),
        ]
        for text, actor, obj, activity in cases:
            with self.subTest(text=text):
                attrs = extract_block(text, 9)
                self.assertEqual(attrs["actor"]["value"], actor)
                self.assertEqual(attrs["activity"]["value"], activity)
                if obj: self.assertEqual(attrs["object"]["value"], obj)
                for value in attrs.values():
                    if value["status"] == "FOUND":
                        self.assertEqual(text[value["start"]-9:value["end"]-9], value["value"])
        self.assertEqual(extract_block("Người thừa kế không có quyền chuyển nhượng.")["right_or_duty"]["status"], "NOT_FOUND")

    def test_source_spans_and_absent_fields(self):
        text = "Người yêu cầu phải nộp hồ sơ nếu có thay đổi, trừ trường hợp luật có quy định khác."
        attrs = extract_block(text)
        self.assertEqual(attrs["actor"]["value"], "Người yêu cầu")
        self.assertEqual(attrs["modality"]["value"], "phải")
        self.assertEqual(attrs["activity"]["value"], "nộp hồ sơ")
        self.assertTrue(attrs["right_or_duty"]["value"].startswith("phải nộp hồ sơ"))
        self.assertEqual(attrs["condition"]["value"], "nếu có thay đổi")
        self.assertIsNone(attrs["territory"]["value"])
        self.assertEqual(attrs["territory"]["status"], "NOT_FOUND")
        for value in attrs.values():
            if value["value"] is not None:
                self.assertEqual(text[value["start"]:value["end"]], value["value"])

    def test_negated_modalities_do_not_become_positive_attributes(self):
        attrs = extract_block("Không có quyền chuyển nhượng. Không phải nộp.")
        self.assertEqual(attrs["modality"]["status"], "NOT_FOUND")
        self.assertEqual(attrs["right_or_duty"]["status"], "NOT_FOUND")

        attrs = extract_block("Không có quyền chuyển nhượng. Không phải nộp. Phải đăng ký.")
        self.assertEqual(attrs["modality"]["value"], "Phải")
        self.assertEqual(attrs["right_or_duty"]["value"], "Phải đăng ký")

        attrs = extract_block("Không được chuyển nhượng.")
        self.assertEqual(attrs["modality"]["value"], "Không được")

    def test_amendment_payload_is_not_an_active_rule(self):
        tree = {"source_blocks": [{"source_ref": "block:1", "kind": "PARAGRAPH",
                                   "text": "Người yêu cầu phải nộp hồ sơ."}],
                "articles": [{"kind": "ARTICLE", "label": "1", "segments": [], "children": [
                    {"kind": "QUOTATION", "label": None, "segments": [
                        {"source_ref": "block:1", "start": 0, "end": 29}], "children": []}]}]}
        self.assertEqual(list(extract_attributes(tree, "test")), [])

    def test_unrelated_change_does_not_confirm_impact(self):
        edge = {"type": "SEMANTIC", "status": "SUPPORTED", "source": {"article": "6", "document_id": "a"}}
        change = {"kind": "RENAME_ONLY", "target_id": "a", "article": "10",
                  "evidence": {"quote": "Đổi tên cơ quan tại Điều 10"}}
        self.assertEqual(verify_change(edge, change)["status"], "NO_IMPACT_SHOWN")
        change["article"] = "6"
        self.assertEqual(verify_change(edge, change)["status"], "NEEDS_REVIEW")

    def test_same_number_needs_a_grounded_provision(self):
        documents = [{"number": "99/2022/NĐ-CP", "attributes": []},
                     {"number": "21/2021/NĐ-CP", "attributes": []}]
        self.assertEqual(relate(documents), [])


class CivilSemanticCliTests(unittest.TestCase):
    def test_long_path_is_scanned_and_unstructured_candidates_stay_review_only(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from docx import Document
        import json
        from backend.civil_semantic_cli import run, filesystem_path
        with TemporaryDirectory() as temp:
            corpus = filesystem_path(Path(temp) / ("a" * 90) / ("b" * 90) / ("c" * 90))
            corpus.mkdir(parents=True)
            document = Document()
            text = "Người thừa kế có quyền phân chia di sản."
            document.add_paragraph(text)
            document.save(str(corpus / "review.docx"))
            output = Path(temp) / "result"
            catalog = Path(temp) / "catalog.csv"
            catalog.write_text("id,so_ky_hieu,download_status,download_path\n123,1/2025/NĐ-CP,success,review.docx\n", encoding="utf-8")
            stats, _ = run(corpus, catalog, output)
            self.assertEqual(stats["metadata_status_counts"], {"MATCHED": 1})
            self.assertEqual(stats["files"], 1)
            self.assertEqual(stats["files_passed"], 0)
            self.assertEqual(stats["edges"], 0)
            candidates = json.loads((output / "review-candidates.json").read_text(encoding="utf-8"))
            self.assertEqual(candidates[0]["status"], "NEEDS_REVIEW")
            self.assertEqual(candidates[0]["region"], "BEFORE_BODY")
            for candidate in candidates:
                for value in candidate["values"].values():
                    self.assertEqual(text[value["start"]:value["end"]], value["value"])
            (corpus / "review.docx").unlink()
            corpus.rmdir()
            corpus.parent.rmdir()
            corpus.parent.parent.rmdir()


    def test_web_checks_both_edges_independently_and_keeps_direct_edges(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from backend.app.context.document_graph_view import DocumentGraphView
        from backend.civil_semantic_cli import DATA, DEFAULT_FIXTURE, ROOT, run

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            run(DATA / "lightrag", DATA / "ung_vien_dan_su.csv", folder / "cases", DEFAULT_FIXTURE)
            cases = folder / "cases/cases.json"
            fixture = json.loads(DEFAULT_FIXTURE.read_text(encoding="utf-8"))
            nodes = [dict(id="dataset:" + r["id"], number=r["number"], full_text_status="AVAILABLE",
                          source={"path": (DATA / "lightrag" / r["path"]).relative_to(ROOT).as_posix()},
                          version={"snapshot_sha256": r["sha256"]}) for r in fixture["documents"]]
            direct = dict(id="direct", source_id=nodes[0]["id"], target_id=nodes[2]["id"], relation="CITES")
            path = folder / "graph.json"
            path.write_text(json.dumps(dict(nodes=nodes, edges=[direct])), encoding="utf-8")
            graph = DocumentGraphView(path, semantic_path=cases, root=ROOT)
            self.assertEqual(graph.semantic_review, [])
            semantic, mortgage, original = graph.selection(nodes[0]["id"], 0, 12)["edges"]
            self.assertEqual(graph.summary["semantic_edge_count"], 2)
            self.assertEqual(mortgage["id"], "semantic:BLDS-319")
            self.assertEqual([(end["document_id"], end["article"]) for end in mortgage["evidence"]],
                             [("dataset:159372", "6"), ("dataset:95942", "319")])
            self.assertEqual(semantic["id"], "semantic:RG-04")
            self.assertEqual([r["source_refs"] for r in semantic["evidence"]], [["block:60"], ["block:121"]])
            self.assertEqual(original, direct)
            self.assertEqual(graph.selection(nodes[0]["id"], 0, 12, relations={"CITES"})["edges"], [direct])

            for altered, expected in (
                ([nodes[0], nodes[2]], "NODE_MISSING"),
                ([nodes[0], {**nodes[1], "version": {"snapshot_sha256": "wrong"}}, nodes[2]], "SNAPSHOT_MISMATCH"),
            ):
                path.write_text(json.dumps(dict(nodes=altered, edges=[direct])), encoding="utf-8")
                graph = DocumentGraphView(path, semantic_path=cases, root=ROOT)
                self.assertEqual(graph.edges, [mortgage, direct])
                self.assertEqual(graph.semantic_review, [f"RG-04 · target: {expected}"])
            path.write_text(json.dumps(dict(nodes=nodes, edges=[direct])), encoding="utf-8")
            case_results = json.loads(cases.read_text(encoding="utf-8"))
            cases.write_text(json.dumps(case_results + [case_results[0]]), encoding="utf-8")
            self.assertEqual(DocumentGraphView(path, semantic_path=cases, root=ROOT).edges,
                             [semantic, mortgage, direct])
            conflicting = {**case_results[0], "passed": False}
            cases.write_text(json.dumps(case_results + [conflicting]), encoding="utf-8")
            view = DocumentGraphView(path, semantic_path=cases, root=ROOT)
            self.assertEqual(view.edges, [mortgage, direct])
            self.assertEqual(view.semantic_review, ["RG-04: CONFLICTING_RESULTS"])

    def test_grounded_count_excludes_semantic_labels_without_an_attribute(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from docx import Document

        from backend.civil_semantic_cli import scan

        with TemporaryDirectory() as temp:
            path = Path(temp) / "labels.docx"
            docx = Document()
            docx.add_paragraph("Điều 1. Nội dung")
            docx.add_paragraph("1. Nghiêm cấm chuyển giao.")
            docx.save(path)
            node, rows = scan(path, path.name, [])
        self.assertEqual(node["status"], "NO_GROUNDED_ATTRIBUTES")
        self.assertEqual(node["reason"], "NO_ATTRIBUTE_PATTERN_MATCH")
        self.assertEqual(rows[0]["semantic_labels"][0]["code"], "PROHIBITION")

    def test_corpus_nd99_grounds_the_registration_event_in_its_own_version(self):
        from backend.civil_semantic_cli import DATA, scan

        path = DATA / "lightrag" / "99_2022_NĐ-CP-159372.docx"
        _, rows = scan(path, path.name, [{"id": "159372", "so_ky_hieu": "99/2022/NĐ-CP"}])
        role, = [row["values"]["semantic_role"] for row in rows if "semantic_role" in row["values"]]
        self.assertTrue(role["value"].endswith("ghi, cập nhật nội dung đăng ký vào Sổ địa chính"))

    def test_relation_status_records_why_a_grounded_file_cannot_be_linked(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from docx import Document

        from backend.civil_semantic_cli import run

        with TemporaryDirectory() as temp:
            root = Path(temp)
            corpus = root / "corpus"
            corpus.mkdir()
            docx = Document()
            docx.add_paragraph("Điều 1. Nội dung")
            docx.add_paragraph("1. Người yêu cầu phải nộp hồ sơ.")
            for name in ("known.docx", "unknown.docx"):
                docx.save(corpus / name)
            catalog = root / "catalog.csv"
            catalog.write_text(
                "id,so_ky_hieu,download_status,download_path\n"
                "123,1/2026/NĐ-CP,success,known.docx\n",
                encoding="utf-8",
            )
            output = root / "results"
            stats, _ = run(corpus, catalog, output)
            nodes = {node["path"]: node for node in json.loads((output / "nodes.json").read_text(encoding="utf-8"))}
            relations = json.loads((output / "relations.json").read_text(encoding="utf-8"))

        self.assertEqual(stats["files_passed"], 2)
        self.assertEqual(nodes["known.docx"]["relation_status"], "NO_RELATION_FOUND")
        self.assertEqual(nodes["unknown.docx"]["relation_status"], "INSUFFICIENT_DATA")
        self.assertEqual(nodes["unknown.docx"]["relation_reason"], "DOCUMENT_NUMBER_UNRESOLVED")
        self.assertEqual(relations["corpus_snapshot_sha256"], stats["corpus_snapshot_sha256"])

    def test_pinned_HCI_cases_reopen_both_endpoints(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from backend.civil_semantic_cli import DATA, DEFAULT_FIXTURE, run

        with TemporaryDirectory() as temp:
            _, cases = run(DATA / "lightrag", DATA / "ung_vien_dan_su.csv",
                           Path(temp) / "results", DEFAULT_FIXTURE)
        self.assertEqual({item["case"]: item["passed"] for item in cases},
                         {"RG-04": True, "RG-05": True, "RG-06": True, "BLDS-319": True})
        impact = next(item["impact"] for item in cases if item["case"] == "RG-06")
        self.assertEqual(impact["status"], "NO_IMPACT_SHOWN")

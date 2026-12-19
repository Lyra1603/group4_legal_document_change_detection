import unittest

from backend.app.context.civil_semantic_graph import classify_provision, extract_block, extract_attributes, provision_fragments, relate, verify_change


class CivilSemanticGraphTests(unittest.TestCase):
    def test_semantic_labels_keep_offsets_and_handle_negation(self):
        text = "Không phải nộp hồ sơ, không có quyền chuyển nhượng. Người yêu cầu phải đăng ký nếu thay đổi, trừ trường hợp luật có quy định khác."
        labels = {r['code']: r for fragment, start, _ in provision_fragments(text, 7)
                  for r in classify_provision(fragment, start)}
        self.assertEqual(set(labels), {'NEEDS_REVIEW', 'DUTY', 'CONDITION', 'EXCEPTION'})
        self.assertEqual(labels['DUTY']['start'], 7 + text.index('phải đăng ký'))
        for label in labels.values():
            self.assertEqual(text[label['start']-7:label['end']-7], label['value'])
        self.assertEqual(classify_provision("Trừ trường hợp luật khác quy định.")[0]['code'], 'EXCEPTION')
        self.assertEqual(classify_provision("Nội dung chưa được xác định."), [])

    def test_semantic_only_provision_is_retained(self):
        text = "Thuật ngữ được hiểu là nội dung sau đây."
        tree = {"source_blocks": [{"source_ref":"block:1", "kind":"PARAGRAPH", "text":text}],
                "articles": [{"kind":"ARTICLE", "label":"1", "segments":[], "children":[
                    {"kind":"CLAUSE", "label":"1", "children":[], "segments":[
                        {"source_ref":"block:1", "start":0, "end":len(text)}]}]}]}
        row, = extract_attributes(tree, 'doc')
        self.assertTrue(all(v['status']=='NOT_FOUND' for v in row['values'].values()))
        self.assertEqual(row['semantic_labels'][0]['code'], 'DEFINITION')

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
        self.assertEqual(extract_block("Người thừa kế không có quyền chuyển nhượng.")["right_or_duty"]["value"],
                         "không có quyền chuyển nhượng")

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
        text = "Không có quyền chuyển nhượng. Không phải nộp. Phải đăng ký."
        spans = list(provision_fragments(text))
        self.assertEqual([extract_block(quote, start)["modality"]["value"]
                          for quote, start, _ in spans], ["Không có quyền", "Không phải", "Phải"])
        unresolved = extract_block("Không có quyền chuyển nhượng, không phải nộp.")
        self.assertEqual(unresolved["modality"]["status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(unresolved["right_or_duty"]["reason"], "MULTIPLE_UNRESOLVED_PREDICATES")
        actor = extract_block("Người phải thi hành án có nghĩa vụ cung cấp thông tin.")
        self.assertEqual(actor["modality"]["value"], "có nghĩa vụ")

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
    def test_api_reopens_attributes_against_the_verified_snapshot(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from fastapi.testclient import TestClient
        from backend.app.context.document_graph import CATALOG_PATH, CORPUS_DIR
        from backend.civil_semantic_cli import run
        from backend.shared_demo import create_app
        from test.ci.snapshot_pilot import prepare

        with TemporaryDirectory() as temporary:
            pilot = Path(temporary) / 'pilot'
            prepare(pilot)
            root = pilot / 'sample-repo'
            results = pilot / 'knowledge'
            run(root / CORPUS_DIR, root / CATALOG_PATH, results)
            app = create_app(settings={}, runtime=pilot / 'runtime', snapshot_root=root,
                             document_graph_path=pilot / 'document-graph.json', knowledge_results=results)
            with TestClient(app) as client:
                endpoint = '/api/demo/document-graph/attributes'
                response = client.get(endpoint, params={'node_id': 'dataset:159372', 'limit': 2})
                self.assertEqual(response.status_code, 200, response.text)
                payload = response.json()
                self.assertEqual(payload['status'], 'EXTRACTED')
                self.assertEqual(len(payload['items']), 2)
                self.assertGreater(payload['total'], 2)
                self.assertTrue(all(row['document_id'] == 'dataset:159372'
                                    and row['source_ref'].startswith('block:') and row['quote']
                                    for row in payload['items']))
                self.assertEqual(client.get(endpoint, params={'node_id': 'missing'}).status_code, 404)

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
            docx.add_paragraph("1. Thuật ngữ được hiểu là nội dung sau đây.")
            docx.save(path)
            node, rows = scan(path, path.name, [])
        self.assertEqual(node["status"], "NO_GROUNDED_ATTRIBUTES")
        self.assertEqual(node["reason"], "NO_ATTRIBUTE_PATTERN_MATCH")
        self.assertEqual(rows[0]["semantic_labels"][0]["code"], "DEFINITION")

    def test_corpus_nd99_grounds_the_registration_event_in_its_own_version(self):
        from backend.civil_semantic_cli import DATA, scan

        path = DATA / "lightrag" / "99_2022_NĐ-CP-159372.docx"
        _, rows = scan(path, path.name, [{"id": "159372", "so_ky_hieu": "99/2022/NĐ-CP"}])
        role, = [row["values"]["semantic_role"] for row in rows if "semantic_role" in row["values"]]
        self.assertTrue(role["value"].endswith("ghi, cập nhật nội dung đăng ký vào Sổ địa chính"))

    def test_corpus_matches_only_the_registration_branch_of_a_combined_provision(self):
        from backend.app.change_analysis.text_diff import compute_text_diff
        from backend.civil_semantic_cli import DATA, scan

        documents = []
        for filename, identifier, number in [
            ("99_2022_NĐ-CP-159372.docx", "159372", "99/2022/NĐ-CP"),
            ("91_2015_QH13-95942.docx", "95942", "91/2015/QH13"),
        ]:
            node, rows = scan(DATA / "lightrag" / filename, filename,
                              [{"id": identifier, "so_ky_hieu": number}])
            documents.append({**node, "attributes": rows})

        edge, = [row for row in relate(documents) if row["target"]["article"] == "297"]
        self.assertEqual((edge["status"], edge["impact_status"]), ("SUPPORTED", "NOT_ASSESSED"))
        target = edge["target"]
        role = target["values"]["semantic_role"]
        self.assertEqual(role["code"], "uses_registration_time_alternative")
        self.assertEqual(target["quote"][role["start"] - target["start"]:role["end"] - target["start"]],
                         role["value"])
        self.assertTrue(role["value"].endswith("từ khi đăng ký biện pháp bảo đảm"))
        self.assertIn("nắm giữ hoặc chiếm giữ", target["quote"])
        self.assertNotIn("nắm giữ", role["value"])
        item = {"amendment_id": "s:amendment_1", "before_text": target["quote"],
                "after_text": target["quote"].replace("nắm giữ hoặc chiếm giữ", "nắm giữ")}
        result = verify_change(edge, {**item, "target_id": target["document_id"],
                                      "target_version_sha256": target["version_sha256"],
                                      "article": "297", "clause": "1",
                                      "text_diff": compute_text_diff(item)})
        self.assertEqual(result["status"], "NO_IMPACT_SHOWN")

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

    def test_pinned_reference_cases_reopen_both_endpoints(self):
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


class ImpactFromTextDiffTests(unittest.TestCase):
    """The edge plus a Text Diff decides whether the change touches the wording."""

    SET_EVENT = ("Thời điểm có hiệu lực của đăng ký đối với quyền sử dụng đất, tài sản gắn liền "
                 "với đất là thời điểm cơ quan đăng ký ghi, cập nhật nội dung đăng ký vào "
                 "Sổ địa chính")
    BEFORE = f"a) {SET_EVENT}; đối với tàu bay là thời điểm cơ quan đăng ký ghi vào Sổ đăng bạ tàu bay Việt Nam;"

    def edge(self):
        return {
            "id": "LAND_SECURITY_REGISTRATION_TIME:v1:b", "type": "SEMANTIC",
            "rule_id": "LAND_SECURITY_REGISTRATION_TIME", "status": "SUPPORTED",
            "scope": {"asset": "quyền sử dụng đất"},
            "source": {"document_id": "dataset:159372", "number": "99/2022/NĐ-CP",
                       "article": "6", "clause": "1", "point": "a", "source_ref": "block:60",
                       "version_sha256": "sha-v1", "quote": self.BEFORE,
                       "values": {"semantic_role": {"value": self.SET_EVENT,
                                                    "code": "sets_registration_time"}}},
            "target": {"document_id": "dataset:147004", "number": "21/2021/NĐ-CP",
                       "article": "23", "clause": "2", "source_ref": "block:121",
                       "version_sha256": "sha-b", "quote": "thời điểm đăng ký tại cơ quan có thẩm quyền"},
        }

    def change(self, after, **extra):
        from backend.app.change_analysis.text_diff import compute_text_diff
        item = {"amendment_id": "s:amendment_1", "before_text": self.BEFORE, "after_text": after}
        return {"target_id": "dataset:159372", "target_version_sha256": "sha-v1",
                "article": "6", "clause": "1", "point": "a", **item,
                "text_diff": compute_text_diff(item), **extra}

    def test_change_inside_the_grounded_wording_is_a_potential_impact(self):
        after = self.BEFORE.replace("ghi, cập nhật nội dung đăng ký vào Sổ địa chính",
                                    "cập nhật nội dung đăng ký vào Cơ sở dữ liệu", 1)
        result = verify_change(self.edge(), self.change(after))
        self.assertEqual(result["status"], "POTENTIALLY_AFFECTED")
        self.assertIn("Cơ sở dữ liệu", result["role_after"]["quote"])
        self.assertIn("Sổ địa chính", result["role_before"]["quote"])
        self.assertTrue(result["changed_regions"])
        self.assertEqual(result["related_provision"]["number"], "21/2021/NĐ-CP")
        self.assertEqual(result["related_provision"]["clause"], "2")
        self.assertTrue(result["limits"])
        for region in result["changed_regions"]:
            self.assertEqual(self.BEFORE[region["old_start"]:region["old_end"]], region["old_text"])

    def test_change_outside_the_grounded_wording_shows_no_impact(self):
        after = self.BEFORE.replace("Sổ đăng bạ tàu bay Việt Nam", "Sổ đăng bạ tàu bay", 1)
        result = verify_change(self.edge(), self.change(after))
        self.assertEqual(result["status"], "NO_IMPACT_SHOWN")
        self.assertEqual(result["changed_regions"], [])

    def test_insertion_at_the_edge_of_the_wording_is_counted_and_reviewed(self):
        """The rule still reads its own wording, so it reports what it cannot settle."""
        after = self.BEFORE.replace("Sổ địa chính", "Sổ địa chính điện tử", 1)
        result = verify_change(self.edge(), self.change(after))
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("giữ nguyên", result["reason"])
        self.assertTrue(result["changed_regions"])

    def test_unreadable_new_wording_stays_under_review(self):
        after = "a) Thời điểm có hiệu lực của đăng ký được xác định theo quy định của Bộ trưởng."
        result = verify_change(self.edge(), self.change(after))
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertNotIn("role_after", result)

    def test_ambiguous_wording_is_not_resolved(self):
        edge = self.edge()
        doubled = f"{self.BEFORE} {self.SET_EVENT}."
        edge["source"]["quote"] = doubled
        change = self.change(doubled)
        change["before_text"] = doubled
        change["after_text"] = doubled.replace("Sổ địa chính", "Cơ sở dữ liệu")
        from backend.app.change_analysis.text_diff import compute_text_diff
        change["text_diff"] = compute_text_diff(change)
        result = verify_change(edge, change)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("duy nhất", result["reason"])

    def test_another_article_of_the_same_document_shows_no_impact(self):
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change["article"] = "10"
        result = verify_change(self.edge(), change)
        self.assertEqual(result["status"], "NO_IMPACT_SHOWN")
        self.assertIn("Điều 10", result["reason"])

    def test_a_neighbouring_point_with_the_same_wording_shows_no_impact(self):
        """Điểm b repeats the wording of điểm a, so only the locator separates them."""
        point_b = self.BEFORE.replace("a) ", "b) ", 1)
        change = self.change(point_b.replace("ghi, cập nhật nội dung đăng ký vào Sổ địa chính",
                                             "cập nhật nội dung đăng ký vào Cơ sở dữ liệu", 1))
        change["before_text"] = point_b
        change["point"] = "b"
        from backend.app.change_analysis.text_diff import compute_text_diff
        change["text_diff"] = compute_text_diff(change)
        result = verify_change(self.edge(), change)
        self.assertEqual(result["status"], "NO_IMPACT_SHOWN")
        self.assertIn("điểm b", result["reason"])

    def test_a_stated_whole_article_reaches_the_point_inside_it(self):
        """S nêu rõ sửa cả Điều 6: điểm a nằm trong Điều đó vẫn được xét."""
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change.update(applicability="APPLIES", operation="AMEND", clause=None, point=None)
        self.assertEqual(verify_change(self.edge(), change)["status"], "POTENTIALLY_AFFECTED")

    def test_an_unresolved_scope_stays_under_review(self):
        """Cùng một locator trống, nhưng vì chưa phân giải được thì phải rà soát."""
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change.update(applicability="UNRESOLVED", operation="UNRESOLVED", clause=None, point=None)
        result = verify_change(self.edge(), change)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("phạm vi chỉ dẫn", result["reason"])

    def test_a_compound_instruction_stays_under_review(self):
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change["review_codes"] = ["UNSUPPORTED_COMPOUND_INSTRUCTION"]
        result = verify_change(self.edge(), change)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("UNSUPPORTED_COMPOUND_INSTRUCTION", result["reason"])

    def test_an_instruction_without_a_locator_stays_under_review(self):
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change.update(article=None, clause=None, point=None)
        self.assertEqual(verify_change(self.edge(), change)["status"], "NEEDS_REVIEW")

    def test_amending_the_whole_clause_still_reaches_the_point(self):
        """The instruction states no điểm, so the clause can carry điểm a with it."""
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change["point"] = None
        self.assertEqual(verify_change(self.edge(), change)["status"], "POTENTIALLY_AFFECTED")

    def test_another_clause_of_the_same_article_shows_no_impact(self):
        change = self.change(self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu"))
        change["clause"] = "2"
        result = verify_change(self.edge(), change)
        self.assertEqual(result["status"], "NO_IMPACT_SHOWN")
        self.assertIn("khoản 2", result["reason"])

    def test_a_rejected_edge_never_yields_an_impact(self):
        edge = self.edge()
        edge["status"] = "REJECTED"
        after = self.BEFORE.replace("Sổ địa chính", "Cơ sở dữ liệu")
        self.assertEqual(verify_change(edge, self.change(after))["status"], "NEEDS_REVIEW")

    USE_EVENT = ("thời điểm đăng ký tại cơ quan có thẩm quyền theo quy định của pháp luật "
                 "liên quan là thời điểm biện pháp bảo đảm phát sinh hiệu lực đối kháng "
                 "với người thứ ba")
    USE_BEFORE = f"2. Trường hợp biện pháp bảo đảm phải đăng ký thì {USE_EVENT}."

    def two_way_edge(self):
        """Cùng một cạnh, nhưng đầu kia cũng có vai trò ngữ nghĩa của riêng nó."""
        edge = self.edge()
        edge["target"].update(quote=self.USE_BEFORE, values={
            "semantic_role": {"value": self.USE_EVENT, "code": "uses_registration_time"}})
        return edge

    def use_change(self, after, **extra):
        from backend.app.change_analysis.text_diff import compute_text_diff
        item = {"amendment_id": "s:amendment_1", "before_text": self.USE_BEFORE, "after_text": after}
        return {"target_id": "dataset:147004", "target_version_sha256": "sha-b",
                "article": "23", "clause": "2", **item,
                "text_diff": compute_text_diff(item), **extra}

    def test_a_change_on_the_using_side_is_a_reference_to_compare(self):
        """Tra cứu được từ cả hai đầu, nhưng chiều này chưa có bằng chứng tác động."""
        after = self.USE_BEFORE.replace(" theo quy định của pháp luật liên quan", "", 1)
        result = verify_change(self.two_way_edge(), self.use_change(after))
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("căn cứ", result["reason"])
        self.assertEqual(result["amended_provision"]["number"], "21/2021/NĐ-CP")
        self.assertEqual(result["related_provision"]["number"], "99/2022/NĐ-CP")
        self.assertEqual(result["related_provision"]["point"], "a")
        self.assertTrue(result["changed_regions"])

    def test_the_same_change_on_the_setting_side_stays_a_potential_impact(self):
        after = self.BEFORE.replace("ghi, cập nhật nội dung đăng ký vào Sổ địa chính",
                                    "cập nhật nội dung đăng ký vào Cơ sở dữ liệu", 1)
        result = verify_change(self.two_way_edge(), self.change(after))
        self.assertEqual(result["status"], "POTENTIALLY_AFFECTED")
        self.assertEqual(result["amended_provision"]["number"], "99/2022/NĐ-CP")

    def test_a_change_elsewhere_in_the_other_endpoint_shows_no_impact(self):
        after = self.USE_BEFORE.replace("phải đăng ký", "phải đăng ký theo thỏa thuận", 1)
        result = verify_change(self.two_way_edge(), self.use_change(after))
        self.assertEqual(result["status"], "NO_IMPACT_SHOWN")
        self.assertEqual(result["amended_provision"]["number"], "21/2021/NĐ-CP")

    def test_a_document_on_neither_endpoint_is_not_linked(self):
        change = self.use_change(self.USE_BEFORE, target_id="dataset:000000")
        result = verify_change(self.two_way_edge(), change)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual(result["reason"], "Chưa xác minh được liên kết với đích sửa.")

    def test_without_a_text_diff_the_check_stays_as_before(self):
        change = {"target_id": "dataset:159372", "target_version_sha256": "sha-v1",
                  "kind": "RENAME_ONLY", "article": "6", "evidence": {"quote": "Đổi tên cơ quan"}}
        result = verify_change(self.edge(), change)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual(result["reason"], "Cần đối chiếu trước/sau trong phạm vi cạnh.")

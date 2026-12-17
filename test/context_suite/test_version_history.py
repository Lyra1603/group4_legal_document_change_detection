"""The version chain is read from the corpus graph and never claims more than it shows."""
from pathlib import Path
import json
import unittest

from backend.app.context.version_history import (
    VersionHistory, check_versions, describe_v1, reference_date, version_warnings)

ROOT = Path(__file__).resolve().parents[2]


def document(node_id, number, effective="01/01/2014", path=None):
    return {"id": node_id, "dataset_id": node_id.split(":")[1], "number": number,
            "title": f"Văn bản {number}", "full_text_status": "FULL_TEXT",
            "source": {"path": path or f"data/corpus/{node_id.split(':')[1]}.docx"},
            "version": {"snapshot_sha256": "sha", "issued_date_reported": effective,
                        "effective_date_reported": effective, "legal_version_verified": False}}


def edge(source_id, target_id, relation="AMENDS", scope=("Điều 6",), ref="block:5",
         resolution="MATCHED_CATALOG_NUMBER"):
    return {"id": f"edge:{source_id}->{target_id}:{relation}:{ref}", "source_id": source_id,
            "target_id": target_id, "relation": relation, "target_resolution": resolution,
            "scope": list(scope), "basis": "EXPLICIT_TEXT", "legal_version_verified": False,
            "evidence": [{"document_id": source_id, "source_refs": [ref],
                          "quote": f"Sửa đổi {', '.join(scope)}"}]}


def graph(nodes, edges):
    return VersionHistory({node["id"]: node for node in nodes}, edges)


def target(number, candidates=(("1", "…ItemID=1"),)):
    return {"document_number": number, "status": "AUTO_MATCH",
            "candidates": [{"id": f"hash-{item}", "filename": f"{item}.docx", "source": source}
                           for item, source in candidates],
            "instructions": [{"document_id": "s", "source_refs": ["block:4"], "quote": "Sửa đổi"}]}


def lookup(targets):
    return {"targets": list(targets), "unresolved": [],
            "amendment_document": {"filename": "s.docx", "document_date": "2020-01-01"}}


class ChainTests(unittest.TestCase):
    def test_instructions_of_one_amending_document_are_grouped_under_it(self):
        history = graph([document("dataset:1", "05/2011/TT-BTP"), document("dataset:2", "08/2014/TT-BTP")],
                        [edge("dataset:2", "dataset:1", ref="block:5"),
                         edge("dataset:2", "dataset:1", relation="SUPPLEMENTS", ref="block:7")])
        rows = history.amendments("dataset:1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["instruction_count"], 2)
        self.assertEqual(rows[0]["relations"], ["AMENDS", "SUPPLEMENTS"])
        self.assertEqual(rows[0]["instructions"][0]["evidence"]["source_refs"], ["block:5"])

    def test_an_amending_document_outside_the_corpus_is_not_chained(self):
        history = graph([document("dataset:1", "05/2011/TT-BTP")],
                        [edge("dataset:1", "number:16/CP", resolution="OUTSIDE_CATALOG")])
        self.assertEqual(history.amendments("dataset:1"), [])
        self.assertEqual(history.amendments("number:16/CP"), [])

    def test_the_chain_is_ordered_by_effective_date(self):
        history = graph([document("dataset:1", "05/2011/TT-BTP"),
                         document("dataset:2", "08/2014/TT-BTP", "15/04/2014"),
                         document("dataset:3", "11/2015/TT-BTP", "15/10/2015")],
                        [edge("dataset:3", "dataset:1"), edge("dataset:2", "dataset:1")])
        self.assertEqual([row["document_number"] for row in history.amendments("dataset:1")],
                         ["08/2014/TT-BTP", "11/2015/TT-BTP"])


class AsOfTests(unittest.TestCase):
    def check(self, nodes, edges, targets, date="2020-01-01", number=None):
        report = lookup(targets)
        return check_versions(graph(nodes, edges), report, date, number)

    def test_a_document_with_no_amendment_before_s_is_current(self):
        result = self.check([document("dataset:1", "05/2011/TT-BTP")], [], [target("05/2011/TT-BTP")])
        self.assertEqual(result["status"], "CURRENT_AT_S")
        self.assertEqual(result["targets"][0]["status"], "CURRENT_AT_S")
        self.assertEqual(version_warnings(result), [])

    def test_an_amendment_in_force_before_s_puts_the_target_under_review(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "11/2015/TT-BTP", "15/10/2015")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1")], [target("05/2011/TT-BTP")])
        first = result["targets"][0]
        self.assertEqual(first["status"], "AMENDED_BEFORE_S")
        self.assertEqual([row["document_number"] for row in first["amendments_before"]],
                         ["11/2015/TT-BTP"])
        self.assertIn("chưa hợp nhất", first["reason"])
        self.assertEqual([code for code, _ in version_warnings(result)], ["S_VERSION_NEEDS_REVIEW"])

    def test_an_amendment_in_force_after_s_is_listed_but_does_not_change_the_state(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "11/2025/TT-BTP", "15/10/2025")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1")], [target("05/2011/TT-BTP")])
        first = result["targets"][0]
        self.assertEqual(first["status"], "CURRENT_AT_S")
        self.assertEqual([row["document_number"] for row in first["amendments_after"]],
                         ["11/2025/TT-BTP"])

    def test_a_repeal_before_s_is_reported_as_a_repeal(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "11/2015/TT-BTP", "15/10/2015")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1", relation="REPEALS")],
                            [target("05/2011/TT-BTP")])
        self.assertEqual(result["targets"][0]["status"], "REPEALED_BEFORE_S")

    def test_s_itself_is_not_counted_as_a_previous_amendment(self):
        """Chính S thường đã nằm trong kho; không được coi S là sửa đổi trước đó."""
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "08/2014/TT-BTP", "15/04/2014")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1")], [target("05/2011/TT-BTP")],
                            number="08/2014/TT-BTP")
        self.assertEqual(result["targets"][0]["status"], "CURRENT_AT_S")
        self.assertEqual(result["targets"][0]["amendments_before"], [])

    def test_a_document_effective_on_the_moment_itself_is_kept_for_review(self):
        """Cùng ngày với mốc thì chưa rõ thứ tự áp dụng, và có thể chính là S."""
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "08/2014/TT-BTP", "15/04/2014")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1")], [target("05/2011/TT-BTP")],
                            date="2014-04-15")
        first = result["targets"][0]
        self.assertEqual(first["status"], "NEEDS_REVIEW")
        self.assertEqual([row["document_number"] for row in first["amendments_same_day"]],
                         ["08/2014/TT-BTP"])
        self.assertEqual(first["amendments_before"], [])
        self.assertIn("chưa loại trừ được chính S", first["reason"])
        self.assertFalse(result["amendment_identified"])

    def test_a_same_day_document_is_named_without_the_s_caveat_once_s_is_identified(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "11/2014/TT-BTP", "15/04/2014")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1")], [target("05/2011/TT-BTP")],
                            date="2014-04-15", number="08/2014/TT-BTP")
        self.assertTrue(result["amendment_identified"])
        self.assertIn("thứ tự áp dụng trong cùng ngày", result["targets"][0]["reason"])

    def test_an_amendment_without_an_effective_date_keeps_the_target_under_review(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "11/2015/TT-BTP", effective="")]
        result = self.check(nodes, [edge("dataset:2", "dataset:1")], [target("05/2011/TT-BTP")])
        first = result["targets"][0]
        self.assertEqual(first["status"], "NEEDS_REVIEW")
        self.assertEqual([row["document_number"] for row in first["amendments_undated"]],
                         ["11/2015/TT-BTP"])

    def test_without_the_date_of_s_no_state_is_claimed(self):
        result = self.check([document("dataset:1", "05/2011/TT-BTP")], [],
                            [target("05/2011/TT-BTP")], date=None)
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("ngày ban hành của S", result["targets"][0]["reason"])

    def test_an_empty_date_of_s_counts_as_unknown(self):
        """Kho không đọc được ngày của S thì trả về chuỗi rỗng, không phải None."""
        result = self.check([document("dataset:1", "05/2011/TT-BTP")], [],
                            [target("05/2011/TT-BTP")], date="")
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("ngày ban hành của S", result["targets"][0]["reason"])

    def test_two_copies_of_the_same_document_resolve_to_one_chain(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP")]
        result = self.check(nodes, [], [target("05/2011/TT-BTP",
                                               candidates=(("1", "…ItemID=1"), ("1b", "…ItemID=1")))])
        self.assertEqual(result["targets"][0]["status"], "CURRENT_AT_S")
        self.assertEqual(result["targets"][0]["document_id"], "dataset:1")

    def test_s_is_excluded_by_its_corpus_hash_when_its_number_is_unreadable(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"),
                 document("dataset:2", "08/2014/TT-BTP", "15/04/2014")]
        report = lookup([target("05/2011/TT-BTP")])
        result = check_versions(graph(nodes, [edge("dataset:2", "dataset:1")]), report,
                                "2020-01-01", None, "sha")
        self.assertEqual(result["targets"][0]["status"], "CURRENT_AT_S")

    def test_two_candidates_pointing_at_different_documents_stay_under_review(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP"), document("dataset:2", "05/2011/TT-BTP")]
        result = self.check(nodes, [], [target("05/2011/TT-BTP",
                                               candidates=(("1", "…ItemID=1"), ("2", "…ItemID=2")))])
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("chưa phân biệt", result["targets"][0]["reason"])
        self.assertIn("2 văn bản khác nhau", result["targets"][0]["reason"])

    def test_a_target_without_a_catalog_copy_stays_under_review(self):
        result = self.check([document("dataset:1", "05/2011/TT-BTP")], [],
                            [{**target("21/2021/NĐ-CP"), "candidates": []}])
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("Cần nộp V1", result["targets"][0]["reason"])

    def test_a_candidate_is_matched_by_its_file_when_the_source_has_no_catalog_id(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP", path="data/corpus/05_2011.docx")]
        result = self.check(nodes, [], [target("05/2011/TT-BTP",
                                               candidates=(("05_2011", "file:///05_2011.docx"),))])
        self.assertEqual(result["targets"][0]["document_id"], "dataset:1")

    def test_a_target_effective_after_s_is_reported_for_review(self):
        nodes = [document("dataset:1", "05/2021/TT-BTP", "01/01/2021")]
        result = self.check(nodes, [], [target("05/2021/TT-BTP")])
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("sau ngày của S", result["targets"][0]["reason"])

    def test_without_a_graph_nothing_is_reported(self):
        self.assertIsNone(check_versions(None, lookup([target("05/2011/TT-BTP")]), "2020-01-01"))

    def test_the_limits_are_stated_with_every_answer(self):
        result = self.check([document("dataset:1", "05/2011/TT-BTP")], [], [target("05/2011/TT-BTP")])
        self.assertTrue(any("chưa hợp nhất" in limit for limit in result["limits"]))
        self.assertTrue(any("cấp văn bản" in limit for limit in result["limits"]))


class ReferenceDateTests(unittest.TestCase):
    def effect(self, text, scope="AMENDMENT_DOCUMENT"):
        return {"text": text, "scope": scope, "applies_to": "", "needs_review": True,
                "evidence": [{"document_id": "s", "source_refs": ["block:243"], "quote": text}]}

    def test_the_effective_date_of_s_is_the_moment_even_when_the_issued_date_is_known(self):
        """Giữa ngày ban hành và ngày hiệu lực có thể có sửa đổi khác đã áp dụng."""
        moment = reference_date("2026-01-01", [self.effect("có hiệu lực từ ngày 01 tháng 3 năm 2026")])
        self.assertEqual((moment["date"], moment["basis"]), ("2026-03-01", "S_EFFECTIVE_DATE"))
        self.assertEqual(moment["document_date"], "2026-01-01")
        self.assertIn("ngày có hiệu lực", moment["note"])

    def test_an_amendment_between_the_two_dates_of_s_counts_as_already_applied(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP", "20/04/2011"),
                 document("dataset:2", "11/2026/TT-BTP", "01/02/2026")]
        result = check_versions(graph(nodes, [edge("dataset:2", "dataset:1")]),
                                lookup([target("05/2011/TT-BTP")]), "2026-01-01", None, None,
                                [self.effect("Thông tư này có hiệu lực từ ngày 01 tháng 3 năm 2026.")])
        self.assertEqual(result["amendment_date"], "2026-03-01")
        self.assertEqual(result["targets"][0]["status"], "AMENDED_BEFORE_S")
        self.assertEqual([row["document_number"] for row in result["targets"][0]["amendments_before"]],
                         ["11/2026/TT-BTP"])

    def test_the_issued_date_is_used_only_when_s_states_no_effective_date(self):
        moment = reference_date("2014-04-15", [])
        self.assertEqual((moment["date"], moment["basis"]), ("2014-04-15", "S_DOCUMENT_DATE"))
        self.assertIn("chưa nêu ngày có hiệu lực", moment["note"])

    def test_the_chain_says_it_is_about_the_copy_in_the_corpus(self):
        result = check_versions(graph([document("dataset:1", "05/2011/TT-BTP")], []),
                                lookup([target("05/2011/TT-BTP")]), "2020-01-01")
        self.assertEqual(result["subject"], "CATALOG_COPY")
        self.assertIn("chưa phải kết luận về file V1", result["subject_note"])

    def test_the_effective_clause_of_s_carries_its_quote(self):
        moment = reference_date(None, [self.effect("1. Thông tư này có hiệu lực từ ngày 15 tháng 4 năm 2014.")])
        self.assertEqual((moment["date"], moment["basis"]), ("2014-04-15", "S_EFFECTIVE_DATE"))
        self.assertEqual(moment["evidence"]["source_refs"], ["block:243"])

    def test_a_transition_clause_is_not_read_as_the_date_of_s(self):
        moment = reference_date(None, [self.effect("Áp dụng từ ngày 01 tháng 01 năm 2015", "TRANSITION")])
        self.assertEqual((moment["date"], moment["basis"]), (None, "UNKNOWN"))

    def test_the_chain_uses_the_effective_date_of_s_when_the_header_has_none(self):
        nodes = [document("dataset:1", "05/2011/TT-BTP", "20/04/2011"),
                 document("dataset:2", "11/2013/TT-BTP", "15/10/2013")]
        result = check_versions(graph(nodes, [edge("dataset:2", "dataset:1")]),
                                lookup([target("05/2011/TT-BTP")]), "", None, None,
                                [self.effect("Thông tư này có hiệu lực từ ngày 15 tháng 4 năm 2014.")])
        self.assertEqual(result["amendment_date"], "2014-04-15")
        self.assertEqual(result["amendment_date_basis"], "S_EFFECTIVE_DATE")
        self.assertEqual(result["targets"][0]["status"], "AMENDED_BEFORE_S")


class UsedVersionTests(unittest.TestCase):
    """Chuỗi nói về bản trong kho, nên V1 đã dùng phải được đối chiếu lại theo hash."""

    def history(self):
        return graph([document("dataset:1", "05/2011/TT-BTP")], [])

    def test_a_catalog_candidate_with_the_same_bytes_matches_the_corpus_copy(self):
        found = describe_v1(self.history(), {"filename": "1.docx", "source": "…ItemID=1"}, "sha")
        self.assertEqual(found["status"], "MATCHES_CORPUS_COPY")
        self.assertEqual(found["document_id"], "dataset:1")

    def test_another_file_under_the_same_number_is_marked_as_different(self):
        found = describe_v1(self.history(), {"filename": "1.docx", "source": "…ItemID=1"}, "other-sha")
        self.assertEqual(found["status"], "DIFFERENT_FROM_CORPUS_COPY")
        self.assertIn("chỉ mô tả bản trong kho", found["reason"])

    def test_an_uploaded_file_is_compared_with_the_copy_the_chain_describes(self):
        """Người dùng tự nộp V1 thì vẫn nói rõ nó khác bản trong kho nào."""
        found = describe_v1(self.history(), None, "unknown-sha", target("05/2011/TT-BTP"))
        self.assertEqual(found["status"], "DIFFERENT_FROM_CORPUS_COPY")
        self.assertEqual(found["document_id"], "dataset:1")

    def test_an_uploaded_file_outside_the_corpus_is_said_to_be_outside(self):
        found = describe_v1(self.history(), None, "unknown-sha")
        self.assertEqual(found["status"], "NOT_IN_CORPUS")

    def test_an_uploaded_file_is_recognised_by_its_hash_alone(self):
        found = describe_v1(self.history(), None, "sha")
        self.assertEqual((found["status"], found["document_id"]), ("MATCHES_CORPUS_COPY", "dataset:1"))

    def test_without_a_graph_nothing_is_claimed_about_v1(self):
        self.assertIsNone(describe_v1(None, None, "sha"))


class CorpusTests(unittest.TestCase):
    def test_the_built_graph_chains_the_demo_target(self):
        path = ROOT / "runtime/kg-direct/document-graph.json"
        if not path.is_file():
            self.skipTest("Chưa dựng đồ thị kho")
        data = json.loads(path.read_text(encoding="utf-8"))
        history = VersionHistory({node["id"]: node for node in data["nodes"]}, data["edges"])
        rows = history.amendments("dataset:56666")
        self.assertTrue(rows)
        self.assertTrue(all(row["document_number"] for row in rows))


if __name__ == "__main__":
    unittest.main()

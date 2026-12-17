"""Scope is decided per target, and never claimed without catalog evidence."""
from pathlib import Path
import unittest

from backend.app.document_processing.target_lookup import Candidate
from backend.app.s_scope import check_scope, civil_metadata, scope_warnings

ROOT = Path(__file__).resolve().parents[2]


def entry(number, catalog_id="1", origin="CIVIL_CORPUS"):
    return Candidate(number, Path(f"/corpus/{number}.docx"), f"sha-{catalog_id}", "Nghị định mẫu",
                     "01/01/2020", f"https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID={catalog_id}",
                     "", issuing_body="Chính phủ", origin=origin)


def row(catalog_id="1", field_label="Đăng ký giao dịch bảo đảm", has_file=True,
        issuing_body="Chính phủ"):
    return {"catalog_id": catalog_id, "title": "Nghị định mẫu", "field_label": field_label,
            "sector": "Tư pháp", "issuing_body": issuing_body, "date": "01/01/2020",
            "has_file": has_file}


def target(number, ref="block:4", quote="Sửa đổi một số điều", candidates=()):
    return {"document_number": number, "candidates": list(candidates),
            "instructions": [{"document_id": "s", "source_refs": [ref], "quote": quote}]}


def lookup(targets=(), unresolved=()):
    return {"targets": list(targets),
            "unresolved": [{"mentioned_numbers": list(numbers),
                            "instruction": {"document_id": "s", "source_refs": ["block:9"],
                                            "quote": "Sửa đổi các nghị định có liên quan"}}
                           for numbers in unresolved]}


class ScopeTests(unittest.TestCase):
    def check(self, amendment_number, lookup_value, entries, metadata):
        return check_scope(amendment_number, lookup_value, entries, metadata)

    def test_a_target_matched_in_the_civil_catalog_is_in_scope_with_its_field(self):
        candidate = entry("99/2022/NĐ-CP")
        result = self.check(None, lookup([target("99/2022/NĐ-CP",
                                                 candidates=[{"id": candidate.id}])]),
                            [candidate], {"99/2022/NĐ-CP": [row()]})
        self.assertEqual(result["status"], "IN_SCOPE")
        first = result["targets"][0]
        self.assertEqual(first["status"], "IN_SCOPE")
        self.assertIn("Đăng ký giao dịch bảo đảm", first["reason"])
        self.assertEqual(first["instruction_refs"], ["block:4"])
        self.assertEqual(scope_warnings(result), [])

    def test_a_demo_or_manifest_candidate_is_not_civil_evidence(self):
        """Danh mục tìm V1 còn chứa ca demo và file manifest, không nói gì về lĩnh vực."""
        candidate = entry("22/2019/TT-NHNN", origin="DEMO_FIXTURE")
        result = self.check(None, lookup([target("22/2019/TT-NHNN",
                                                 candidates=[{"id": candidate.id}])]),
                            [candidate], {})
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertEqual([code for code, _ in scope_warnings(result)], ["S_SCOPE_NEEDS_REVIEW"])

    def test_a_candidate_the_lookup_ruled_out_is_not_used(self):
        """Bản trong kho sai cơ quan hoặc ngày đã bị bước tìm V1 loại, phạm vi cũng không dùng."""
        candidate = entry("99/2022/NĐ-CP")
        result = self.check(None, lookup([target("99/2022/NĐ-CP", candidates=[])]),
                            [candidate], {"99/2022/NĐ-CP": [row()]})
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("không khớp chỉ dẫn", result["targets"][0]["reason"])

    def test_two_candidates_with_the_same_number_stay_under_review(self):
        first, second = entry("99/2022/NĐ-CP", "1"), entry("99/2022/NĐ-CP", "2")
        result = self.check(None, lookup([target("99/2022/NĐ-CP",
                                                 candidates=[{"id": first.id}, {"id": second.id}])]),
                            [first, second], {"99/2022/NĐ-CP": [row("1"), row("2", issuing_body="Bộ Tư pháp")]})
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("chưa phân biệt", result["targets"][0]["reason"])

    def test_metadata_without_a_docx_is_in_scope_but_missing_v1(self):
        result = self.check(None, lookup([target("21/2021/NĐ-CP")]), [],
                            {"21/2021/NĐ-CP": [row(has_file=False)]})
        first = result["targets"][0]
        self.assertEqual(first["status"], "IN_SCOPE")
        self.assertTrue(first["missing_v1"])
        self.assertIn("cần nộp V1", first["reason"])

    def test_metadata_naming_another_issuer_than_s_stays_under_review(self):
        """Chỉ dẫn ghi UBND Hà Nội, bản ghi ghi UBND Hải Phòng thì không phải cùng văn bản."""
        quote = ("Sửa đổi Quyết định số 05/2021/QĐ-UBND ngày 10/02/2021 của Ủy ban nhân dân "
                 "thành phố Hà Nội")
        result = self.check(None, lookup([target("05/2021/QĐ-UBND", quote=quote)]), [],
                            {"05/2021/QĐ-UBND": [row(issuing_body="Ủy ban nhân dân thành phố Hải Phòng")]})
        first = result["targets"][0]
        self.assertEqual(first["status"], "NEEDS_REVIEW")
        self.assertIn("Hải Phòng", first["reason"])
        self.assertIsNone(first["catalog"])

    def test_metadata_matching_the_issuer_cited_in_s_is_in_scope(self):
        quote = "Sửa đổi Quyết định số 05/2021/QĐ-UBND của Ủy ban nhân dân thành phố Hà Nội"
        result = self.check(None, lookup([target("05/2021/QĐ-UBND", quote=quote)]), [],
                            {"05/2021/QĐ-UBND": [row(issuing_body="Ủy ban nhân dân thành phố Hà Nội")]})
        self.assertEqual(result["targets"][0]["status"], "IN_SCOPE")

    def test_metadata_with_another_date_than_s_stays_under_review(self):
        quote = "Sửa đổi Nghị định số 99/2022/NĐ-CP ngày 30/11/2022 của Chính phủ"
        result = self.check(None, lookup([target("99/2022/NĐ-CP", quote=quote)]), [],
                            {"99/2022/NĐ-CP": [row()]})
        first = result["targets"][0]
        self.assertEqual(first["status"], "NEEDS_REVIEW")
        self.assertIn("01/01/2020", first["reason"])

    def test_the_issuer_cited_in_s_can_pick_one_of_two_metadata_rows(self):
        quote = "Sửa đổi Quyết định số 05/2021/QĐ-UBND của Ủy ban nhân dân thành phố Hà Nội"
        rows = [row("1", issuing_body="Ủy ban nhân dân thành phố Hải Phòng"),
                row("2", issuing_body="Ủy ban nhân dân thành phố Hà Nội")]
        result = self.check(None, lookup([target("05/2021/QĐ-UBND", quote=quote)]), [],
                            {"05/2021/QĐ-UBND": rows})
        first = result["targets"][0]
        self.assertEqual(first["status"], "IN_SCOPE")
        self.assertEqual(first["catalog"]["catalog_id"], "2")

    def test_two_metadata_rows_without_a_docx_stay_under_review(self):
        result = self.check(None, lookup([target("21/2021/NĐ-CP")]), [],
                            {"21/2021/NĐ-CP": [row("1", has_file=False), row("2", has_file=False)]})
        self.assertEqual(result["targets"][0]["status"], "NEEDS_REVIEW")
        self.assertIn("2 bản ghi", result["targets"][0]["reason"])

    def test_an_unclassified_field_is_not_quoted_as_a_field(self):
        result = self.check(None, lookup([target("99/2022/NĐ-CP")]), [],
                            {"99/2022/NĐ-CP": [row(field_label="Chưa phân loại")]})
        self.assertNotIn("Chưa phân loại", result["targets"][0]["reason"])

    def test_a_mixed_s_keeps_the_civil_target_and_names_the_other(self):
        result = self.check(None,
                            lookup([target("99/2022/NĐ-CP"), target("100/2019/NĐ-CP", "block:7")]),
                            [], {"99/2022/NĐ-CP": [row()]})
        self.assertEqual(result["status"], "IN_SCOPE")
        self.assertEqual((result["targets_in_scope"], result["targets_needing_review"]), (1, 1))
        self.assertIn("1/2 đích", result["reason"])
        self.assertIn("100/2019/NĐ-CP", result["reason"])
        other = result["targets"][1]
        self.assertEqual(other["instruction_refs"], ["block:7"])
        self.assertIsNone(other["catalog"])
        self.assertEqual([code for code, _ in scope_warnings(result)], ["S_SCOPE_PARTIAL"])

    def test_no_target_in_the_catalog_stays_under_review(self):
        result = self.check("90/2026/NĐ-CP", lookup([target("100/2019/NĐ-CP")]), [], {})
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("100/2019/NĐ-CP", result["reason"])
        self.assertEqual([code for code, _ in scope_warnings(result)], ["S_SCOPE_NEEDS_REVIEW"])

    def test_s_itself_in_the_catalog_is_weaker_evidence_but_counts(self):
        result = self.check("18/2026/NĐ-CP", lookup([target("100/2019/NĐ-CP")]), [],
                            {"18/2026/NĐ-CP": [row()]})
        self.assertEqual(result["status"], "IN_SCOPE")
        self.assertTrue(result["amendment_in_catalog"])
        self.assertIn("chưa đích nào", result["reason"])
        self.assertEqual([code for code, _ in scope_warnings(result)], ["S_SCOPE_PARTIAL"])

    def test_an_instruction_without_a_target_is_listed_with_its_source(self):
        result = self.check(None, lookup(unresolved=[["12/2020/NĐ-CP"]]), [], {})
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual(result["unresolved"][0]["instruction_refs"], ["block:9"])
        self.assertIn("12/2020/NĐ-CP", result["reason"])

    def test_without_any_number_the_reason_says_so(self):
        result = self.check(None, lookup(), [], {})
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertIn("Chưa đọc được số hiệu", result["reason"])

    def test_the_check_never_claims_a_document_is_outside_civil_law(self):
        result = self.check(None, lookup([target("100/2019/NĐ-CP")]), [], {})
        self.assertNotEqual(result["status"], "OUT_OF_SCOPE")
        self.assertNotIn("OUT_OF_SCOPE", [item["status"] for item in result["targets"]])
        self.assertIn("không bị kết luận", " ".join(result["limits"]))


class MetadataTests(unittest.TestCase):
    def test_the_real_catalog_is_indexed_by_document_number(self):
        metadata = civil_metadata(ROOT)
        self.assertIn("05/2011/TT-BTP", metadata)
        self.assertNotIn("22/2019/TT-NHNN", metadata)
        self.assertTrue(metadata["05/2011/TT-BTP"][0]["has_file"])


if __name__ == "__main__":
    unittest.main()

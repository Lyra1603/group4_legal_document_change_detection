import unittest
from backend.app.context.numbered_provisions import extract_numbered_attributes, numbered_segments


def tree(*lines):
    return {"articles": [], "source_blocks": [{"source_ref": f"block:{i+1}", "kind": "PARAGRAPH", "text": text} for i,text in enumerate(lines)]}


class NumberedProvisionTests(unittest.TestCase):
    def test_source_offsets_and_no_invented_article_or_role(self):
        source = tree("THÔNG TƯ", "Căn cứ Luật dân sự", "I. QUY ĐỊNH CHUNG", "  1. Người thừa kế có quyền phân chia di sản.", "2. Bên thuê phải thực hiện hợp đồng thuê.", "Nơi nhận:", "Người lao động phải làm việc.")
        rows = list(extract_numbered_attributes(source, "doc"))
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIsNone(row["article"])
            self.assertIsNone(row["clause"])
            self.assertNotIn("semantic_role", row["values"])
            self.assertEqual(row["section_label"], "I")
            block = next(b for b in source["source_blocks"] if b["source_ref"] == row["source_ref"])
            for value in row["values"].values():
                if value["status"] == "FOUND":
                    self.assertEqual(block["text"][value["start"]:value["end"]], value["value"])
        self.assertNotIn("block:7", {r["source_ref"] for r in rows})

    def test_rejects_amendment_and_unknown_document_type(self):
        for source in [tree("THÔNG TƯ", "1. Sửa đổi quy định như sau:", "2. Người thừa kế có quyền phân chia di sản."),tree("BÁO CÁO", "1. Bên thuê phải nộp hồ sơ.", "2. Bên mua phải nộp hồ sơ.")]:
            self.assertEqual(numbered_segments(source), [])

    def test_quotes_tables_annex_and_existing_articles_are_excluded(self):
        source = tree("CHỈ THỊ", "1. Bên thuê phải nộp hồ sơ.", "“Người thừa kế có quyền", "phân chia di sản.”", "2. Bên mua phải nộp hồ sơ.", "PHỤ LỤC", "3. Người sử dụng đất phải đăng ký.")
        source["source_blocks"].insert(2, {"source_ref":"table:1","kind":"TABLE","text":"Bên bán phải giao tài sản."})
        self.assertEqual({r["source_ref"] for r in extract_numbered_attributes(source,"doc")}, {"block:2","block:5"})
        source["articles"] = [{"kind":"ARTICLE"}]
        self.assertEqual(numbered_segments(source), [])

    def test_labels_are_locations_not_required_sequence(self):
        for label in ("1.", "4.", "2.3.", "1/", "a)", "a.", "a-", "đ)"):
            with self.subTest(label=label):
                rows = list(extract_numbered_attributes(tree("THÔNG TƯ", label + " Người thừa kế có quyền phân chia di sản."), "doc"))
                self.assertEqual(len(rows), 1)
                self.assertIsNone(rows[0]["article"])
                self.assertEqual(rows[0]["scope_evidence"], "SOURCE_ITEM_LABEL")
        rows = numbered_segments(tree("THÔNG TƯ", "2. Bên thuê phải nộp hồ sơ.", "1. Bên bán phải nộp hồ sơ."))
        self.assertEqual([r["unit_label"] for r in rows], ["2", "1"])

    def test_explicit_legacy_title_variants(self):
        for title in ("THÔNG TƯ LIÊN NGÀNH", "THÔNG TƯ LIÊN BỘ", "CHỈ THỊ ỦY BAN NHÂN DÂN THÀNH PHỐ"):
            self.assertEqual(len(numbered_segments(tree(title, "a) Người thừa kế có quyền phân chia di sản."))), 1)

    def test_roman_section_and_explicit_unnumbered_body(self):
        for boundary in ("II. NGHĨA VỤ", "Cơ quan ban hành yêu cầu:"):
            rows = list(extract_numbered_attributes(tree("CHỈ THỊ", boundary, "Người sử dụng đất phải nộp hồ sơ."), "doc"))
            self.assertEqual(len(rows), 1)
            self.assertIsNone(rows[0]["unit_label"])
        self.assertEqual(numbered_segments(tree("THÔNG TƯ", "Người sử dụng đất phải nộp hồ sơ.")), [])

    def test_annex_or_quote_cannot_activate_body(self):
        base = ["THÔNG TƯ", "Căn cứ Luật dân sự"]
        for tail in (["PHỤ LỤC", "2. Bên thuê phải nộp hồ sơ."], ["“Ví dụ:", "2. Bên thuê phải nộp hồ sơ.", "”"]):
            self.assertEqual(numbered_segments(tree(*(base + tail))), [])
        # A real single item is valid on its own; an excluded item adds no evidence.
        single = ["THÔNG TƯ", "1. Người thừa kế có quyền phân chia di sản."]
        expected = numbered_segments(tree(*single))
        for tail in (["PHỤ LỤC", "2. Bên thuê phải nộp hồ sơ."], ["“Ví dụ:", "2. Bên thuê phải nộp hồ sơ.", "”"]):
            self.assertEqual(numbered_segments(tree(*(single+tail))), expected)

    def test_quoted_stop_marker_does_not_cut_later_body(self):
        source = tree("THÔNG TƯ", "1. Người thừa kế có quyền phân chia di sản.", "“Ví dụ", "Nơi nhận:", "”", "b) Bên thuê phải nộp hồ sơ.")
        self.assertEqual([r["source_ref"] for r in numbered_segments(source)], ["block:2", "block:6"])

    def test_preamble_official_title_and_asset_replacement_are_not_terminal_or_amendment(self):
        source = tree("CHỈ THỊ", "BỘ TRƯỞNG BỘ TƯ PHÁP", "Thủ tướng Chính phủ yêu cầu:", "Thay thế tài sản bảo đảm phải nộp hồ sơ.", "BỘ TRƯỞNG", "Bên thuê phải nộp hồ sơ.")
        rows = list(extract_numbered_attributes(source, "doc"))
        self.assertEqual([r["source_ref"] for r in rows], ["block:4"])
        self.assertEqual(numbered_segments(tree("THÔNG TƯ", "Bổ sung khoản 2 Điều 3 như sau:", "a) Bên thuê phải nộp hồ sơ.")), [])

    def test_unknown_or_quoted_body_marker_stays_review_only(self):
        self.assertEqual(numbered_segments(tree("THÔNG TƯ", "“Cơ quan yêu cầu:", "Người sử dụng đất phải nộp hồ sơ.", "”")), [])
        self.assertEqual(numbered_segments(tree("BÁO CÁO", "yêu cầu:", "Bên thuê phải nộp hồ sơ.")), [])
        self.assertEqual(numbered_segments(tree("BÁO CÁO", "Thông tư này có quy định như sau:", "a) Bên thuê phải nộp hồ sơ.")), [])


if __name__ == "__main__": unittest.main()

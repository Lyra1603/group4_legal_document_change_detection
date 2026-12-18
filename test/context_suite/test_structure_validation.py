import unittest

from backend.app.document_processing.structure_validation import (
    NumberedNode,
    check_docx_coverage,
    check_numbering,
    letter_index,
    next_point_letter,
    numeral_index,
    count_raw_docx_blocks,
    validate_parsed_document,
)


class StructureValidationTests(unittest.TestCase):
    def test_vietnamese_point_alphabet_order(self):
        self.assertEqual(letter_index("d"), 4)
        self.assertEqual(letter_index("đ"), 5)
        self.assertEqual(letter_index("e"), 6)
        self.assertEqual(next_point_letter("d"), "đ")
        self.assertEqual(next_point_letter("đ"), "e")
        self.assertIsNone(letter_index("f"))
        self.assertIsNone(letter_index("z"))

    def test_numeral_and_ordinal_parsing(self):
        self.assertEqual(numeral_index("15a"), 15)
        self.assertEqual(numeral_index("6b"), 6)
        self.assertEqual(numeral_index("thứ nhất"), 1)
        self.assertEqual(numeral_index("thứ tư"), 4)
        self.assertEqual(numeral_index("XIV"), 14)
        self.assertIsNone(numeral_index("abc"))

    def test_allows_suffixed_article_and_clause_in_sequence(self):
        root = NumberedNode(
            kind="document",
            number="1",
            children=[
                NumberedNode(kind="article", number=str(i)) for i in range(1, 15)
            ] + [
                NumberedNode(
                    kind="article",
                    number="15",
                    children=[
                        NumberedNode(kind="clause", number=str(j)) for j in range(1, 6)
                    ] + [
                        NumberedNode(kind="clause", number="6"),
                        NumberedNode(kind="clause", number="6b"),
                        NumberedNode(kind="clause", number="7"),
                    ],
                ),
                NumberedNode(kind="article", number="15a"),
                NumberedNode(kind="article", number="16"),
            ],
        )
        self.assertEqual(check_numbering(root), [])

    def test_detects_numbering_gap_and_invalid_point_letter(self):
        root = NumberedNode(
            kind="document",
            number="1",
            children=[
                NumberedNode(
                    kind="article",
                    number="1",
                    children=[
                        NumberedNode(kind="point", number="a"),
                        NumberedNode(kind="point", number="d"),
                        NumberedNode(kind="point", number="f"),
                    ],
                ),
                NumberedNode(kind="article", number="3"),
            ],
        )
        issues = check_numbering(root)
        codes = [i.code for i in issues]
        self.assertIn("NUMBERING_GAP", codes)
        self.assertIn("INVALID_NUMBER", codes)

    def test_skips_gap_error_for_quoted_non_contiguous_amendment(self):
        root = NumberedNode(
            kind="document",
            number="1",
            children=[
                NumberedNode(kind="article", number="5", in_quote=True),
                NumberedNode(kind="article", number="12", in_quote=True),
            ],
        )
        self.assertEqual(check_numbering(root, is_amendment=True), [])

    def test_docx_coverage_detects_unreadable_and_missing_blocks(self):
        issues = check_docx_coverage(
            [
                {"source_ref": "block:1", "text": "Điều 1. Quy định chung"},
                {"source_ref": "block:2", "text": "Lỗi font \ufffd ký tự"},
            ],
            expected_block_count=4,
        )
        codes = [i.code for i in issues]
        self.assertIn("BLOCK_COUNT_MISMATCH", codes)
        self.assertIn("UNREADABLE_CHAR", codes)


    def test_validate_parsed_document_adapter(self):
        parsed = {
            "document_id": "doc-1",
            "filename": "mau.docx",
            "source_blocks": [
                {"source_ref": "block:1", "text": "Điều 1. Quy định chung"},
                {"source_ref": "block:2", "text": "Điều 1a. Quy định bổ sung"},
            ],
            "articles": [
                {
                    "node_id": "doc-1:n1",
                    "kind": "ARTICLE",
                    "label": "Điều 1.",
                    "heading": "Quy định chung",
                    "segments": [],
                    "children": [
                        {"node_id": "doc-1:n2", "kind": "CLAUSE", "label": "1.", "heading": "", "segments": [], "children": []},
                        {"node_id": "doc-1:n3", "kind": "CLAUSE", "label": "1a.", "heading": "", "segments": [], "children": []},
                    ],
                },
                {
                    "node_id": "doc-1:n4",
                    "kind": "ARTICLE",
                    "label": "Điều 1a.",
                    "heading": "Quy định bổ sung",
                    "segments": [],
                    "children": [],
                },
            ],
        }
        report = validate_parsed_document(parsed)
        self.assertTrue(report["valid"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)


    def test_article_restart_from_one_is_warning(self):
        root = NumberedNode(
            kind="document",
            number="1",
            children=[
                NumberedNode(kind="article", number="1"),
                NumberedNode(kind="article", number="2"),
                NumberedNode(kind="article", number="1"),
                NumberedNode(kind="article", number="2"),
            ],
        )
        issues = check_numbering(root)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].severity, "WARNING")
        self.assertEqual(issues[0].code, "NUMBERING_RESTART")


    def test_infers_in_quote_from_segment_flag_and_quote_mark(self):
        parsed = {
            "document_id": "doc-q",
            "filename": "sua_doi.docx",
            "source_blocks": [{"source_ref": "block:1", "text": "Sửa đổi Điều 5 và Điều 12"}],
            "articles": [
                {
                    "node_id": "doc-q:n1",
                    "kind": "ARTICLE",
                    "label": "Điều 5.",
                    "heading": "“Nội dung trích dẫn",
                    "segments": [],
                    "children": [],
                },
                {
                    "node_id": "doc-q:n2",
                    "kind": "ARTICLE",
                    "label": "Điều 12.",
                    "heading": "Nội dung sửa đổi",
                    "segments": [{"text": "...", "quoted": True}],
                    "children": [],
                },
            ],
        }
        report = validate_parsed_document(parsed, is_amendment=True)
        self.assertTrue(report["valid"])
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_count_raw_docx_blocks_reads_p_and_tbl(self):
        import tempfile
        import zipfile
        from pathlib import Path

        xml = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p/><w:tbl/><w:p/><w:sectPr/></w:body></w:document>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "sample.docx"
            with zipfile.ZipFile(docx_path, "w") as zf:
                zf.writestr("word/document.xml", xml)
            self.assertEqual(count_raw_docx_blocks(docx_path), 3)


if __name__ == "__main__":
    unittest.main()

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


    @staticmethod
    def _write_minimal_docx(path, body_xml: str) -> None:
        import zipfile

        xml = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{body_xml}<w:sectPr/></w:body></w:document>'
        )
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("word/document.xml", xml)

    @staticmethod
    def _para_xml(text: str) -> str:
        from xml.sax.saxutils import escape

        return f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"

    def test_real_parser_quotation_block_not_flagged_as_invalid_number(self):
        import tempfile
        from pathlib import Path
        from backend.app.document_processing.parser.legal_structure_parser import parse_docx

        body = "".join([
            self._para_xml("Điều 1. Sửa đổi, bổ sung một số điều"),
            self._para_xml("1. Sửa đổi, bổ sung Điều 5 như sau:"),
            self._para_xml("“Điều 5. Quy định được trích dẫn"),
            self._para_xml("2. Khoản hai trong đoạn trích."),
            self._para_xml("4. Khoản bốn trong đoạn trích.”"),
            self._para_xml("Điều 2. Hiệu lực thi hành"),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "amendment_quote.docx"
            self._write_minimal_docx(docx_path, body)
            parsed = parse_docx(docx_path)

            def has_quotation(nodes):
                for node in nodes:
                    if node.get("kind") == "QUOTATION" and node.get("quoted_structure"):
                        return True
                    if has_quotation(node.get("children") or []):
                        return True
                return False

            self.assertTrue(has_quotation(parsed["articles"]))
            report = validate_parsed_document(
                parsed,
                is_amendment=True,
                expected_block_count=count_raw_docx_blocks(docx_path),
            )
            codes = [item["code"] for item in report["issues"]]
            self.assertNotIn("INVALID_NUMBER", codes)
            self.assertTrue(report["valid"])
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["warning_count"], 0)

    def test_suffixed_labels_detect_out_of_order_and_duplicate_via_real_parser(self):
        import tempfile
        from pathlib import Path
        from backend.app.document_processing.parser.legal_structure_parser import parse_docx

        cases = [
            (["Điều 1.", "Điều 1b.", "Điều 1a.", "Điều 2."], "NUMBERING_OUT_OF_ORDER", False),
            (["Điều 1.", "Điều 1a.", "Điều 1a.", "Điều 2."], "DUPLICATE_NUMBER", False),
            (["Điều 1.", "Điều 1a.", "Điều 1b.", "Điều 2."], None, True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for idx, (labels, expected_code, expected_valid) in enumerate(cases):
                body = "".join(self._para_xml(f"{label} Nội dung") for label in labels)
                docx_path = Path(tmp) / f"suffix_{idx}.docx"
                self._write_minimal_docx(docx_path, body)
                parsed = parse_docx(docx_path)
                report = validate_parsed_document(
                    parsed,
                    is_amendment=True,
                    expected_block_count=count_raw_docx_blocks(docx_path),
                )
                codes = [item["code"] for item in report["issues"]]
                self.assertEqual(report["valid"], expected_valid, labels)
                if expected_code:
                    self.assertIn(expected_code, codes, labels)
                else:
                    self.assertEqual(codes, [], labels)

    def test_point_numeric_suffix_order_and_duplicate(self):
        def make_points(labels):
            return {
                "document_id": "doc-pt",
                "filename": "pts.docx",
                "source_blocks": [{"source_ref": "block:1", "text": "Điều 1"}],
                "articles": [{
                    "node_id": "n1",
                    "kind": "ARTICLE",
                    "label": "Điều 1.",
                    "source_refs": ["block:1"],
                    "children": [
                        {"node_id": f"p{i}", "kind": "POINT", "label": f"{lbl})", "children": []}
                        for i, lbl in enumerate(labels, start=1)
                    ],
                }],
            }

        ok_report = validate_parsed_document(make_points(["a", "a1", "a2", "b"]), is_amendment=True)
        self.assertTrue(ok_report["valid"])

        order_report = validate_parsed_document(make_points(["a", "a2", "a1", "b"]), is_amendment=True)
        self.assertFalse(order_report["valid"])
        self.assertIn("NUMBERING_OUT_OF_ORDER", [x["code"] for x in order_report["issues"]])

        dup_report = validate_parsed_document(make_points(["a", "a1", "a1", "b"]), is_amendment=True)
        self.assertFalse(dup_report["valid"])
        self.assertIn("DUPLICATE_NUMBER", [x["code"] for x in dup_report["issues"]])

    def test_real_parser_counts_sdt_content_control_without_double_counting_table(self):
        import tempfile
        from pathlib import Path
        from backend.app.document_processing.parser.legal_structure_parser import parse_docx

        body = "".join([
            self._para_xml("Điều 1. Quy định chung"),
            "<w:sdt><w:sdtContent>",
            self._para_xml("1. Nội dung trong content control."),
            "<w:tbl><w:tr><w:tc>",
            self._para_xml("Ô bảng trong content control"),
            "</w:tc></w:tr></w:tbl>",
            "</w:sdtContent></w:sdt>",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "sdt_sample.docx"
            self._write_minimal_docx(docx_path, body)
            parsed = parse_docx(docx_path)
            raw_count = count_raw_docx_blocks(docx_path)
            self.assertEqual(raw_count, 3)
            self.assertEqual(len(parsed["source_blocks"]), 3)

            dropped = {**parsed, "source_blocks": parsed["source_blocks"][:1]}
            report = validate_parsed_document(dropped, expected_block_count=raw_count)
            self.assertIn("BLOCK_COUNT_MISMATCH", [x["code"] for x in report["issues"]])


    def test_run_comparison_forwards_structure_validation_warnings_non_blocking(self):
        import tempfile
        from pathlib import Path
        from backend.app.pipeline import AnalysisOutcome, DocumentInput, run_comparison

        with tempfile.TemporaryDirectory() as tmp:
            v1_path = Path(tmp) / "v1_gap.docx"
            s_path = Path(tmp) / "s_amend.docx"
            self._write_minimal_docx(
                v1_path,
                self._para_xml("Điều 1. Quy định chung") + self._para_xml("Điều 3. Hiệu lực"),
            )
            self._write_minimal_docx(
                s_path,
                self._para_xml("Điều 1. Sửa đổi, bổ sung")
                + self._para_xml("1. Sửa đổi Điều 1 như sau:")
                + self._para_xml("“Điều 1. Quy định mới.”"),
            )
            docs = [
                DocumentInput("v1", "BASE", v1_path.name, v1_path),
                DocumentInput("s", "AMENDMENT", s_path.name, s_path),
            ]
            report = run_comparison(
                docs,
                "sv-forward-test",
                analysis_runner=lambda parsed, cid, deadline: AnalysisOutcome("SUCCESS"),
            )

        self.assertEqual(report["status"], "SUCCESS")
        sv_warnings = [w for w in report["warnings"] if w["stage"] == "structure_validation"]
        gap_warnings = [w for w in sv_warnings if w["code"] == "NUMBERING_GAP"]
        self.assertTrue(gap_warnings, report["warnings"])
        msg = gap_warnings[0]["message"]
        self.assertIn("v1", msg)
        self.assertIn("block:2", msg)
        self.assertFalse(any(w["code"] == "INVALID_NUMBER" for w in sv_warnings))


    def test_validator_failure_keeps_text_diff_and_reports_warning(self):
        from pathlib import Path
        from unittest.mock import patch
        from backend.app.demo_runner import run_demo_analysis
        from backend.app.pipeline import DocumentInput, run_comparison

        folder = Path(__file__).resolve().parents[2] / "data/raw/case_02"
        base = folder / "22_2019_TT-NHNN_v1.docx"
        amendment = folder / "08_2020_TT-NHNN.docx"
        docs = [DocumentInput("v1", "BASE", base.name, base),
                DocumentInput("s", "AMENDMENT", amendment.name, amendment)]
        with patch("backend.app.pipeline.validate_parsed_document", side_effect=ValueError("broken check")):
            report = run_comparison(docs, "sv-fallback-test", analysis_runner=run_demo_analysis)

        self.assertIn(report["status"], {"SUCCESS", "PARTIAL"})
        self.assertTrue(any(row["text_diff"] is not None for row in report["results"]))
        self.assertEqual([], report["errors"])
        warnings = [w for w in report["warnings"] if w["code"] == "STRUCTURE_VALIDATION_UNAVAILABLE"]
        self.assertEqual(["v1", "s"], [w["message"].split()[0] for w in warnings])


if __name__ == "__main__":
    unittest.main()

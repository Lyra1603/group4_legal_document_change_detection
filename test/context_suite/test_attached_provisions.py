import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from docx import Document
from backend.app.context.attached_provisions import extract_attached_attributes
from backend.app.document_processing.parser.legal_structure_parser import parse_docx


class AttachedProvisionTests(unittest.TestCase):
    def parse(self, lines):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"input.docx"
            doc=Document()
            for line in lines: doc.add_paragraph(line)
            doc.save(path)
            return parse_docx(path,"dataset:test")

    def lines(self, number="5/2006/QĐ-UBND"):
        return ["QUYẾT ĐỊNH", "Điều 1. Ban hành kèm theo Quyết định này Quy định về nhà ở.", "Điều 2. Tổ chức thực hiện.", "Nơi nhận:", "QUY ĐỊNH", f"(Ban hành kèm theo Quyết định số {number} ngày 01/01/2006)", "Điều 1. Quyền và nghĩa vụ", "1. Bên thuê phải nộp hồ sơ."]

    def test_verified_component_preserves_own_article_and_original_offsets(self):
        tree=self.parse(self.lines("5 /2006/QĐ-UBND"))
        rows,parts=extract_attached_attributes(tree,"dataset:test","5/2006/QĐ-UBND")
        self.assertEqual(parts[0]["status"],"SOURCE_LINKED")
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["article"],"1")
        self.assertEqual(row["extraction_scope"],"ATTACHED_BODY")
        self.assertIn("attachment:",row["id"])
        self.assertNotIn("semantic_role",row["values"])
        blocks={b["source_ref"]:b["text"] for b in tree["source_blocks"]}
        for v in row["values"].values():
            if v["status"]=="FOUND": self.assertEqual(blocks[row["source_ref"]][v["start"]:v["end"]],v["value"])
        d=row["attachment_declaration_evidence"]
        self.assertEqual(blocks[d["source_ref"]][d["start"]:d["end"]],d["quote"])
        e=row["attachment_link_evidence"]
        self.assertEqual(blocks[e["source_ref"]][e["start"]:e["end"]],e["quote"])
        self.assertFalse(parts[0]["legal_version_verified"])

    def test_wrong_or_missing_identity_never_promotes_attachment(self):
        for number in (None,"15/2006/QĐ-UBND","5/2007/QĐ-UBND"):
            rows,parts=extract_attached_attributes(self.parse(self.lines()),"dataset:test",number)
            self.assertEqual(rows,[])
            self.assertEqual(parts[0]["status"],"NEEDS_REVIEW")

    def test_parent_number_prefix_is_not_an_exact_match(self):
        for separator in ("-", "/", "–"):
            for before, after in (("", ""), (" ", ""), ("", " "), (" ", " ")):
                suffix = f"{before}{separator}{after}ABC"
                with self.subTest(suffix=suffix):
                    rows, parts = extract_attached_attributes(
                        self.parse(self.lines("5/2006/QĐ-UBND" + suffix)),
                        "dataset:test", "5/2006/QĐ-UBND",
                    )
                    self.assertEqual((parts[0]["status"], len(rows)), ("NEEDS_REVIEW", 0))

    def test_complete_suffixed_number_can_match_its_own_parent(self):
        rows, parts = extract_attached_attributes(
            self.parse(self.lines("5 /2006/QĐ-UBND – ABC")),
            "dataset:test", "5/2006/QĐ-UBND-ABC",
        )
        self.assertEqual((parts[0]["status"], len(rows)), ("SOURCE_LINKED", 1))

    def test_unverified_number_does_not_export_attributes(self):
        for number in ("5/2006/QĐ-UBND /", "5/2006/QĐ-UBND bản sao"):
            with self.subTest(number=number):
                rows, parts = extract_attached_attributes(
                    self.parse(self.lines(number)), "dataset:test", "5/2006/QĐ-UBND",
                )
                self.assertEqual((parts[0]["status"], len(rows)), ("NEEDS_REVIEW", 0))

    def test_same_number_with_different_document_kind_is_not_joined(self):
        lines=self.lines("91/2015/QH13")
        lines[0]="NGHỊ QUYẾT"
        lines[1]="Điều 1. Ban hành kèm theo Nghị quyết này Quy định về nhà ở."
        lines[5]="(Kèm theo Luật số 91/2015/QH13)"
        rows,parts=extract_attached_attributes(self.parse(lines),"dataset:test","91/2015/QH13")
        self.assertEqual(rows,[])
        self.assertEqual(parts[0]["status"],"NEEDS_REVIEW")

    def test_missing_declaration_or_ordinary_annex_is_not_accepted(self):
        lines=self.lines();lines[1]="Điều 1. Tổ chức thực hiện."
        rows,parts=extract_attached_attributes(self.parse(lines),"dataset:test","5/2006/QĐ-UBND")
        self.assertEqual(rows,[])
        self.assertEqual(parts[0]["status"],"NEEDS_REVIEW")
        lines=self.lines();lines[4]="PHỤ LỤC"
        self.assertEqual(extract_attached_attributes(self.parse(lines),"dataset:test","5/2006/QĐ-UBND"),([],[]))

    def test_quoted_parent_declaration_cannot_authorize_attachment(self):
        lines=self.lines()
        lines[1]="Điều 1. Nội dung đang xét."
        lines.insert(2,"“Ban hành kèm theo Quyết định này Quy định về nhà ở.”")
        rows,parts=extract_attached_attributes(self.parse(lines),"dataset:test","5/2006/QĐ-UBND")
        self.assertEqual(rows,[])
        self.assertEqual(parts[0]["status"],"NEEDS_REVIEW")

    def test_quoted_attachment_does_not_promote_source(self):
        lines=self.lines();lines.insert(4,"“Ví dụ:");lines.append("”")
        self.assertEqual(extract_attached_attributes(self.parse(lines),"dataset:test","5/2006/QĐ-UBND"),([],[]))

    def test_two_components_keep_distinct_ids_and_own_numbering(self):
        lines=self.lines()+["Nơi nhận:","QUY ĐỊNH","(Kèm theo Quyết định số 5/2006/QĐ-UBND)","Điều 1. Nghĩa vụ","1. Bên bán phải giao tài sản."]
        rows,parts=extract_attached_attributes(self.parse(lines),"dataset:test","5/2006/QĐ-UBND")
        self.assertEqual(len(rows),2)
        self.assertEqual(len({r["id"] for r in rows}),2)
        self.assertEqual(len({r["component_id"] for r in rows}),2)

    def test_rule_reference_is_present_and_hash_pinned(self):
        import csv,json,hashlib
        from backend.civil_semantic_cli import ROOT
        from backend.app.context.attached_provisions import RULE_BASIS
        folder=ROOT/"data/legal-references"
        rules=json.loads((folder/"rules.json").read_text(encoding="utf-8"))["rules"]
        rule=next(r for r in rules if r["id"]==RULE_BASIS)
        self.assertEqual(hashlib.sha256((ROOT/rule["source_path"]).read_bytes()).hexdigest(),rule["sha256"])
        self.assertFalse(rule["legal_applicability_verified"])
        with (folder/"manifest.csv").open(encoding="utf-8-sig",newline="") as stream:
            manifest=list(csv.DictReader(stream))
        self.assertTrue(manifest)
        paths={r["path"]:r for r in manifest}
        for row in manifest:
            if row["duplicate_of"]: self.assertEqual(row["sha256"],paths[row["duplicate_of"]]["sha256"])
        for row in manifest:
            self.assertEqual(hashlib.sha256((ROOT/row["path"]).read_bytes()).hexdigest(),row["sha256"])
        future=next(r for r in manifest if r["number"]=="32/2026/QH16")
        self.assertEqual(future["effective_from"],"2027-03-01")
        self.assertTrue(future["temporal_status"].startswith("FUTURE_EFFECTIVE"))

    def test_real_previously_excluded_regulations_have_grounded_attributes(self):
        from backend.civil_semantic_cli import DATA,filesystem_path
        for filename,number in [("55_2006_QĐ-UBND-49067.docx","55/2006/QĐ-UBND"),("19_2011_QĐ-UBND-39169.docx","19/2011/QĐ-UBND")]:
            tree=parse_docx(filesystem_path(DATA/"lightrag"/filename),"dataset:test")
            rows,parts=extract_attached_attributes(tree,"dataset:test",number)
            self.assertTrue(rows)
            self.assertEqual(parts[0]["status"],"SOURCE_LINKED")
            blocks={b["source_ref"]:b["text"] for b in tree["source_blocks"]}
            for row in rows:
                self.assertNotIn("semantic_role",row["values"])
                for value in row["values"].values():
                    if value["status"]=="FOUND":self.assertEqual(blocks[row["source_ref"]][value["start"]:value["end"]],value["value"])

if __name__=="__main__": unittest.main()

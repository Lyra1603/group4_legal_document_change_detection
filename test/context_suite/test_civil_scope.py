"""Manual labels: retain a plausible direction, never treat it as legally verified."""
import json
from pathlib import Path
import unittest

from backend.app.context.civil_atoms import atoms
from backend.app.context.civil_dependencies import assess
from backend.app.context.civil_semantic_graph import extract_block


def fixture():
    raw = json.loads(Path(__file__).with_name("civil_scope_cases.json").read_text(encoding="utf8"))
    records = {}
    for key, row in raw["sources"].items():
        record = dict(row, id=key, values=extract_block(row["quote"], row["start"]))
        node = dict(document_id=row["document_id"], version_sha256=row["version"],
                    issuer=row["issuer"], parser_status="SUCCESS", metadata_status="MATCHED")
        atom, = atoms(record, node)
        assert atom["id"] == key
        records[key] = atom
    return raw["cases"], records


class ScopeTests(unittest.TestCase):
    def test_real_directions(self):
        cases, records = fixture()
        self.assertEqual(len(cases),49)
        for row in cases:
            with self.subTest(case=row["case"]):
                a,b = records[row["source"]],records[row["target"]]
                result = assess(a,b)
                self.assertEqual([m["rule"] for m in result["matches"]],row["expected"])
                self.assertNotEqual(result["status"],"VERIFIED")
                self.assertFalse(assess(b,a)["matches"])

    def test_related_steps_are_not_automatically_incompatible(self):
        from test.context_suite.test_civil_dependencies import pair
        result = pair("Sau khi hoàn thành đăng ký thế chấp thì nộp hồ sơ.",
                      "Thủ tục thế chấp nhà ở bao gồm đăng ký thế chấp.")
        self.assertIn("SD-08", [m["rule"] for m in result["matches"]])

    def test_unknown_jurisdiction_and_missing_dates_stay_reviewable(self):
        from test.context_suite.test_civil_dependencies import pair
        result = pair("Bên mua chậm thanh toán.", "Bên mua phải thanh toán trong 15 ngày.")
        self.assertIn("CHECK_DATES", result["reasons"])
        self.assertEqual(result["status"], "NEEDS_REVIEW")
